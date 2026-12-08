"""停止・起動失敗・プロセス所有権の回帰検証。--chromeで空ページの実機検証も行う。"""

import importlib
import io
import os
import select
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

APP_DIR = Path(__file__).resolve().parents[1]
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from core.account_worker import BrowserWorkerBase
from core.browser import BaseBrowser, InterruptibleWait
from core.errors import StopRequestedError
from core.stop_control import StopController
from core.worker_pool import WorkerPoolError, run_workers
from launcher_core.process_lifecycle import OwnedToolProcess
from launcher_core.run_controller import ToolRunController
from launcher_core.tool_process import request_process_stop, start_tool_subprocess


class StopLifecycleChecks(unittest.TestCase):
    def test_slow_quit_does_not_block_stop_or_other_browsers(self):
        controller = StopController()
        release = threading.Event()
        fast_closed = threading.Event()
        slow = Mock(spec=["quit"])
        fast = Mock(spec=["quit"])
        slow.quit.side_effect = lambda: release.wait(5)
        fast.quit.side_effect = fast_closed.set
        controller.register_driver_process(slow)
        controller.register_driver_process(fast)
        try:
            controller.request_stop()
            self.assertTrue(fast_closed.wait(1))
            self.assertFalse(controller.wait_for_cleanup(0.02))
            with self.assertRaises(RuntimeError):
                controller.reset()
        finally:
            release.set()
            self.assertTrue(controller.wait_for_cleanup())
        controller.reset()

    def test_browser_registered_after_stop_is_closed_once(self):
        controller = StopController()
        controller.request_stop()
        driver = Mock(spec=["quit"])
        controller.register_driver_process(driver)
        controller.close_driver(driver)
        self.assertTrue(controller.wait_for_cleanup())
        driver.quit.assert_called_once()

    def test_no_browser_is_created_when_already_stopped(self):
        controller = StopController()
        controller.request_stop()
        with patch("core.browser.webdriver.Chrome") as factory:
            with self.assertRaises(StopRequestedError):
                BaseBrowser(SimpleNamespace(wait_timeout_sec=1), stop_controller=controller)
        factory.assert_not_called()

    def test_stop_during_driver_construction_closes_late_driver(self):
        controller = StopController()
        driver = Mock()

        def create_driver(**options):
            controller.request_stop()
            return driver

        with patch("core.browser.webdriver.Chrome", side_effect=create_driver):
            with self.assertRaises(StopRequestedError):
                BaseBrowser(SimpleNamespace(wait_timeout_sec=1), stop_controller=controller)
        self.assertTrue(controller.wait_for_cleanup())
        driver.quit.assert_called_once()

    def test_restart_rechecks_stop_after_closing(self):
        stopped = threading.Event()
        browser = Mock()
        browser.close.side_effect = stopped.set
        factory = Mock(return_value=browser)
        worker = BrowserWorkerBase(None, None, factory, stopped.is_set, stopped.set)
        with self.assertRaises(StopRequestedError):
            worker.restart_browser()
        factory.assert_called_once()

    def test_wait_checks_stop_before_calling_selenium(self):
        predicate = Mock()
        stop_check = Mock(side_effect=StopRequestedError("stop"))
        wait = InterruptibleWait(Mock(), 1, stop_check)
        for method in (wait.until, wait.until_not):
            with self.assertRaises(StopRequestedError):
                method(predicate)
        predicate.assert_not_called()


class WorkerLifecycleChecks(unittest.TestCase):
    def test_empty_and_stopped_pools_do_not_construct_workers(self):
        factory = Mock()
        run_workers([], 4, factory, lambda: False)
        run_workers([(1, ["user"])], 4, factory, lambda: True)
        factory.assert_not_called()

    def test_factory_failure_reaches_the_calling_thread(self):
        factory = Mock(side_effect=RuntimeError("driver startup failed"))
        with self.assertRaises(WorkerPoolError) as caught:
            run_workers([(1, ["user"])], 4, factory, lambda: False)
        self.assertEqual(str(caught.exception.__cause__), "driver startup failed")
        factory.assert_called_once()

    def test_failed_start_does_not_drop_its_row(self):
        worker = Mock()
        factory = Mock(side_effect=[RuntimeError("first startup failed"), worker])
        with self.assertRaises(WorkerPoolError):
            run_workers([(1, ["a"]), (2, ["b"])], 2, factory, lambda: False)
        processed = sorted(args.args[0] for args in worker.process_row.call_args_list)
        self.assertEqual(processed, [1, 2])
        worker.close.assert_called_once()

    def test_broken_exception_hook_reaches_caller(self):
        worker = Mock()
        worker.process_row.side_effect = ValueError("row failed")
        worker.handle_unexpected_error.side_effect = RuntimeError("hook failed")
        with self.assertRaises(WorkerPoolError):
            run_workers([(1, ["user"])], 1, lambda: worker, lambda: False)


class LauncherLifecycleChecks(unittest.TestCase):
    def test_group_termination_is_not_sent_twice(self):
        process = object.__new__(OwnedToolProcess)
        process.pid = 123456
        process._termination_lock = threading.Lock()
        process._group_killed = False
        with patch("launcher_core.process_lifecycle.os.getpgrp", return_value=789, create=True):
            with patch("launcher_core.process_lifecycle.os.killpg", create=True) as kill_group:
                process._signal_group(9)
                process._signal_group(9)
        kill_group.assert_called_once_with(123456, 9)

    def test_windows_force_stop_targets_pid_tree_not_image_name(self):
        process = object.__new__(OwnedToolProcess)
        process.pid = 123456
        process._windows = True
        process._cleanup_done = threading.Event()
        process._cleanup_error = None
        process._process = Mock()
        process._process.poll.return_value = None
        with patch("launcher_core.process_lifecycle.subprocess.CREATE_NO_WINDOW", 0, create=True):
            with patch("launcher_core.process_lifecycle.subprocess.run", return_value=SimpleNamespace(returncode=0)) as run:
                process.kill_tree()
        self.assertEqual(run.call_args.args[0], ["taskkill", "/PID", "123456", "/T", "/F"])

    def test_stop_before_launch_returns_is_applied_to_new_process(self):
        for force in (False, True):
            with self.subTest(force=force), tempfile.TemporaryDirectory() as directory:
                entered, release = threading.Event(), threading.Event()
                process = Mock(stdout=io.StringIO(""))
                process.poll.return_value = None
                process.wait.return_value = 130
                controller = ToolRunController(append_log=Mock(), set_status=Mock(), set_progress=Mock(), set_running=Mock())

                def launch(*args):
                    entered.set()
                    if not release.wait(3):
                        raise RuntimeError("test launch timed out")
                    return process

                with patch("launcher_core.run_controller.create_stop_file_path", return_value=Path(directory) / "stop.flag"):
                    with patch("launcher_core.run_controller.start_tool_subprocess", side_effect=launch):
                        controller.start("test", "fixture")
                        thread = controller.run_thread
                        self.assertTrue(entered.wait(1))
                        try:
                            if force:
                                self.assertTrue(controller.request_force_stop())
                            else:
                                self.assertTrue(controller.request_stop())
                        finally:
                            release.set()
                        thread.join(3)
                        self.assertFalse(thread.is_alive())
                self.assertFalse(controller.is_running)
                if force:
                    process.kill_tree.assert_called()
                else:
                    process.request_stop.assert_called_once()


class ProcessHarness:
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.processes = []
        self.addCleanup(self.close_processes)

    def close_processes(self):
        for process in self.processes:
            process.kill_tree()
            process.wait(timeout=5)
            if process.stdout:
                process.stdout.close()

    def launch(self, mode):
        stop_file = Path(self.directory.name) / f"stop-{len(self.processes)}.flag"
        env = {"LOTTERY_TEST_MODE": mode, "LOTTERY_TEST_PYTHON": sys.executable}
        fixture = str(APP_DIR / "scripts/fixtures/lifecycle_tool.py")
        executable = os.environ.get("LOTTERY_TEST_EXECUTABLE")
        with patch.dict(os.environ, env):
            if executable:
                with patch("launcher_core.tool_process.build_tool_subprocess_command", return_value=[executable, "--run-tool", fixture]):
                    process = start_tool_subprocess(fixture, stop_file)
            else:
                process = start_tool_subprocess(fixture, stop_file)
        self.processes.append(process)
        return process, stop_file

    def read_line(self, process, prefix):
        deadline = time.monotonic() + 20
        lines = []
        while time.monotonic() < deadline:
            ready, _, _ = select.select([process.stdout], [], [], 0.2)
            if not ready:
                continue
            line = process.stdout.readline()
            lines.append(line)
            if line.startswith(prefix):
                return line.strip()
            if not line:
                break
        self.fail("fixture did not become ready: " + "".join(lines))

    def assert_pid_exits(self, pid):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            result = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True)
            if result.returncode or result.stdout.strip().startswith("Z"):
                return
            time.sleep(0.05)
        self.fail(f"owned process is still alive: {pid}")

@unittest.skipIf(sys.platform == "win32", "POSIXプロセスグループの実機テスト")
class ProcessIntegrationChecks(ProcessHarness, unittest.TestCase):
    def test_force_stop_kills_descendant_but_not_other_run(self):
        target, _ = self.launch("tree")
        child_pid = int(self.read_line(target, "CHILD ").split()[1])
        unrelated, _ = self.launch("cooperative")
        self.read_line(unrelated, "READY")
        target.kill_tree()
        target.wait(timeout=5)
        self.assert_pid_exits(child_pid)
        self.assertIsNone(unrelated.poll())

    def test_parent_crash_reaps_descendant_and_closes_log_pipe(self):
        process, _ = self.launch("crash")
        child_pid = int(self.read_line(process, "CHILD ").split()[1])
        self.assertEqual(process.wait(timeout=5), 7)
        self.assert_pid_exits(child_pid)
        self.assertEqual(process.stdout.read(), "")

    def test_stop_file_only_is_observed_without_signal(self):
        process, stop_file = self.launch("cooperative")
        self.read_line(process, "READY")
        stop_file.touch()
        self.assertEqual(process.wait(timeout=5), 130)


@unittest.skipIf(sys.platform == "win32", "POSIXプロセスグループの実機テスト")
class ChromeIntegrationChecks(ProcessHarness, unittest.TestCase):
    @unittest.skipUnless("--chrome" in sys.argv, "--chromeで明示実行")
    def test_real_chrome_normal_and_forced_stop(self):
        self.assertTrue(os.environ.get("LOTTERY_TEST_CHROMEDRIVER"), "検証用chromedriverパスが必要です")
        for force in (False, True):
            with self.subTest(force=force):
                process, stop_file = self.launch("chrome")
                driver_pid = int(self.read_line(process, "DRIVER ").split()[1])
                members = subprocess.check_output(["ps", "-axo", "pid=,pgid="], text=True)
                owned_pids = [int(row.split()[0]) for row in members.splitlines() if len(row.split()) == 2 and int(row.split()[1]) == process.pid]
                self.assertIn(driver_pid, owned_pids)
                if force:
                    process.kill_tree()
                else:
                    request_process_stop(process, stop_file)
                process.wait(timeout=10)
                for pid in owned_pids:
                    self.assert_pid_exits(pid)


def main():
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    diagnostics = io.StringIO()
    with redirect_stdout(diagnostics), redirect_stderr(diagnostics):
        result = unittest.TextTestRunner(stream=sys.__stderr__, verbosity=1).run(suite)
    if not result.wasSuccessful():
        print(diagnostics.getvalue())
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

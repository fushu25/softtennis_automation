"""外部サイト・実シート・Chromeを使わずに共通処理の契約を検証する。"""

import ast
import importlib
import io
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

APP_DIR = Path(__file__).resolve().parents[1]
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from core import lottery_common, tool_runtime
from core.account_worker import BrowserWorkerBase, SimpleAccountWorker
from core.browser import BaseBrowser
from core.environment import env_int, env_path, env_str, resolve_workers
from core.errors import LoginSkipError, NetworkUnavailableError, TransientSiteError, is_network_error
from core.lottery_progress import ProgressReporter, SimpleProgressTracker
from core.lottery_sheets import build_sheets_service
from core.stop_control import StopController, create_stop_api, env_stop_requested
from core.text_normalizer import TextNormalizer
from core.worker_pool import run_workers
from launcher_core.tool_process import load_tool_module
from launcher_core import settings_store
from tool_registry import TOOL_REGISTRY


class SettingsRecoveryChecks(unittest.TestCase):
    def test_range_normalization_preserves_the_sheet_name(self):
        value = "'前半;後半! A''組'!$C$3；$H"
        self.assertEqual(settings_store.normalize_a1_range(value), "'前半;後半! A''組'!$C$3:$H")
        self.assertTrue(settings_store.looks_like_a1_range(value))
        self.assertFalse(settings_store.looks_like_a1_range("シート!A!F"))

    def test_corrupt_settings_distinguish_backup_from_defaults(self):
        with tempfile.TemporaryDirectory() as directory:
            primary, backup = (Path(directory) / name for name in ("settings.json", "backup.json"))
            with patch.object(settings_store, "CONFIG_PATH", primary), \
                 patch.object(settings_store, "SETTINGS_BACKUP_PATH", backup), \
                 patch.object(settings_store, "_settings_recovery_notice", ""):
                primary.write_bytes(b"\xff")
                backup.write_text('{"max_retries_per_user": 37}', encoding="utf-8")
                self.assertEqual(settings_store.load_settings()["max_retries_per_user"], 37)
                self.assertIn("バックアップ", settings_store.get_settings_recovery_notice())
                backup.write_text("{", encoding="utf-8")
                self.assertEqual(settings_store.load_settings(), settings_store.SETTINGS_DEFAULTS)
                self.assertIn("初期値", settings_store.get_settings_recovery_notice())
                primary.write_text('{"max_retries_per_user": 9}', encoding="utf-8")
                self.assertEqual(settings_store.load_settings()["max_retries_per_user"], 9)
                self.assertEqual(settings_store.get_settings_recovery_notice(), "")


class CoreContractChecks(unittest.TestCase):
    def test_compatibility_exports_keep_same_class_identity(self):
        expected = {
            "BaseBrowser": BaseBrowser,
            "LoginSkipError": LoginSkipError,
            "NetworkUnavailableError": NetworkUnavailableError,
            "TransientSiteError": TransientSiteError,
            "StopController": StopController,
            "TextNormalizer": TextNormalizer,
            "build_sheets_service": build_sheets_service,
        }
        for name, implementation in expected.items():
            with self.subTest(name=name):
                self.assertIs(getattr(lottery_common, name), implementation)
        self.assertIs(tool_runtime.BrowserWorkerBase, BrowserWorkerBase)
        self.assertIs(tool_runtime.SimpleAccountWorker, SimpleAccountWorker)
        self.assertIs(tool_runtime.create_stop_api, create_stop_api)
        self.assertIs(tool_runtime.run_workers, run_workers)

    def test_all_launcher_tools_load_without_starting_work(self):
        with patch("core.browser.webdriver.Chrome", side_effect=AssertionError("unexpected browser")):
            with patch("core.lottery_sheets.build_sheets_service", side_effect=AssertionError("unexpected Sheets")):
                for tool in TOOL_REGISTRY:
                    with self.subTest(tool=tool["name"]):
                        module = load_tool_module(APP_DIR / tool["filename"])
                        for name in ("main", "request_stop", "should_stop", "request_force_stop"):
                            self.assertTrue(callable(getattr(module, name)))

    def test_new_production_imports_do_not_use_compatibility_facade(self):
        for directory in ("core", "tools", "launcher_core"):
            for path in (APP_DIR / directory).glob("*.py"):
                tree = ast.parse(path.read_text(encoding="utf-8"))
                for node in ast.walk(tree):
                    if isinstance(node, ast.ImportFrom):
                        self.assertNotEqual(node.module, "core.lottery_common", str(path))

    def test_settings_sheets_and_text_do_not_require_selenium(self):
        result = subprocess.run(
            [sys.executable, "-B", "-c", "import sys; from core import tool_config, lottery_sheets, text_normalizer; assert 'selenium' not in sys.modules"],
            cwd=APP_DIR,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_environment_fallbacks(self):
        for raw, expected in (("", 3), ("abc", 3), ("0", 3), ("-1", 3), (" 7 ", 7)):
            with self.subTest(raw=raw), patch.dict(os.environ, {"LOTTERY_WORKERS": raw}):
                self.assertEqual(resolve_workers(3), expected)
                self.assertEqual(env_int("LOTTERY_WORKERS", 3), expected)
        with patch.dict(os.environ, {"CHECK_STRING": " value ", "CHECK_PATH": " /tmp/key.json "}):
            self.assertEqual(env_str("CHECK_STRING", "fallback"), "value")
            self.assertEqual(env_path("CHECK_PATH", Path("default")), Path("/tmp/key.json"))

    def test_output_normalization(self):
        for text, expected in (("２０２６／０３／０４", "3/4"), ("3月4日(水)", "3/4"), ("", "")):
            with self.subTest(text=text):
                self.assertEqual(TextNormalizer.normalize_date_text(text), expected)
        self.assertEqual(TextNormalizer.normalize_time_text("１７：００～１９：００"), "17:00-19:00")
        self.assertEqual(TextNormalizer.normalize_place_text("公園：光が丘公園 人工芝 2面"), "光")
        self.assertEqual(TextNormalizer.normalize_limit_text("一時停止期間：2026年1月31日～2026年3月1日"), "2026/1/31～2026/3/1")
        self.assertEqual(TextNormalizer.normalize_row_triplets([" user ", "3月4日", "17-19", "猿江恩賜公園"]), ["user", "3/4", "17:00-19:00", "猿江"])

    def test_exception_chain_classification(self):
        network_error = RuntimeError("wrapper")
        network_error.__cause__ = ValueError("net::ERR_NAME_NOT_RESOLVED")
        network_error.__cause__.__context__ = network_error
        self.assertTrue(is_network_error(network_error))
        self.assertFalse(is_network_error(RuntimeError("net::ERR_CONNECTION_TIMED_OUT")))

    def test_input_row_numbers_and_first_occurrence_are_preserved(self):
        sheets = Mock()
        sheets.read_input_rows.return_value = [["会員番号"], [], ["user-a"], ["user-b"], ["user-a"]]
        rows = tool_runtime.load_input_rows(sheets)
        self.assertEqual(rows, [(3, ["user-a"]), (4, ["user-b"]), (5, ["user-a"])])
        self.assertEqual(tool_runtime.build_row_index_by_user(rows), {"user-a": 3, "user-b": 4})
        self.assertEqual(tool_runtime.count_pending_users(rows, lambda user_id: user_id == "user-a"), 1)


class LoginChecks(unittest.TestCase):
    def setUp(self):
        self.browser = object.__new__(BaseBrowser)
        self.browser.driver = Mock(page_source="home")
        self.browser.wait = Mock()
        for name in ("safe_get", "safe_click", "safe_send_keys", "wait_login_settled"):
            setattr(self.browser, name, Mock())
        self.browser.consume_alert_text = Mock(return_value="")
        self.browser.detect_login_error = Mock(return_value=False)
        self.sleep_patch = patch("core.browser.time.sleep")
        self.sleep_patch.start()
        self.addCleanup(self.sleep_patch.stop)

    def login(self, **overrides):
        options = dict(url_top="https://example.invalid", login_button_id="btn-login", user_id_id="userId", password_id="password", submit=None, nav_home_id="nav-home")
        options.update(overrides)
        self.browser.login_common("user", "test-password", **options)

    def test_normal_login_waits_for_home(self):
        self.login()
        self.browser.safe_get.assert_called_once_with("https://example.invalid")
        self.assertEqual(self.browser.safe_click.call_args_list, [call("id", "btn-login"), call("id", "btn-go")])
        self.assertEqual(self.browser.safe_send_keys.call_args_list, [call("id", "userId", "user"), call("id", "password", "test-password")])
        self.assertEqual(self.browser.wait.until.call_count, 2)
        self.browser.wait_login_settled.assert_called_once()

    def test_login_alert_is_skip_with_reason(self):
        self.browser.consume_alert_text.return_value = "入力された利用者番号は無効です。"
        with self.assertRaises(LoginSkipError) as caught:
            self.login()
        self.assertEqual(caught.exception.kind, "login")
        self.assertEqual(caught.exception.reason, "入力された利用者番号は無効です。")

    def test_transient_alert_is_retry_not_skip(self):
        self.browser.consume_alert_text.return_value = "データ通信を正しく行うことができませんでした"
        with self.assertRaises(TransientSiteError):
            self.login()

    def test_penalty_is_skip_for_normal_tools(self):
        self.browser.driver.page_source = "一時停止期間中です"
        with self.assertRaises(LoginSkipError) as caught:
            self.login()
        self.assertEqual(caught.exception.kind, "penalty")

    def test_expiry_login_keeps_penalty_exception_policy(self):
        module = importlib.import_module("tools.アカウント期限確認")
        browser = object.__new__(module.LimitBrowser)
        browser.config = SimpleNamespace(password="test-password", url_top="https://example.invalid")
        browser.login_common = Mock()
        browser.capture_penalty_note = Mock(return_value="一時停止期間中：2026/01/31～2026/03/01")
        browser.wait = Mock()
        browser.login("user")
        self.assertEqual(browser.login_common.call_args.kwargs["penalty_text"], "")
        self.assertIsNone(browser.login_common.call_args.kwargs["nav_home_id"])
        self.assertEqual(browser.penalty_note, "一時停止期間中：2026/01/31～2026/03/01")
        browser.wait.until.assert_called_once()


    def test_expiry_still_reads_expiry_after_penalty(self):
        module = importlib.import_module("tools.アカウント期限確認")
        browser = object.__new__(module.LimitBrowser)
        browser.penalty_note = "一時停止期間中：2026/01/31～2026/03/01"
        browser.driver = Mock(page_source='<table class="table sp-table"><tr></tr><tr></tr><tr><td>2027年1月31日</td></tr></table>')
        browser.safe_js = Mock()
        browser.wait = Mock()
        self.assertEqual(browser.extract_penalty_and_limit("user"), ["user", "一時停止期間中：2026/01/31～2026/03/01", "2027/1/31"])
        browser.safe_js.assert_called_once_with("doAction(document.form1, gRsvWTransUserUpdateItemSetAction)", sleep=0.7)


class LotteryApplyChecks(unittest.TestCase):
    def test_select_by_id_selects_visible_candidate_after_dom_update(self):
        module = importlib.import_module("tools.抽選申し込み")

        class FakeOption:
            def __init__(self, value):
                self.value = value
                self.selected = False

            def get_attribute(self, name):
                return self.value if name == "value" else ""

        class FakeSelectElement:
            def __init__(self):
                self.options = [FakeOption(""), FakeOption("2-1")]

            def is_displayed(self):
                return True

            def is_enabled(self):
                return True

        class FakeSelect:
            def __init__(self, element):
                self.element = element
                self.options = element.options

            def select_by_value(self, value):
                for option in self.options:
                    option.selected = option.value == value

            @property
            def first_selected_option(self):
                return next(option for option in self.options if option.selected)

        class FakeDriver:
            def __init__(self, element):
                self.element = element

            def find_elements(self, by, selector):
                return [self.element]

            def find_element(self, by, selector):
                return self.element

        browser = object.__new__(module.LotteryBrowser)
        element = FakeSelectElement()
        browser.wait = Mock()
        browser.wait.until.side_effect = lambda condition, message="": condition(
            FakeDriver(element)
        )

        with patch.object(module, "Select", FakeSelect):
            browser.select_by_id(module.Locators.APPLY, "2-1", wait_option=True)

        self.assertTrue(element.options[1].selected)
        browser.wait.until.assert_called_once()

    def test_apply_step_wait_uses_configured_delay(self):
        module = importlib.import_module("tools.抽選申し込み")
        browser = object.__new__(module.LotteryBrowser)
        browser.config = SimpleNamespace(apply_step_wait_sec=3)
        browser.check_stopped = Mock()

        with patch.object(module.time, "sleep") as sleep:
            browser.pause_between_apply_steps()

        sleep.assert_called_once_with(3)
        self.assertEqual(browser.check_stopped.call_count, 2)

    def test_submit_keeps_send_operation_and_waits_for_receipt_before_navigation(self):
        module = importlib.import_module("tools.抽選申し込み")
        browser = object.__new__(module.LotteryBrowser)
        events = []
        browser.select_by_id = Mock(side_effect=lambda *args, **kwargs: events.append("select"))
        browser.pause_between_apply_steps = Mock(side_effect=lambda: events.append("pause"))
        browser.safe_js = Mock(side_effect=lambda *args, **kwargs: events.append("send"))
        browser.driver = Mock()
        browser.is_application_complete = Mock(side_effect=lambda: events.append("check") or False)
        browser.wait_for_application_complete = Mock(side_effect=lambda: events.append("wait_complete"))

        browser.submit_application(2)

        browser.select_by_id.assert_called_once_with(module.Locators.APPLY, "2-1", wait_option=True)
        browser.safe_js.assert_called_once_with(
            "sendLotApply(document.form1, gLotWInstLotApplyAction);"
        )
        browser.driver.execute_script.assert_not_called()
        browser.wait_for_application_complete.assert_called_once_with()
        self.assertEqual(events, ["select", "pause", "send", "pause", "check", "pause", "wait_complete"])


class LotteryCompletionChecks(unittest.TestCase):
    def setUp(self):
        self.module = importlib.import_module("tools.抽選申し込み")
        self.browser = object.__new__(self.module.LotteryBrowser)
        self.browser.config = SimpleNamespace(recaptcha_wait_sec=1, recaptcha_poll_sec=0)
        self.browser.driver = Mock()
        self.browser.check_stopped = Mock()
        self.browser.pause_between_apply_steps = Mock()
        self.browser.consume_alert_text = Mock(return_value="")

    def test_only_visible_completion_article_with_success_text_is_complete(self):
        for text, visible, expected in [
            ("抽選申込み完了\n抽選の申込みが完了しました。", True, True),
            ("抽選の申込みが完了しました。", False, False),
            ("抽選申込み完了", True, False),
            ("抽選申込み内容を確認してください。", True, False),
        ]:
            with self.subTest(text=text, visible=visible):
                self.browser.driver.find_elements.return_value = [
                    Mock(text=text, is_displayed=Mock(return_value=visible))
                ]
                self.assertEqual(self.browser.is_application_complete(), expected)
                self.browser.driver.find_elements.assert_called_with(
                    self.module.By.CSS_SELECTOR, "main#plwdc1000 article#fin-lottery"
                )

    def test_calendar_alone_is_not_complete(self):
        self.browser.driver.find_elements.side_effect = lambda by, value: (
            [Mock(is_displayed=Mock(return_value=True))] if value == "bname" else []
        )
        self.assertTrue(self.browser.is_lottery_page_ready())
        self.assertFalse(self.browser.is_application_complete())

    def test_wait_accepts_existing_confirmation_then_observes_completion(self):
        self.browser.is_application_complete = Mock(side_effect=[False, True])
        with patch.object(self.module.time, "sleep"):
            self.browser.wait_for_application_complete()
        self.browser.driver.find_element.return_value.send_keys.assert_called_once_with(self.module.Keys.ENTER)
        self.browser.consume_alert_text.assert_called_once_with()
        self.browser.driver.execute_script.assert_not_called()

    def test_wait_does_not_press_submit_again_after_completion(self):
        self.browser.is_application_complete = Mock(return_value=True)
        self.browser.wait_for_application_complete()
        self.browser.driver.find_element.assert_not_called()

    def test_missing_completion_times_out(self):
        from selenium.common.exceptions import NoSuchElementException
        self.browser.is_application_complete = Mock(return_value=False)
        self.browser.driver.find_element.side_effect = NoSuchElementException()
        with patch.object(self.module.time, "monotonic", side_effect=[0, 0, 2]), patch.object(self.module.time, "sleep"):
            with self.assertRaisesRegex(TimeoutError, "申込み完了ページ"):
                self.browser.wait_for_application_complete()
        self.browser.driver.execute_script.assert_not_called()

    def test_stop_is_not_swallowed_while_waiting(self):
        from core.errors import StopRequestedError
        self.browser.check_stopped.side_effect = StopRequestedError()
        with self.assertRaises(StopRequestedError):
            self.browser.wait_for_application_complete()
        self.browser.driver.find_element.assert_not_called()

    def run_worker(self, *, entries=2, retries=2, continuation_failure=False, submit_failure=False):
        """本番ワーカーを実行し、進捗保存とページ操作の順序・再試行対象を記録する。"""
        worker = object.__new__(self.module.AccountWorker)
        worker.config = SimpleNamespace(max_retries_per_user=retries, bot_alert_text="確認チェック要求")
        worker.browser = Mock()
        worker.browser.consume_alert_text.return_value = ""
        worker.recover_browser_to_top = Mock()
        worker.stop_for_network_error = Mock(return_value=False)
        worker.progress = Mock()
        events, records = [], []

        def apply(user, spec):
            events.append(("apply", spec.pref_index))
            if submit_failure:
                raise self.module.SubmissionOutcomeUnknownError("申込み完了ページを確認できませんでした")
            return {"place": "猿江", "date": "10/1", "time": "17:00-19:00"}

        def record(user, pref, status, expected, note, row):
            records.append((pref, status))
            events.append((status, pref))

        def continue_application():
            events.append(("continue",))
            if continuation_failure:
                raise TimeoutError("カレンダー復帰失敗")

        worker.browser.apply_lottery.side_effect = apply
        worker.browser.continue_application.side_effect = continue_application
        worker.progress.append_progress.side_effect = record
        with patch.object(self.module, "should_stop", return_value=False), patch.object(self.module.time, "sleep"):
            worker.apply_with_retries("test-user", [SimpleNamespace(pref_index=i+1) for i in range(entries)], 1)
        return worker, events, records

    def test_done_is_saved_before_continuing_to_next_preference(self):
        worker, events, records = self.run_worker()
        self.assertEqual(events, [("apply", 1), ("DONE", 1), ("continue",), ("apply", 2), ("DONE", 2)])
        self.assertEqual(records, [(1, "DONE"), (2, "DONE")])
        worker.browser.logout.assert_called_once_with()

    def test_failed_continuation_retries_only_next_preference(self):
        worker, events, records = self.run_worker(continuation_failure=True)
        self.assertEqual([e for e in events if e[0] == "apply"], [("apply", 1), ("apply", 2)])
        self.assertEqual(records, [(1, "DONE"), (2, "DONE")])
        self.assertEqual(worker.browser.login.call_count, 2)

    def test_exhausted_continuation_keeps_first_done(self):
        _, _, records = self.run_worker(retries=1, continuation_failure=True)
        self.assertEqual(records, [(1, "DONE"), (2, "ERROR")])

    def test_unconfirmed_submission_never_records_done(self):
        _, events, records = self.run_worker(entries=2, submit_failure=True)
        self.assertEqual(records, [(1, "UNKNOWN")])
        self.assertEqual(events.count(("apply", 1)), 1)
        self.assertNotIn(("apply", 2), events)
        self.assertNotIn(("continue",), events)

    def test_submit_application_raises_outcome_unknown_after_send(self):
        from core.errors import StopRequestedError, SubmissionOutcomeUnknownError

        for exc in (TimeoutError("完了確認タイムアウト"), StopRequestedError("停止")):
            with self.subTest(exc=type(exc).__name__):
                browser = object.__new__(self.module.LotteryBrowser)
                hook_calls = []
                browser.select_by_id = Mock()
                browser.pause_between_apply_steps = Mock()
                browser.safe_js = Mock()
                browser.is_application_complete = Mock(return_value=False)
                browser.wait_for_application_complete = Mock(side_effect=exc)
                with self.assertRaises(SubmissionOutcomeUnknownError):
                    browser.submit_application(1, before_submit=lambda pref: hook_calls.append(pref))
                self.assertEqual(hook_calls, [1])
                browser.safe_js.assert_called_once_with("sendLotApply(document.form1, gLotWInstLotApplyAction);")

    def test_last_preference_does_not_need_calendar_return(self):
        worker, _, records = self.run_worker(entries=1)
        self.assertEqual(records, [(1, "DONE")])
        worker.browser.continue_application.assert_not_called()
        worker.browser.logout.assert_called_once_with()


class StopChecks(unittest.TestCase):
    def test_stop_api_is_bound_to_one_controller(self):
        controller, request_stop, should_stop, register, force_stop = create_stop_api()
        for method in (request_stop, should_stop, register, force_stop):
            self.assertIs(method.__self__, controller)

    def test_file_and_environment_stop_share_predicate(self):
        with tempfile.TemporaryDirectory() as directory:
            stop_path = Path(directory) / "stop.flag"
            with patch.dict(os.environ, {"LOTTERY_STOP_FILE": str(stop_path), "LOTTERY_STOP": ""}):
                controller = StopController()
                self.assertFalse(env_stop_requested())
                self.assertFalse(controller.should_stop())
                stop_path.touch()
                self.assertTrue(env_stop_requested())
                self.assertTrue(controller.should_stop())
            with patch.dict(os.environ, {"LOTTERY_STOP_FILE": "", "LOTTERY_STOP": "1"}):
                self.assertTrue(controller.should_stop())

    def test_stop_closes_only_registered_browser(self):
        with patch.dict(os.environ, {"LOTTERY_STOP_FILE": "", "LOTTERY_STOP": ""}):
            controller = StopController()
            owned = Mock(spec=["quit"])
            unrelated = Mock(spec=["quit"])
            controller.register_driver_process(owned)
            controller.request_stop()
            self.assertTrue(controller.should_stop())
            self.assertTrue(controller.wait_for_cleanup())
            owned.quit.assert_called_once()
            unrelated.quit.assert_not_called()
            controller.reset()
            self.assertFalse(controller.should_stop())

    def test_force_stop_terminates_registered_service(self):
        controller = StopController()
        process = Mock(spec=["pid", "terminate", "kill"], pid=123)
        controller.register_driver_process(process)
        with patch("core.stop_control.time.sleep"):
            controller.request_force_stop()
            self.assertTrue(controller.wait_for_cleanup())
        process.terminate.assert_called_once()
        process.kill.assert_called_once()


class WorkerChecks(unittest.TestCase):
    def setUp(self):
        self.config = SimpleNamespace(max_retries_per_user=2, url_top="https://example.invalid", bot_alert_text="bot-warning", bot_alert_cooldown_sec=3)
        self.progress = Mock()
        self.progress.is_done.return_value = False
        self.browser = Mock()
        self.browser.is_network_error_page.return_value = False
        self.browser.consume_alert_text.return_value = ""
        self.factory = Mock(return_value=self.browser)
        self.process_account = Mock(return_value=["user", "result"])
        self.stopped = threading.Event()
        self.worker = SimpleAccountWorker(self.config, self.progress, self.factory, self.process_account, self.stopped.is_set, self.stopped.set, output_width=4)
        self.sleep_patch = patch("core.account_worker.time.sleep")
        self.sleep_patch.start()
        self.addCleanup(self.sleep_patch.stop)

    def test_success_writes_one_result_and_logs_out(self):
        self.worker.process_row(3, ["user"])
        self.progress.append_progress.assert_called_once_with(3, ["user", "result"])
        self.browser.logout.assert_called_once()

    def test_done_account_is_not_logged_in(self):
        self.progress.is_done.return_value = True
        self.worker.process_row(3, ["user"])
        self.browser.login.assert_not_called()

    def test_login_skip_writes_padded_reason_without_retry(self):
        self.browser.login.side_effect = LoginSkipError("invalid")
        self.worker.process_row(3, ["user"])
        self.browser.login.assert_called_once_with("user")
        self.progress.append_progress.assert_called_once_with(3, ["user", "invalid", "", ""])
        self.process_account.assert_not_called()

    def test_retry_limit_reports_failure(self):
        self.browser.login.side_effect = RuntimeError("timeout")
        self.worker.process_row(3, ["user"])
        self.assertEqual(self.browser.login.call_count, 2)
        self.progress.report_failure.assert_called_once_with("user")
        self.progress.append_progress.assert_not_called()

    def test_retry_can_succeed(self):
        self.browser.login.side_effect = [RuntimeError("timeout"), None]
        self.worker.process_row(3, ["user"])
        self.assertEqual(self.browser.login.call_count, 2)
        self.progress.append_progress.assert_called_once()
        self.progress.report_failure.assert_not_called()

    def test_transient_exhaustion_remains_pending(self):
        self.browser.login.side_effect = TransientSiteError("temporary")
        self.worker.process_row(3, ["user"])
        self.assertEqual(self.browser.login.call_count, 2)
        self.progress.append_progress.assert_not_called()
        self.progress.report_failure.assert_not_called()

    def test_network_failure_requests_stop(self):
        self.browser.login.side_effect = NetworkUnavailableError("offline")
        self.worker.process_row(3, ["user"])
        self.assertTrue(self.stopped.is_set())
        self.browser.login.assert_called_once()
        self.progress.append_progress.assert_not_called()

    def test_stopped_worker_does_not_recover_or_restart(self):
        self.stopped.set()
        self.worker.process_row(3, ["user"])
        self.worker.restart_browser()
        self.worker.recover_browser_to_top("user")
        self.factory.assert_called_once()
        self.browser.login.assert_not_called()
        self.browser.safe_get.assert_not_called()

    def test_stop_during_failed_request_prevents_retry(self):
        def stop_during_login(user_id):
            self.stopped.set()
            raise RuntimeError("closed")
        self.browser.login.side_effect = stop_during_login
        self.worker.process_row(3, ["user"])
        self.browser.login.assert_called_once()
        self.progress.report_failure.assert_not_called()
        self.browser.safe_get.assert_not_called()

    def test_rows_are_dispatched_once_even_after_row_exception(self):
        for worker_count in (1, 3):
            with self.subTest(workers=worker_count):
                processed = []
                workers = []
                lock = threading.Lock()

                def process_row(row_index, row):
                    with lock:
                        processed.append(row_index)
                    if row_index == 2:
                        raise RuntimeError("row failed")

                def create_worker():
                    worker = Mock()
                    worker.process_row.side_effect = process_row
                    with lock:
                        workers.append(worker)
                    return worker

                with patch.dict(os.environ, {"LOTTERY_STOP": "", "LOTTERY_STOP_FILE": ""}):
                    run_workers([(index, [str(index)]) for index in range(6)], worker_count, create_worker, lambda: False)
                self.assertEqual(sorted(processed), list(range(6)))
                self.assertGreaterEqual(len(workers), 1)
                self.assertLessEqual(len(workers), worker_count)
                self.assertEqual(sum(worker.handle_unexpected_error.call_count for worker in workers), 1)
                for worker in workers:
                    worker.close.assert_called_once()


class ProgressChecks(unittest.TestCase):
    def setUp(self):
        self.sheets = Mock()
        self.sheets.config.delete_progress_sheet = True
        self.progress = SimpleProgressTracker(self.sheets, ["会員番号", "結果"])

    def test_failed_write_does_not_mark_done_or_advance_bar(self):
        reporter = ProgressReporter(1)
        self.progress.set_reporter(reporter)
        self.sheets.append_progress_rows.side_effect = RuntimeError("write failed")
        with self.assertRaises(RuntimeError):
            self.progress.append_progress(1, ["user", "result"])
        self.assertFalse(self.progress.is_done("user"))
        self.assertEqual(reporter.current, 0)

    def test_failed_output_keeps_recovery_sheet(self):
        self.sheets.load_progress_rows.return_value = [[1, "user", "result"]]
        self.sheets.load_output_rows.return_value = []
        self.sheets.append_output_rows.side_effect = RuntimeError("write failed")
        with self.assertRaises(RuntimeError):
            self.progress.flush_progress_to_output({"user": 1})
        self.sheets.delete_progress_sheet.assert_not_called()

    def test_restore_sorts_and_deduplicates(self):
        self.sheets.load_progress_rows.return_value = [[3, "user-b", "b"], [2, "user-a", "a"], [2, "user-a", "a"]]
        self.sheets.load_output_rows.return_value = [["user-b", "b"]]
        self.assertEqual(self.progress.flush_progress_to_output({}), 1)
        self.sheets.append_output_rows.assert_called_once_with([["user-a", "a"]])
        self.sheets.delete_progress_sheet.assert_called_once()


class RuntimeChecks(unittest.TestCase):
    def test_runner_restores_before_work_and_flushes_after_work(self):
        config = SimpleNamespace(workers=3)
        header = ["会員番号", "結果"]
        sheets = Mock()
        sheets.read_input_rows.return_value = [["会員番号"], ["user"]]
        progress = Mock()
        progress.done_ids = set()
        progress.last_load_stats = {"output_done": 0, "progress_done": 0}
        progress.is_done.return_value = False
        progress.flush_progress_to_output.return_value = 0
        timeline = Mock()
        timeline.attach_mock(progress.flush_progress_to_output, "flush")
        timeline.attach_mock(progress.load_done_ids, "load_done")
        runner = Mock()
        timeline.attach_mock(runner, "run")
        should_stop = Mock(return_value=False)
        worker_factory = Mock()
        with patch("core.tool_runtime.SheetsClient", return_value=sheets):
            with patch("core.tool_runtime.SimpleProgressTracker", return_value=progress):
                with patch("core.tool_runtime.run_workers", runner):
                    tool_runtime.run_simple_account_tool(config, header, worker_factory, should_stop)
        self.assertEqual([event[0] for event in timeline.mock_calls], ["flush", "load_done", "run", "flush"])
        self.assertEqual(progress.flush_progress_to_output.call_args_list, [call({"user": 2}, delete_progress=True), call({"user": 2})])
        self.assertEqual(runner.call_args.args, ([(2, ["user"])], 3))
        self.assertIs(runner.call_args.kwargs["should_stop_func"], should_stop)
        runner.call_args.kwargs["worker_factory"]()
        worker_factory.assert_called_once_with(config, progress)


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

"""この実行で起動した子プロセスだけを終了する。プロセス名では検索しない。"""

import os
import signal
import subprocess
import sys
import threading


class OwnedToolProcess:
    def __init__(self, command, **options):
        self._windows = sys.platform == "win32"
        if self._windows:
            options["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            options["start_new_session"] = True
        self._process = subprocess.Popen(command, **options)
        self.pid = self._process.pid
        self.stdout = self._process.stdout
        self._cleanup_done = threading.Event()
        self._cleanup_error = None
        self._termination_lock = threading.Lock()
        self._group_killed = False
        self._monitor = threading.Thread(target=self._reap, name="tool-process-reaper", daemon=True)
        self._monitor.start()

    def poll(self):
        return self._process.poll()

    def wait(self, timeout=None):
        return_code = self._process.wait(timeout=timeout)
        if not self._cleanup_done.wait(timeout=timeout):
            raise subprocess.TimeoutExpired("tool cleanup", timeout)
        if self._cleanup_error:
            raise RuntimeError("子プロセスの終了処理に失敗しました") from self._cleanup_error
        return return_code

    def _reap(self):
        try:
            self._process.wait()
            if not self._windows:
                self._signal_group(signal.SIGKILL)
        except Exception as exc:
            self._cleanup_error = exc
        finally:
            self._cleanup_done.set()

    def request_stop(self):
        if not self._windows and self.poll() is None:
            try:
                self._process.send_signal(signal.SIGTERM)
            except ProcessLookupError:
                pass

    def kill_tree(self):
        if self._cleanup_done.is_set() and self._cleanup_error is None:
            return
        if not self._windows:
            self._signal_group(signal.SIGKILL)
        elif self.poll() is None:
            result = subprocess.run(
                ["taskkill", "/PID", str(self.pid), "/T", "/F"],
                capture_output=True,
                timeout=10,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            if result.returncode and self.poll() is None:
                raise RuntimeError("ツールの子プロセスを終了できませんでした")

    def _signal_group(self, signal_number):
        if self.pid == os.getpgrp():
            raise RuntimeError("ランチャー自身のプロセスグループは終了できません")
        with self._termination_lock:
            if self._group_killed:
                return
            try:
                os.killpg(self.pid, signal_number)
            except ProcessLookupError:
                pass
            self._group_killed = True

"""UIへの通知と、1回のツール実行の状態を管理する。"""

import re
import signal
import threading
import traceback
from dataclasses import dataclass
from pathlib import Path

from .process_lifecycle import OwnedToolProcess

from .tool_process import (
    create_stop_file_path,
    kill_process,
    remove_stop_file,
    request_process_force_stop,
    request_process_stop,
    start_tool_subprocess,
    write_stop_file,
)


PROGRESS_RE = re.compile(r"^PROGRESS\s+(\d+)\s*/\s*(\d+)(?:\s+(.*))?$")


def parse_progress_line(line):
    line = line.strip()
    if not line:
        return None
    match = PROGRESS_RE.match(line)
    if not match:
        return None
    current = match.group(1)
    total = match.group(2)
    total_int = max(int(total), 0)
    current_int = min(max(int(current), 0), total_int if total_int else 0)
    percent = int(round((current_int / total_int) * 100)) if total_int else 0
    return f"完了件数: {current_int} / {total_int}", percent


@dataclass
class ToolRun:
    name: str
    filename: str
    stop_file: Path
    process: OwnedToolProcess | None = None
    thread: threading.Thread | None = None
    stop_requested: bool = False
    force_stop_requested: bool = False


class ToolRunController:
    def __init__(self, *, append_log, set_status, set_progress, set_running, on_finished=None):
        self.append_log = append_log
        self.set_status = set_status
        self.set_progress = set_progress
        self.set_running = set_running
        self.on_finished = on_finished
        self._lock = threading.Lock()
        self._run = None

    @property
    def is_running(self):
        return self._run is not None

    @property
    def running(self):
        return self.is_running

    @property
    def run_thread(self):
        return self._run.thread if self._run else None

    @property
    def current_process(self):
        return self._run.process if self._run else None

    def start(self, name, filename):
        with self._lock:
            if self._run is not None:
                return False
            run = ToolRun(name, filename, create_stop_file_path())
            run.thread = threading.Thread(target=self._execute_tool, args=(run,), daemon=True)
            self._run = run
        try:
            self.set_running(True, name)
            self.set_status(f"{name} を実行中", "running")
            self.set_progress("完了件数: 0 / 0", 0)
            self.append_log(f"\n=== {name} 開始 ===\n")
            run.thread.start()
        except Exception:
            self._finish_run(run)
            raise
        return True

    def _execute_tool(self, run):
        process = None
        try:
            process = start_tool_subprocess(run.filename, run.stop_file)
            with self._lock:
                run.process = process
                force_stop = run.force_stop_requested
                stop = run.stop_requested
            if force_stop:
                request_process_force_stop(process, run.stop_file)
            elif stop:
                request_process_stop(process, run.stop_file)
            if process.stdout:
                for line in process.stdout:
                    self.append_log(line)
                    progress = parse_progress_line(line)
                    if progress:
                        self.set_progress(*progress)
            return_code = process.wait()
            if run.force_stop_requested:
                self.append_log("\n=== 強制停止しました ===\n")
            elif run.stop_requested or return_code in {130, -int(signal.SIGTERM)}:
                self.append_log("\n=== 停止しました ===\n")
            elif return_code == 0:
                self.append_log(f"\n=== {run.name} 完了 ===\n")
            else:
                self.append_log(f"\n=== エラー: {run.name} が終了コード {return_code} で終了しました ===\n")
        except Exception:
            return_code = 1
            self.append_log("\n=== エラー ===\n" + traceback.format_exc())
        finally:
            if process:
                try:
                    kill_process(process)
                except Exception:
                    self.append_log("⚠ 子プロセスの終了確認に失敗しました。\n" + traceback.format_exc())
                if process.stdout:
                    try:
                        process.stdout.close()
                    except OSError:
                        pass
            self._finish_run(run, return_code=locals().get("return_code", 1))

    def _finish_run(self, run, return_code=0):
        try:
            remove_stop_file(run.stop_file)
            self.set_status("待機中", "idle")
            self.set_progress("完了件数: 0 / 0", 0)
            self.set_running(False, run.name)
            if callable(self.on_finished):
                try:
                    self.on_finished(run.name, run.filename, return_code)
                except Exception:
                    pass
        finally:
            with self._lock:
                if self._run is run:
                    self._run = None

    def request_stop(self):
        with self._lock:
            run = self._run
            if run is None:
                return False
            run.stop_requested = True
            process = run.process
        self.append_log("\n=== 停止要求 ===\n")
        self.set_status("停止中...", "running")
        request_process_stop(process, run.stop_file)
        return True

    def request_force_stop(self):
        with self._lock:
            run = self._run
            if run is None:
                return False
            run.stop_requested = True
            run.force_stop_requested = True
            process = run.process
        self.append_log("\n=== 強制停止要求 ===\n")
        self.set_status("強制停止中...", "running")
        write_stop_file(run.stop_file)

        def stop_owned_process():
            try:
                kill_process(process)
            except Exception:
                self.append_log("⚠ 強制停止に失敗しました。\n" + traceback.format_exc())

        threading.Thread(target=stop_owned_process, name="tool-force-stop", daemon=True).start()
        return True

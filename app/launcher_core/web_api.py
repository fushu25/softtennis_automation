import json
import os

try:
    import webview
except Exception:
    webview = None

from .constants import CONFIG_PATH, DEFAULT_WORKERS
from .diagnostics import create_diagnostic_report
from .logging_utils import append_log_file
from .run_context import (
    apply_run_context_env,
    build_run_summary,
    get_tool_name,
    parse_worker_count,
    resolve_run_context,
)
from .run_controller import ToolRunController
from .settings_store import (
    apply_settings_env,
    coerce_settings,
    get_settings_recovery_notice,
    load_settings,
    save_settings,
    stringify_default_settings,
    stringify_settings,
    merge_settings,
    validate_settings,
)
from .tool_catalog import TOOL_REGISTRY, build_help_topics
from .tool_process import resource_path


class WebLauncherAPI:
    def __init__(self):
        self.window = None
        self._window_ready = False
        self._pending_js = []

        self.running = False
        self.active_tool = None

        self.settings = load_settings()
        apply_settings_env(self.settings)
        self.recovery_notice = get_settings_recovery_notice()

        workers_env = os.environ.get("LOTTERY_WORKERS", "").strip()
        try:
            workers = int(workers_env) if workers_env else DEFAULT_WORKERS
        except ValueError:
            workers = DEFAULT_WORKERS
        self.worker_count = max(1, min(10, workers))

        self.status_text = "待機中"
        self.status_state = "idle"
        self.progress_text = "完了件数: 0 / 0"
        self.progress_percent = 0
        self._prepared = None
        self.run_controller = ToolRunController(
            append_log=self.append_log,
            set_status=self.set_status,
            set_progress=self.set_progress,
            set_running=self._controller_set_running,
        )

    def set_window(self, window):
        self.window = window
        try:
            self.window.events.loaded += self._on_loaded
        except Exception:
            pass

    def _on_loaded(self):
        self._window_ready = True
        pending = list(self._pending_js)
        self._pending_js.clear()
        for script in pending:
            self._dispatch_js(script)

    def _dispatch_js(self, script):
        if not self.window or not self._window_ready:
            self._pending_js.append(script)
            return
        try:
            self.window.evaluate_js(script)
        except Exception:
            self._pending_js.append(script)

    def _emit_status(self, text, state):
        self.status_text = text
        self.status_state = state
        payload = {"text": text, "state": state}
        self._dispatch_js(f"window.launcher.setStatus({json.dumps(payload)});")

    def _emit_progress(self, counts_text, percent):
        self.progress_text = counts_text
        self.progress_percent = percent
        payload = {"countsText": counts_text, "percent": percent}
        self._dispatch_js(f"window.launcher.setProgress({json.dumps(payload)});")

    def _emit_running(self):
        payload = {"running": self.running, "activeTool": self.active_tool}
        self._dispatch_js(f"window.launcher.setRunning({json.dumps(payload)});")

    def _controller_set_running(self, running, active_tool):
        self.running = running
        self.active_tool = active_tool
        self._emit_running()

    def append_log(self, text):
        if not text:
            return
        append_log_file(text)
        self._dispatch_js(f"window.launcher.appendLog({json.dumps(text)});")

    def clear_log(self):
        self._dispatch_js("window.launcher.clearLog();")

    def set_status(self, text, state="idle"):
        if state not in ("idle", "running", "success"):
            state = "idle"
        self._emit_status(text, state)

    def set_progress(self, counts_text=None, percent=None):
        if counts_text is None:
            counts_text = self.progress_text
        if percent is None:
            percent = self.progress_percent
        percent = max(0.0, min(100.0, float(percent)))
        self._emit_progress(counts_text, percent)

    def _get_tool_name(self, filename):
        return get_tool_name(filename)

    def _resolve_run_context(self, filename, counts_mode=None):
        return resolve_run_context(
            self.settings,
            filename,
            self.worker_count,
            counts_mode=counts_mode,
            running=self.run_controller.is_running,
        )

    def get_tools(self):
        return [
            {
                "name": tool["name"],
                "filename": tool["filename"],
                "description": tool.get("description", ""),
                "requiresCountsMode": bool(tool.get("requires_counts_mode")),
            }
            for tool in TOOL_REGISTRY
        ]

    def get_initial_state(self):
        return {
            "workers": self.worker_count,
            "running": self.running,
            "statusText": self.status_text,
            "statusState": self.status_state,
            "progressText": self.progress_text,
            "progressPercent": self.progress_percent,
            "activeTool": self.active_tool,
            "needsSetup": not CONFIG_PATH.exists(),
            "recoveryNotice": self.recovery_notice,
        }

    def set_workers(self, value):
        workers, error = parse_worker_count(value)
        if error:
            return {"ok": False, "value": self.worker_count, "message": error}
        self.worker_count = workers
        os.environ["LOTTERY_WORKERS"] = str(self.worker_count)
        return {"ok": True, "value": self.worker_count}

    def prepare_run(self, filename, counts_mode=None):
        name = self._get_tool_name(filename)
        if not name:
            return {"ok": False, "title": "エラー", "message": "ツールが見つかりません。"}
        context = self._resolve_run_context(filename, counts_mode)
        if not context.get("ok"):
            return context
        self._prepared = {
            "filename": filename,
            "counts_mode": counts_mode,
            "context": context,
        }
        summary_lines = build_run_summary(name, self.settings, context)
        return {"ok": True, "summary": summary_lines}

    def run_tool(self, filename, counts_mode=None):
        name = self._get_tool_name(filename)
        if not name:
            return {"ok": False, "title": "エラー", "message": "ツールが見つかりません。"}
        context = None
        if self._prepared:
            if (
                self._prepared.get("filename") == filename
                and self._prepared.get("counts_mode") == counts_mode
            ):
                context = self._prepared.get("context")
        self._prepared = None
        if not context:
            context = self._resolve_run_context(filename, counts_mode)
            if not context.get("ok"):
                return context

        apply_run_context_env(filename, context)

        script_path = resource_path(filename)
        if not script_path.exists():
            return {
                "ok": False,
                "title": "エラー",
                "message": f"ファイルが見つかりません: {script_path}",
            }

        if not self.run_controller.start(name, filename):
            return {"ok": False, "title": "実行中", "message": "既に実行中です。完了までお待ちください。"}
        return {"ok": True}

    def stop_current_run(self):
        if not self.run_controller.is_running:
            return {"ok": False, "message": "実行中ではありません。"}
        return {"ok": self.run_controller.request_stop()}

    def force_stop_current_run(self):
        if not self.run_controller.is_running:
            return {"ok": False, "message": "実行中ではありません。"}
        return {"ok": self.run_controller.request_force_stop()}

    def get_settings(self):
        return stringify_settings(self.settings)

    def get_default_settings(self):
        return stringify_default_settings()

    def save_settings(self, settings):
        new_settings, error = coerce_settings(settings)
        if error:
            return {"ok": False, "message": error}
        try:
            save_settings(new_settings)
        except OSError as exc:
            return {"ok": False, "message": f"設定の保存に失敗しました: {exc}"}
        self.settings = load_settings()
        apply_settings_env(self.settings)
        return {"ok": True}

    def check_settings(self, settings):
        overrides, error = coerce_settings(settings)
        if error:
            return {"ok": False, "report": error}
        ok, report = validate_settings(merge_settings(overrides))
        return {"ok": ok, "report": report}

    def open_file_dialog(self):
        if not self.window or webview is None:
            return ""
        result = self.window.create_file_dialog(
            webview.OPEN_DIALOG,
            allow_multiple=False,
            file_types=("JSON (*.json)", "All files (*.*)"),
        )
        if result:
            return result[0]
        return ""

    def get_help_topics(self):
        return [{"title": title, "body": body} for title, body in build_help_topics()]

    def create_diagnostic_report(self):
        result = create_diagnostic_report(self.settings)
        if not result.get("ok"):
            return {"ok": False, "message": result.get("message", "作成に失敗しました。")}
        return {"ok": True, "path": result.get("path", ""), "dir": result.get("dir", "")}

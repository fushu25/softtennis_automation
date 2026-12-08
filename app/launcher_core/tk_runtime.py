from tkinter import messagebox

from .diagnostics import create_diagnostic_report
from .logging_utils import append_log_file
from .run_context import (
    apply_run_context_env,
    build_run_summary,
    is_counts_tool,
    parse_worker_count,
    resolve_run_context,
)
from .tool_process import resource_path


class TkRuntimeMixin:
    def _controller_set_status(self, text, state):
        self.root.after(0, self.set_status, text, state)

    def _controller_set_progress(self, counts_text, percent):
        self.root.after(0, self.set_progress, counts_text, percent)

    def _controller_set_running(self, running, active_tool):
        self.root.after(0, self._apply_controller_run_state, running, active_tool)

    def _apply_controller_run_state(self, running, active_tool):
        self.running = running
        self.active_tool = active_tool
        self.set_active_tool(active_tool)
        self.set_buttons_enabled(not running)
        if running:
            self.stop_button.config(state="normal")
            self.force_stop_button.config(state="normal")
        else:
            self.stop_button.config(state="disabled")
            self.force_stop_button.config(state="disabled")

    def set_status(self, text, state="idle"):
        self.status.config(text=text)
        if state not in ("idle", "running", "success"):
            state = "idle"
        state_colors = {
            "idle": self.colors["accent"],
            "running": self.colors["accent"],
            "success": self.colors["success"],
        }
        dot_color = state_colors.get(state, self.colors["muted"])
        self.status_dot.config(foreground=dot_color)
        header_text_map = {
            "idle": "待機中",
            "running": "実行中",
            "success": "完了",
        }
        if hasattr(self, "header_status_text"):
            self.header_status_text.config(
                text=header_text_map.get(state, text),
                fg=dot_color,
                bg=self.colors["header_bg"],
            )
        if hasattr(self, "header_status_dot"):
            self.header_status_dot.config(
                fg=dot_color,
                bg=self.colors["header_bg"],
            )
        style_map = {
            "idle": "Progress.Idle.TProgressbar",
            "running": "Progress.Running.TProgressbar",
            "success": "Progress.Done.TProgressbar",
        }
        self.progress_bar.config(style=style_map.get(state, "Progress.Idle.TProgressbar"))

    def set_progress(self, counts_text=None, percent=None):
        if counts_text is not None:
            self.progress_count.config(text=counts_text)
        if percent is not None:
            self.progress_var.set(max(0.0, min(100.0, float(percent))))

    @staticmethod
    def format_bar(percent, width=20):
        filled = int(round((percent / 100.0) * width))
        return "[" + ("#" * filled) + ("-" * (width - filled)) + "]"

    def append_log(self, text):
        if not text:
            return
        append_log_file(text)
        self.root.after(0, self._append_log_ui, text)

    def _append_log_ui(self, text):
        self.log.configure(state="normal")
        start = self.log.index("end-1c")
        self.log.insert("end", text)
        end = self.log.index("end-1c")
        self._apply_log_tags(start, end)
        self.log.see("end")
        self.log.configure(state="disabled")

    def _apply_log_tags(self, start, end):
        segment = self.log.get(start, end)
        if not segment:
            return
        for pattern, tag in self._log_tag_patterns:
            for match in pattern.finditer(segment):
                match_start = f"{start}+{match.start()}c"
                match_end = f"{start}+{match.end()}c"
                self.log.tag_add(tag, match_start, match_end)

    def clear_log(self):
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    def create_diagnostic_report(self):
        result = create_diagnostic_report(self.settings)
        if not result.get("ok"):
            self._show_message(
                "error",
                "診断レポート",
                result.get("message", "作成に失敗しました。"),
                parent=self.root,
            )
            return
        self._show_message(
            "info",
            "診断レポート",
            f"診断レポートを作成しました。\n{result.get('path', '')}",
            parent=self.root,
        )

    def set_buttons_enabled(self, enabled):
        state = "normal" if enabled else "disabled"
        for btn in self.buttons:
            if hasattr(btn, "set_state"):
                btn.set_state(state)
            else:
                btn.config(state=state)

    def set_active_tool(self, name=None):
        self.active_tool = name
        for tool_name, btn in self.tool_buttons.items():
            if tool_name == name:
                btn.set_palette(
                    bg=self.colors["tool_active_bg"],
                    fg=self.colors["tool_active_text"],
                    hover_bg=self.colors["tool_active_hover"],
                    active_bg=self.colors["tool_active_active"],
                    outline=self.colors["tool_active_outline"],
                    hover_outline=self.colors["tool_active_outline"],
                    disabled_bg=self.colors["tool_active_bg"],
                    disabled_fg=self.colors["tool_active_text"],
                )
            else:
                btn.set_palette(
                    bg=self.colors["chip"],
                    fg=self.colors["text"],
                    hover_bg=self.colors["chip_hover"],
                    active_bg=self.colors["chip_active"],
                    outline=self.colors["line"],
                    hover_outline=self.colors["accent"],
                    disabled_bg=self.colors["chip_disabled"],
                    disabled_fg=self.colors["muted"],
                )

    def run_tool(self, name, filename):
        if self.run_controller.is_running:
            messagebox.showinfo("実行中", "既に実行中です。完了までお待ちください。")
            return

        workers, worker_error = parse_worker_count(self.worker_var.get())
        if worker_error:
            messagebox.showerror("エラー", worker_error)
            return

        counts_mode = None
        if is_counts_tool(filename):
            mode = self.ask_counts_mode()
            if not mode:
                return
            counts_mode = mode

        context = resolve_run_context(
            self.settings,
            filename,
            workers,
            counts_mode=counts_mode,
            running=self.run_controller.is_running,
        )
        if not context.get("ok"):
            messagebox.showwarning(context.get("title", "エラー"), context.get("message", ""))
            return
        self.worker_var.set(str(context["workers"]))
        apply_run_context_env(filename, context)

        script_path = resource_path(filename)
        if not script_path.exists():
            messagebox.showerror("エラー", f"ファイルが見つかりません: {script_path}")
            return

        summary_lines = build_run_summary(name, self.settings, context)
        confirm_message = "以下の内容で実行しますか？\n\n" + "\n".join(summary_lines)
        if not messagebox.askyesno("実行確認", confirm_message):
            return

        if not self.run_controller.start(name, filename):
            messagebox.showinfo("実行中", "既に実行中です。完了までお待ちください。")

    def stop_current_run(self):
        if not self.run_controller.is_running:
            return
        if not messagebox.askyesno("停止", "実行を停止しますか？"):
            return
        if self.run_controller.request_stop():
            self.stop_button.config(state="disabled")

    def force_stop_current_run(self):
        if not self.run_controller.is_running:
            return
        if not messagebox.askyesno("強制停止", "実行を強制停止しますか？"):
            return
        if self.run_controller.request_force_stop():
            self.stop_button.config(state="disabled")
            self.force_stop_button.config(state="disabled")

import os
import re

import tkinter as tk
import tkinter.font as tkfont
from tkinter import messagebox, scrolledtext, ttk

from .constants import CONFIG_PATH, DEFAULT_WORKERS
from .run_controller import ToolRunController
from .settings_store import (
    apply_settings_env,
    get_settings_recovery_notice,
    load_settings,
)
from .tk_dialogs import TkDialogMixin
from .tk_runtime import TkRuntimeMixin
from .tool_catalog import TOOLS
from .widgets import RoundedButton, RoundedCard


class LauncherApp(TkRuntimeMixin, TkDialogMixin):
    def __init__(self, root):
        self.root = root
        self.root.title("抽選ツール ランチャー")
        self._style = ttk.Style()
        self.colors = {
            "bg": "#1C1C1E",
            "header_bg": "#1C1C1E",
            "sidebar_bg": "#1C1C1E",
            "card": "#242427",
            "input_bg": "#2A2A2F",
            "text": "#F5F5F7",
            "muted": "#9A9AA0",
            "accent": "#0A84FF",
            "accent_dark": "#0066CC",
            "line": "#2E2E33",
            "danger": "#FF453A",
            "danger_hover": "#E03A32",
            "danger_active": "#C7322B",
            "success": "#32D74B",
            "warning": "#FF9F0A",
            "progress_bg": "#2C2C31",
            "progress_idle": "#3A3A40",
            "progress_run": "#0A84FF",
            "progress_stop": "#FF453A",
            "chip": "#2A2A2F",
            "chip_hover": "#33333A",
            "chip_active": "#3B3B44",
            "chip_disabled": "#252529",
            "chip_run": "#1A2C46",
            "chip_done": "#1F3326",
            "log_bg": "#0F0F12",
            "log_text": "#F5F5F7",
            "log_muted": "#8B8B93",
            "shadow": "#0B0B0D",
            "tool_active_bg": "#1A2C46",
            "tool_active_hover": "#20385A",
            "tool_active_active": "#264167",
            "tool_active_text": "#6CB6FF",
            "tool_active_outline": "#0A84FF",
        }
        self.fonts = self._resolve_fonts()
        self._init_styles()
        self.root.configure(bg=self.colors["bg"])
        self.root.option_add("*TCombobox*Listbox*Background", self.colors["card"])
        self.root.option_add("*TCombobox*Listbox*Foreground", self.colors["text"])
        self.root.option_add("*TCombobox*Listbox*SelectBackground", self.colors["accent"])
        self.root.option_add("*TCombobox*Listbox*SelectForeground", "#FFFFFF")

        self.running = False
        self.settings_window = None
        self.wizard_window = None
        self.settings = load_settings()
        apply_settings_env(self.settings)
        self.recovery_notice = get_settings_recovery_notice()
        if self.recovery_notice:
            self.root.after(
                200,
                lambda: messagebox.showwarning("設定の復旧", self.recovery_notice),
            )

        phi = 1.618
        base = 10
        space = {
            "xs": max(6, int(round(base / phi))),
            "sm": base,
            "md": int(round(base * phi)),
            "lg": int(round(base * phi * phi)),
            "xl": int(round(base * phi * phi * phi)),
        }
        self.spacing = space

        outer = tk.Frame(root, bg=self.colors["bg"])
        outer.pack(fill="both", expand=True)

        tool_font = tkfont.Font(font=self.fonts["body"])
        tool_width = max(tool_font.measure(name) for name, _ in TOOLS) + 36
        action_font = tkfont.Font(font=self.fonts["body_bold"])
        action_width = max(
            action_font.measure(label)
            for label in ("停止", "強制停止", "ログをクリア", "ヘルプ", "診断レポート")
        ) + 36

        header = tk.Frame(
            outer,
            bg=self.colors["header_bg"],
            highlightthickness=0,
        )
        header.pack(fill="x", padx=space["xl"], pady=(space["xl"], space["md"]))
        header_inner = tk.Frame(header, bg=self.colors["header_bg"])
        header_inner.pack(fill="x", padx=space["md"], pady=space["md"])
        header_inner.columnconfigure(0, weight=1)

        title_block = tk.Frame(header_inner, bg=self.colors["header_bg"])
        title_block.grid(row=0, column=0, sticky="w")
        tk.Label(
            title_block,
            text="抽選ツール ランチャー",
            font=self.fonts["title"],
            fg=self.colors["text"],
            bg=self.colors["header_bg"],
        ).pack(anchor="w")
        tk.Label(
            title_block,
            text="実行するツールを選択して、進捗を確認できます。",
            font=self.fonts["subtitle"],
            fg=self.colors["muted"],
            bg=self.colors["header_bg"],
        ).pack(anchor="w", pady=(space["xs"], 0))

        status_header = tk.Frame(header_inner, bg=self.colors["header_bg"])
        status_header.grid(row=0, column=1, sticky="e")
        self.header_status_dot = tk.Label(
            status_header,
            text="●",
            font=(self.fonts["body"][0], 9, "bold"),
            fg=self.colors["accent"],
            bg=self.colors["header_bg"],
        )
        self.header_status_dot.pack(side="left", padx=(0, 6))
        self.header_status_text = tk.Label(
            status_header,
            text="待機中",
            font=self.fonts["body_bold"],
            fg=self.colors["accent"],
            bg=self.colors["header_bg"],
        )
        self.header_status_text.pack(side="left")

        content = tk.Frame(outer, bg=self.colors["bg"])
        content.pack(fill="both", expand=True, padx=space["xl"], pady=(0, space["xl"]))
        content.columnconfigure(0, weight=4)
        content.columnconfigure(1, weight=7)
        content.rowconfigure(0, weight=1)

        left_panel = tk.Frame(
            content,
            bg=self.colors["sidebar_bg"],
            highlightthickness=0,
        )
        left_panel.grid(row=0, column=0, sticky="nsew", padx=(0, space["lg"]))
        left_panel.columnconfigure(0, weight=1)
        left_col = tk.Frame(left_panel, bg=self.colors["sidebar_bg"])
        left_col.pack(fill="both", expand=True, padx=space["md"], pady=space["md"])

        right_col = tk.Frame(content, bg=self.colors["bg"])
        right_col.grid(row=0, column=1, sticky="nsew")

        self.shadow_offset = 2

        control_card = RoundedCard(
            left_col,
            radius=12,
            shadow_offset=self.shadow_offset,
            bg=self.colors["card"],
            shadow=self.colors["shadow"],
            padding=(space["md"], space["sm"]),
            border=self.colors["line"],
        )
        control_card.pack(fill="x", pady=(0, space["md"]))
        ttk.Label(control_card.body, text="実行設定", style="CardTitle.TLabel").pack(anchor="w")

        worker_frame = ttk.Frame(control_card.body, style="CardInner.TFrame")
        worker_frame.pack(fill="x", pady=(space["sm"], 0))
        ttk.Label(worker_frame, text="同時実行数", style="CardText.TLabel").grid(
            row=0,
            column=0,
            sticky="w",
        )
        workers_env = os.environ.get("LOTTERY_WORKERS", "").strip()
        try:
            workers_value = int(workers_env) if workers_env else DEFAULT_WORKERS
        except ValueError:
            workers_value = DEFAULT_WORKERS
        workers_value = max(1, min(10, workers_value))
        self.worker_var = tk.StringVar(value=str(workers_value))
        self.worker_select = ttk.Combobox(
            worker_frame,
            width=4,
            textvariable=self.worker_var,
            state="readonly",
            values=[str(i) for i in range(1, 11)],
        )
        self.worker_select.set(str(workers_value))
        self.worker_select.grid(row=0, column=1, padx=(8, 6), sticky="w")
        ttk.Label(worker_frame, text="(1-10)", style="Subtle.TLabel").grid(
            row=0,
            column=2,
            sticky="w",
        )
        worker_frame.columnconfigure(3, weight=1)
        settings_row = ttk.Frame(control_card.body, style="CardInner.TFrame")
        settings_row.pack(fill="x", pady=(space["sm"], 0))
        settings_row.columnconfigure(0, weight=1)
        self.settings_button = RoundedButton(
            settings_row,
            text="設定",
            command=self.open_settings,
            font=self.fonts["body_bold"],
            bg=self.colors["accent"],
            fg="#FFFFFF",
            hover_bg=self.colors["accent_dark"],
            active_bg=self.colors["accent_dark"],
            disabled_bg=self.colors["chip_disabled"],
            disabled_fg=self.colors["muted"],
            canvas_bg=self.colors["card"],
            height=30,
            radius=10,
            outline=self.colors["accent"],
            hover_outline=self.colors["accent_dark"],
        )
        self.settings_button.pack(side="right")

        btn_card = RoundedCard(
            left_col,
            radius=12,
            shadow_offset=self.shadow_offset,
            bg=self.colors["card"],
            shadow=self.colors["shadow"],
            padding=(space["md"], space["sm"]),
            border=self.colors["line"],
        )
        btn_card.pack(fill="x", pady=(0, space["md"]))
        ttk.Label(btn_card.body, text="ツール", style="CardTitle.TLabel").pack(anchor="w")

        btn_frame = ttk.Frame(btn_card.body, style="CardInner.TFrame")
        btn_frame.pack(fill="x", pady=(space["sm"], 0))

        self.buttons = []
        self.tool_buttons = {}
        self.active_tool = None
        for name, filename in TOOLS:
            row = ttk.Frame(btn_frame, style="CardInner.TFrame")
            row.pack(fill="x", pady=(0, space["xs"]))
            btn = RoundedButton(
                row,
                text=name,
                command=lambda n=name, f=filename: self.run_tool(n, f),
                font=self.fonts["body"],
                bg=self.colors["chip"],
                fg=self.colors["text"],
                hover_bg=self.colors["chip_hover"],
                active_bg=self.colors["chip_active"],
                disabled_bg=self.colors["chip_disabled"],
                disabled_fg=self.colors["muted"],
                canvas_bg=self.colors["card"],
                width=tool_width,
                height=40,
                radius=10,
                outline=self.colors["line"],
                hover_outline=self.colors["accent"],
            )
            btn.pack(side="left")
            help_btn = RoundedButton(
                row,
                text="?",
                command=lambda n=name: self.open_help(n),
                font=(self.fonts["body"][0], 10, "bold"),
                bg=self.colors["card"],
                fg=self.colors["muted"],
                hover_bg=self.colors["chip_hover"],
                active_bg=self.colors["chip_active"],
                disabled_bg=self.colors["chip_disabled"],
                disabled_fg=self.colors["muted"],
                canvas_bg=self.colors["card"],
                width=28,
                height=28,
                radius=14,
                outline=self.colors["line"],
                hover_outline=self.colors["accent"],
            )
            help_btn.pack(side="left", padx=(8, 0))
            self.buttons.append(btn)
            self.tool_buttons[name] = btn

        self.progress_frame = RoundedCard(
            right_col,
            radius=12,
            shadow_offset=self.shadow_offset,
            bg=self.colors["card"],
            shadow=self.colors["shadow"],
            padding=(space["md"], space["sm"]),
            border=self.colors["line"],
        )
        self.progress_frame.pack(fill="x", pady=(0, space["md"]))
        self.status_frame = ttk.Frame(self.progress_frame.body, style="CardInner.TFrame")
        self.status_frame.pack(fill="x", pady=(0, space["xs"]))
        self.status_frame.columnconfigure(0, weight=1)
        status_left = ttk.Frame(self.status_frame, style="CardInner.TFrame")
        status_left.grid(row=0, column=0, sticky="w")
        self.status_dot = ttk.Label(
            status_left,
            text="●",
            style="Dot.TLabel",
            foreground=self.colors["accent"],
        )
        self.status_dot.pack(side="left", padx=(0, 4))
        self.status = ttk.Label(status_left, text="待機中", style="Status.TLabel")
        self.status.pack(side="left")
        self.progress_count = ttk.Label(
            self.status_frame,
            text="完了件数: 0 / 0",
            style="Count.TLabel",
        )
        self.progress_count.grid(row=0, column=1, sticky="e")
        self.progress_var = tk.DoubleVar(value=0.0)
        self._style.configure(
            "Progress.Running.TProgressbar",
            troughcolor=self.colors["progress_bg"],
            background=self.colors["progress_run"],
            thickness=8,
        )
        self._style.configure(
            "Progress.Idle.TProgressbar",
            troughcolor=self.colors["progress_bg"],
            background=self.colors["progress_idle"],
            thickness=8,
        )
        self._style.configure(
            "Progress.Stop.TProgressbar",
            troughcolor=self.colors["progress_bg"],
            background=self.colors["progress_stop"],
            thickness=8,
        )
        self._style.configure(
            "Progress.Done.TProgressbar",
            troughcolor=self.colors["progress_bg"],
            background=self.colors["success"],
            thickness=8,
        )
        self.progress_bar = ttk.Progressbar(
            self.progress_frame.body,
            orient="horizontal",
            mode="determinate",
            variable=self.progress_var,
            maximum=100.0,
            style="Progress.Idle.TProgressbar",
        )
        self.progress_bar.pack(fill="x", pady=(space["sm"], 0))


        log_card = RoundedCard(
            right_col,
            radius=12,
            shadow_offset=self.shadow_offset,
            bg=self.colors["card"],
            shadow=self.colors["shadow"],
            padding=(space["md"], space["sm"]),
            border=self.colors["line"],
            fit_height=False,
        )
        log_card.pack(fill="both", expand=True)
        ttk.Label(log_card.body, text="実行ログ", style="CardTitle.TLabel").pack(anchor="w")
        log_container = RoundedCard(
            log_card.body,
            radius=10,
            shadow_offset=0,
            bg=self.colors["log_bg"],
            shadow=self.colors["shadow"],
            padding=(0, 0),
            border=self.colors["line"],
            fit_height=False,
        )
        log_container.body.configure(style="LogInner.TFrame")
        log_container.pack(fill="both", expand=True, pady=(space["sm"], 0))
        self.log = scrolledtext.ScrolledText(
            log_container.body,
            height=12,
            state="disabled",
            font=self.fonts["mono"],
            background=self.colors["log_bg"],
            foreground=self.colors["log_text"],
            insertbackground=self.colors["log_text"],
            relief="flat",
            borderwidth=0,
            padx=8,
            pady=6,
            spacing1=2,
            spacing3=2,
        )
        self.log.pack(fill="both", expand=True)
        self.log.tag_configure("log_time", foreground=self.colors["log_muted"])
        self.log.tag_configure("log_accent", foreground=self.colors["accent"])
        self.log.tag_configure("log_success", foreground=self.colors["success"])
        self.log.tag_configure("log_error", foreground=self.colors["danger"])
        self.log.tag_configure("log_warn", foreground=self.colors["warning"])
        self._log_tag_patterns = [
            (re.compile(r"\[\d{2}:\d{2}:\d{2}\]"), "log_time"),
            (re.compile(r"\b\d+(?:\.\d+)?ms\b"), "log_accent"),
            (re.compile(r"(完了|成功|終了)"), "log_success"),
            (re.compile(r"(停止|強制停止)"), "log_warn"),
            (re.compile(r"(エラー|ERROR|Error|Exception|Traceback)", re.IGNORECASE), "log_error"),
        ]

        action_frame = RoundedCard(
            left_col,
            radius=12,
            shadow_offset=self.shadow_offset,
            bg=self.colors["card"],
            shadow=self.colors["shadow"],
            padding=(space["md"], space["sm"]),
            border=self.colors["line"],
        )
        action_frame.pack(fill="x")
        ttk.Label(action_frame.body, text="操作", style="CardTitle.TLabel").pack(anchor="w")
        action_buttons = ttk.Frame(action_frame.body, style="CardInner.TFrame")
        action_buttons.pack(fill="x", pady=(space["sm"], 0))
        action_buttons.columnconfigure(0, weight=1)
        action_buttons.columnconfigure(1, weight=1)
        self.stop_button = RoundedButton(
            action_buttons,
            text="停止",
            command=self.stop_current_run,
            font=self.fonts["body_bold"],
            bg=self.colors["danger"],
            fg="#FFFFFF",
            hover_bg=self.colors["danger_hover"],
            active_bg=self.colors["danger_active"],
            disabled_bg=self.colors["chip_disabled"],
            disabled_fg=self.colors["muted"],
            canvas_bg=self.colors["card"],
            width=action_width,
            height=34,
            radius=10,
            outline=self.colors["danger"],
            hover_outline=self.colors["danger_hover"],
        )
        self.stop_button.grid(row=0, column=0, padx=4, pady=4, sticky="ew")
        self.stop_button.config(state="disabled")
        self.force_stop_button = RoundedButton(
            action_buttons,
            text="強制停止",
            command=self.force_stop_current_run,
            font=self.fonts["body_bold"],
            bg=self.colors["danger"],
            fg="#FFFFFF",
            hover_bg=self.colors["danger_hover"],
            active_bg=self.colors["danger_active"],
            disabled_bg=self.colors["chip_disabled"],
            disabled_fg=self.colors["muted"],
            canvas_bg=self.colors["card"],
            width=action_width,
            height=34,
            radius=10,
            outline=self.colors["danger"],
            hover_outline=self.colors["danger_hover"],
        )
        self.force_stop_button.grid(row=0, column=1, padx=4, pady=4, sticky="ew")
        self.force_stop_button.config(state="disabled")
        clear_btn = RoundedButton(
            action_buttons,
            text="ログをクリア",
            command=self.clear_log,
            font=self.fonts["body"],
            bg=self.colors["chip"],
            fg=self.colors["text"],
            hover_bg=self.colors["chip_hover"],
            active_bg=self.colors["chip_active"],
            disabled_bg=self.colors["chip_disabled"],
            disabled_fg=self.colors["muted"],
            canvas_bg=self.colors["card"],
            width=action_width,
            height=34,
            radius=10,
            outline=self.colors["line"],
            hover_outline=self.colors["accent"],
        )
        clear_btn.grid(row=1, column=0, padx=4, pady=4, sticky="ew")
        help_btn = RoundedButton(
            action_buttons,
            text="ヘルプ",
            command=self.open_help,
            font=self.fonts["body"],
            bg=self.colors["chip"],
            fg=self.colors["text"],
            hover_bg=self.colors["chip_hover"],
            active_bg=self.colors["chip_active"],
            disabled_bg=self.colors["chip_disabled"],
            disabled_fg=self.colors["muted"],
            canvas_bg=self.colors["card"],
            width=action_width,
            height=34,
            radius=10,
            outline=self.colors["line"],
            hover_outline=self.colors["accent"],
        )
        help_btn.grid(row=1, column=1, padx=4, pady=4, sticky="ew")
        diag_btn = RoundedButton(
            action_buttons,
            text="診断レポート",
            command=self.create_diagnostic_report,
            font=self.fonts["body"],
            bg=self.colors["chip"],
            fg=self.colors["text"],
            hover_bg=self.colors["chip_hover"],
            active_bg=self.colors["chip_active"],
            disabled_bg=self.colors["chip_disabled"],
            disabled_fg=self.colors["muted"],
            canvas_bg=self.colors["card"],
            width=action_width,
            height=34,
            radius=10,
            outline=self.colors["line"],
            hover_outline=self.colors["accent"],
        )
        diag_btn.grid(row=2, column=0, columnspan=2, padx=4, pady=(4, 0), sticky="ew")

        if not CONFIG_PATH.exists():
            self.root.after(200, self.offer_setup_wizard)
        self.run_controller = ToolRunController(
            append_log=self.append_log,
            set_status=self._controller_set_status,
            set_progress=self._controller_set_progress,
            set_running=self._controller_set_running,
        )
        self.root.after(0, self._apply_initial_geometry)

    def _validate_workers(self, value):
        if value == "":
            return True
        if not value.isdigit():
            return False
        if len(value) > 2:
            return False
        num = int(value)
        return 1 <= num <= 10

    def _resolve_fonts(self):
        families = set(tkfont.families())

        def pick(candidates, fallback):
            for name in candidates:
                if name in families:
                    return name
            return fallback

        body = pick(
            [
                "Hiragino Sans",
                "Hiragino Kaku Gothic ProN",
                "Noto Sans JP",
                "SF Pro Text",
                "Helvetica Neue",
                "Avenir Next",
            ],
            "TkDefaultFont",
        )
        display = pick(
            [
                "Hiragino Sans",
                "Hiragino Kaku Gothic ProN",
                "Noto Sans JP",
                "SF Pro Display",
                "SF Pro Text",
                "Helvetica Neue",
                "Avenir Next",
            ],
            body,
        )
        mono = pick(["JetBrains Mono", "SF Mono", "Menlo", "Monaco", "Courier New"], "TkFixedFont")
        return {
            "title": (display, 20, "bold"),
            "subtitle": (body, 11),
            "card_title": (display, 11, "bold"),
            "body": (body, 12),
            "body_bold": (body, 12, "bold"),
            "small": (body, 10),
            "mono": (mono, 11),
        }

    def _init_styles(self):
        try:
            self._style.theme_use("clam")
        except Exception:
            pass
        try:
            base_progress = self._style.layout("Horizontal.TProgressbar")
        except Exception:
            base_progress = None
        self._style.configure("TFrame", background=self.colors["bg"])
        self._style.configure(
            "TLabel",
            background=self.colors["bg"],
            foreground=self.colors["text"],
            font=self.fonts["body"],
        )
        self._style.configure(
            "TButton",
            font=self.fonts["body"],
            foreground=self.colors["text"],
            background=self.colors["chip"],
            padding=(12, 6),
            borderwidth=0,
            relief="flat",
        )
        self._style.map(
            "TButton",
            background=[("active", self.colors["chip_hover"]), ("disabled", self.colors["chip_disabled"])],
            foreground=[("disabled", self.colors["muted"])],
        )
        self._style.configure(
            "TRadiobutton",
            background=self.colors["card"],
            foreground=self.colors["text"],
            font=self.fonts["body"],
        )
        self._style.map(
            "TRadiobutton",
            background=[("active", self.colors["card"])],
            foreground=[("disabled", self.colors["muted"])],
        )
        self._style.configure("App.TFrame", background=self.colors["bg"])
        self._style.configure(
            "Card.TFrame",
            background=self.colors["card"],
            borderwidth=0,
            relief="flat",
        )
        self._style.configure("CardInner.TFrame", background=self.colors["card"])
        self._style.configure("LogInner.TFrame", background=self.colors["log_bg"])
        self._style.configure(
            "Title.TLabel",
            background=self.colors["header_bg"],
            foreground=self.colors["text"],
            font=self.fonts["title"],
        )
        self._style.configure(
            "Subtitle.TLabel",
            background=self.colors["header_bg"],
            foreground=self.colors["muted"],
            font=self.fonts["subtitle"],
        )
        self._style.configure(
            "CardTitle.TLabel",
            background=self.colors["card"],
            foreground=self.colors["muted"],
            font=self.fonts["card_title"],
        )
        self._style.configure(
            "CardText.TLabel",
            background=self.colors["card"],
            foreground=self.colors["text"],
            font=self.fonts["body"],
        )
        self._style.configure(
            "Subtle.TLabel",
            background=self.colors["card"],
            foreground=self.colors["muted"],
            font=self.fonts["small"],
        )
        self._style.configure(
            "Count.TLabel",
            background=self.colors["card"],
            foreground=self.colors["muted"],
            font=self.fonts["mono"],
        )
        self._style.configure(
            "Status.TLabel",
            background=self.colors["card"],
            foreground=self.colors["text"],
            font=self.fonts["body_bold"],
        )
        self._style.configure(
            "Dot.TLabel",
            background=self.colors["card"],
            foreground=self.colors["muted"],
            font=(self.fonts["body"][0], 8, "bold"),
        )
        self._style.configure(
            "TEntry",
            fieldbackground=self.colors["input_bg"],
            foreground=self.colors["text"],
            padding=4,
        )
        self._style.configure(
            "TSpinbox",
            fieldbackground=self.colors["input_bg"],
            foreground=self.colors["text"],
            padding=4,
        )
        self._style.configure(
            "TCombobox",
            fieldbackground=self.colors["input_bg"],
            background=self.colors["input_bg"],
            foreground=self.colors["text"],
            padding=4,
        )
        self._style.map(
            "TCombobox",
            fieldbackground=[("readonly", self.colors["input_bg"])],
            foreground=[("readonly", self.colors["text"])],
        )
        if base_progress:
            for name in (
                "Progress.Idle.TProgressbar",
                "Progress.Running.TProgressbar",
                "Progress.Stop.TProgressbar",
                "Progress.Done.TProgressbar",
            ):
                try:
                    self._style.layout(name, base_progress)
                except Exception:
                    pass
                try:
                    self._style.layout(f"Horizontal.{name}", base_progress)
                except Exception:
                    pass
        self._style.configure(
            "Primary.TButton",
            font=self.fonts["body_bold"],
            foreground="#FFFFFF",
            background=self.colors["accent"],
            padding=(16, 8),
            borderwidth=0,
            relief="flat",
        )
        self._style.map(
            "Primary.TButton",
            background=[("active", self.colors["accent_dark"])],
        )
        self._style.configure(
            "Tool.TButton",
            font=self.fonts["body"],
            foreground=self.colors["text"],
            background=self.colors["chip"],
            padding=(16, 8),
            borderwidth=0,
            relief="flat",
        )
        self._style.map(
            "Tool.TButton",
            background=[("active", self.colors["chip_hover"])],
        )
        self._style.configure(
            "Help.TButton",
            font=(self.fonts["body"][0], 10, "bold"),
            foreground=self.colors["accent"],
            background=self.colors["chip"],
            padding=(8, 4),
            borderwidth=0,
            relief="flat",
        )
        self._style.map(
            "Help.TButton",
            background=[("active", self.colors["chip_hover"])],
        )
        self._style.configure(
            "Danger.TButton",
            font=self.fonts["body_bold"],
            foreground="#FFFFFF",
            background=self.colors["danger"],
            padding=(16, 8),
            borderwidth=0,
            relief="flat",
        )
        self._style.map(
            "Danger.TButton",
            background=[("active", self.colors["danger_active"])],
        )

    def _apply_initial_geometry(self):
        self.root.update_idletasks()
        req_w = self.root.winfo_reqwidth()
        req_h = self.root.winfo_reqheight()
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        margin = 80
        base_w = 900
        base_h = 900
        target_w = min(max(req_w, base_w), max(640, screen_w - margin))
        target_h = min(max(req_h, base_h), max(680, screen_h - margin))
        self.root.geometry(f"{target_w}x{target_h}")
        min_w = min(base_w, max(640, screen_w - margin))
        min_h = min(base_h, max(680, screen_h - margin))
        self.root.minsize(min_w, min_h)

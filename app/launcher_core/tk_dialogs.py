import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk

from .constants import SETTINGS_DEFAULTS
from .settings_store import (
    apply_settings_env,
    coerce_settings,
    load_settings,
    save_settings,
    merge_settings,
    validate_settings,
)
from .tool_catalog import build_help_topics


class TkDialogMixin:

    def ask_counts_mode(self):
        win = tk.Toplevel(self.root)
        win.title("申し込み数取得の更新範囲")
        win.geometry("360x220")
        win.resizable(False, False)
        win.transient(self.root)
        win.grab_set()
        win.configure(bg=self.colors["bg"])

        space = self.spacing
        wrapper = ttk.Frame(win, style="App.TFrame", padding=(space["md"], space["sm"]))
        wrapper.pack(fill="both", expand=True)
        card = ttk.Frame(wrapper, style="Card.TFrame", padding=(space["md"], space["sm"]))
        card.pack(fill="both", expand=True)

        var = tk.StringVar(value="both")
        ttk.Label(card, text="更新する範囲を選択してください", style="CardTitle.TLabel").pack(
            anchor="w", pady=(0, space["sm"])
        )
        ttk.Radiobutton(card, text="夕方分のみ", value="evening", variable=var).pack(
            anchor="w"
        )
        ttk.Radiobutton(card, text="夜の最終調整のみ", value="night", variable=var).pack(
            anchor="w", pady=(space["xs"], 0)
        )
        ttk.Radiobutton(card, text="両方", value="both", variable=var).pack(
            anchor="w", pady=(space["xs"], space["sm"])
        )

        result = {"value": None}

        btn_frame = ttk.Frame(card, style="CardInner.TFrame")
        btn_frame.pack(anchor="e")
        ttk.Button(
            btn_frame,
            text="OK",
            command=lambda: self._close_counts_mode(win, result, var),
            style="Primary.TButton",
        ).pack(side="left", padx=6)
        ttk.Button(
            btn_frame,
            text="キャンセル",
            command=lambda: self._close_counts_mode(win, result, None),
            style="Tool.TButton",
        ).pack(side="left", padx=6)

        win.wait_window()
        return result["value"]

    def _close_counts_mode(self, win, result, var):
        result["value"] = var.get() if var else None
        win.destroy()


    def open_settings(self):
        if self.settings_window and self.settings_window.winfo_exists():
            self.settings_window.lift()
            return
        win = tk.Toplevel(self.root)
        win.title("抽選申し込み 設定")
        win.geometry("640x420")
        win.minsize(560, 360)
        win.transient(self.root)
        win.configure(bg=self.colors["bg"])
        self.settings_window = win
        win.lift()
        win.focus_force()

        frame = ttk.Frame(win, style="App.TFrame", padding=12)
        frame.pack(fill="both", expand=True)

        ttk.Label(
            frame,
            text="抽選申し込みの設定（空欄はデフォルト値を使用）",
            font=self.fonts["body_bold"],
        ).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))

        fields = [
            ("パスワード", "password", None),
            ("最大再試行回数", "max_retries_per_user", None),
            ("サービスアカウントJSON", "sheets_credentials", "file"),
            ("入力シートID", "sheets_input_id", None),
            ("入力範囲", "sheets_input_range", None),
            ("出力シートID", "sheets_output_id", None),
            ("出力範囲", "sheets_output_range", None),
            ("進捗シート名", "progress_sheet_title", None),
        ]

        self.setting_vars = {}
        for row_idx, (label, key, kind) in enumerate(fields, start=1):
            ttk.Label(frame, text=label).grid(row=row_idx, column=0, sticky="w", pady=4)
            var = tk.StringVar(value=str(self.settings.get(key, "")))
            entry = ttk.Entry(frame, textvariable=var, width=48)
            entry.grid(row=row_idx, column=1, sticky="we", pady=4)
            self.setting_vars[key] = var
            if kind == "file":
                ttk.Button(
                    frame,
                    text="選択",
                    command=lambda v=var: self.select_file(v),
                ).grid(row=row_idx, column=2, padx=(6, 0), pady=4)

        frame.columnconfigure(1, weight=1)

        btn_row = ttk.Frame(frame, style="App.TFrame")
        btn_row.grid(row=len(fields) + 1, column=0, columnspan=3, pady=12, sticky="e")
        ttk.Button(btn_row, text="初期値に戻す", command=self.reset_settings).pack(side="left", padx=6)
        ttk.Button(btn_row, text="設定チェック", command=self.check_settings).pack(side="left", padx=6)
        ttk.Button(btn_row, text="初回セットアップ", command=self.open_setup_wizard).pack(
            side="left", padx=6
        )
        ttk.Button(btn_row, text="保存", command=self.save_settings).pack(side="left", padx=6)
        ttk.Button(btn_row, text="閉じる", command=win.destroy).pack(side="left", padx=6)

    def select_file(self, var):
        path = filedialog.askopenfilename(
            title="サービスアカウントJSONを選択",
            filetypes=[("JSON", "*.json"), ("All Files", "*.*")],
        )
        if path:
            var.set(path)

    def open_help(self, topic_title=None):
        win = tk.Toplevel(self.root)
        win.title("ヘルプ")
        win.geometry("880x620")
        win.minsize(800, 560)
        win.transient(self.root)
        win.configure(bg=self.colors["bg"])

        container = ttk.Frame(win, style="App.TFrame", padding=10)
        container.pack(fill="both", expand=True)

        left = ttk.Frame(container, style="Card.TFrame", padding=8)
        left.pack(side="left", fill="y")
        right = ttk.Frame(container, style="Card.TFrame", padding=8)
        right.pack(side="left", fill="both", expand=True, padx=(10, 0))

        ttk.Label(left, text="項目", font=self.fonts["body_bold"], style="CardText.TLabel").pack(
            anchor="w"
        )
        listbox = tk.Listbox(
            left,
            height=12,
            exportselection=False,
            background=self.colors["card"],
            foreground=self.colors["text"],
            selectbackground=self.colors["accent"],
            selectforeground="#FFFFFF",
            highlightbackground=self.colors["line"],
            highlightthickness=1,
            relief="flat",
        )
        listbox.pack(fill="y", expand=False, pady=(4, 0))

        text = scrolledtext.ScrolledText(
            right,
            state="normal",
            font=self.fonts["mono"],
            background=self.colors["log_bg"],
            foreground=self.colors["log_text"],
            insertbackground=self.colors["log_text"],
            highlightbackground=self.colors["line"],
            highlightthickness=1,
            relief="flat",
            padx=8,
            pady=6,
            spacing1=2,
            spacing3=2,
        )
        text.pack(fill="both", expand=True)

        topics = build_help_topics()

        for title, _ in topics:
            listbox.insert("end", title)

        def show_topic(index):
            _, body = topics[index]
            text.configure(state="normal")
            text.delete("1.0", "end")
            text.insert("end", body)
            text.configure(state="disabled")
            text.see("1.0")

        def on_select(_):
            sel = listbox.curselection()
            if not sel:
                return
            show_topic(sel[0])

        listbox.bind("<<ListboxSelect>>", on_select)
        default_index = 0
        if topic_title:
            for idx, (title, _) in enumerate(topics):
                if title == topic_title:
                    default_index = idx
                    break

        listbox.select_set(default_index)
        show_topic(default_index)

        ttk.Button(win, text="閉じる", command=win.destroy).pack(pady=(6, 12))

    def reset_settings(self):
        for key, value in SETTINGS_DEFAULTS.items():
            self.setting_vars[key].set(str(value))

    def save_settings(self):
        parent = self.settings_window if self.settings_window and self.settings_window.winfo_exists() else None
        new_settings = self.collect_settings_from_vars(self.setting_vars, parent=parent)
        if new_settings is None:
            return
        try:
            save_settings(new_settings)
        except OSError as exc:
            self._show_message("error", "エラー", f"設定の保存に失敗しました: {exc}", parent=parent)
            return
        self.settings = load_settings()
        apply_settings_env(self.settings)
        self._show_message("info", "保存完了", "設定を保存しました。", parent=parent)

    def collect_settings_from_vars(self, vars_dict, parent=None):
        raw_settings = {key: var.get() for key, var in vars_dict.items()}
        new_settings, error = coerce_settings(raw_settings)
        if error:
            self._show_message("error", "エラー", error, parent=parent)
            return None
        return new_settings

    def check_settings(self):
        if not hasattr(self, "setting_vars"):
            messagebox.showerror("エラー", "設定画面が開いていません。")
            return
        parent = self.settings_window if self.settings_window and self.settings_window.winfo_exists() else None
        overrides = self.collect_settings_from_vars(self.setting_vars, parent=parent)
        if overrides is None:
            return
        ok, report = validate_settings(merge_settings(overrides))
        if ok:
            self._show_message(
                "info",
                "設定チェック",
                "✅ 設定は問題ありません。\n\n" + report,
                parent=parent,
            )
        else:
            self._show_message(
                "warning",
                "設定チェック",
                "⚠ 設定に問題があります。\n\n" + report,
                parent=parent,
            )

    def offer_setup_wizard(self):
        if messagebox.askyesno("初回セットアップ", "初回セットアップを開きますか？"):
            self.open_setup_wizard()

    def open_setup_wizard(self):
        win = tk.Toplevel(self.root)
        win.title("初回セットアップ")
        win.geometry("700x520")
        win.minsize(620, 460)
        win.transient(self.root)
        win.grab_set()
        win.configure(bg=self.colors["bg"])
        self.wizard_window = win
        win.protocol("WM_DELETE_WINDOW", lambda: self._close_wizard(win))

        frame = ttk.Frame(win, style="App.TFrame", padding=12)
        frame.pack(fill="both", expand=True)

        ttk.Label(
            frame,
            text="初回セットアップ（URLを貼り付けるだけでOK）",
            font=self.fonts["body_bold"],
        ).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))

        fields = [
            ("パスワード", "password", None),
            ("最大再試行回数", "max_retries_per_user", None),
            ("サービスアカウントJSON", "sheets_credentials", "file"),
            ("入力シートURL/ID", "sheets_input_id", None),
            ("入力範囲", "sheets_input_range", None),
            ("出力シートURL/ID", "sheets_output_id", None),
            ("出力範囲", "sheets_output_range", None),
            ("進捗シート名", "progress_sheet_title", None),
        ]

        self.wizard_vars = {}
        for row_idx, (label, key, kind) in enumerate(fields, start=1):
            ttk.Label(frame, text=label).grid(row=row_idx, column=0, sticky="w", pady=4)
            var = tk.StringVar(value=str(self.settings.get(key, "")))
            entry = ttk.Entry(frame, textvariable=var, width=48)
            entry.grid(row=row_idx, column=1, sticky="we", pady=4)
            self.wizard_vars[key] = var
            if kind == "file":
                ttk.Button(
                    frame,
                    text="選択",
                    command=lambda v=var: self.select_file(v),
                ).grid(row=row_idx, column=2, padx=(6, 0), pady=4)

        frame.columnconfigure(1, weight=1)

        btn_row = ttk.Frame(frame, style="App.TFrame")
        btn_row.grid(row=len(fields) + 1, column=0, columnspan=3, pady=12, sticky="e")
        ttk.Button(btn_row, text="設定チェック", command=self.check_wizard_settings).pack(
            side="left", padx=6
        )
        ttk.Button(btn_row, text="保存", command=lambda: self.save_wizard_settings(win)).pack(
            side="left", padx=6
        )
        ttk.Button(btn_row, text="閉じる", command=lambda: self._close_wizard(win)).pack(
            side="left", padx=6
        )

    def check_wizard_settings(self):
        parent = self.wizard_window if self.wizard_window and self.wizard_window.winfo_exists() else None
        overrides = self.collect_settings_from_vars(self.wizard_vars, parent=parent)
        if overrides is None:
            return
        ok, report = validate_settings(merge_settings(overrides))
        if ok:
            self._show_message(
                "info",
                "設定チェック",
                "✅ 設定は問題ありません。\n\n" + report,
                parent=parent,
            )
        else:
            self._show_message(
                "warning",
                "設定チェック",
                "⚠ 設定に問題があります。\n\n" + report,
                parent=parent,
            )

    def save_wizard_settings(self, win):
        new_settings = self.collect_settings_from_vars(self.wizard_vars, parent=win)
        if new_settings is None:
            return
        try:
            save_settings(new_settings)
        except OSError as exc:
            self._show_message("error", "エラー", f"設定の保存に失敗しました: {exc}", parent=win)
            return
        self.settings = load_settings()
        apply_settings_env(self.settings)
        self._show_message("info", "保存完了", "設定を保存しました。", parent=win)
        self._close_wizard(win)

    def _show_message(self, kind, title, message, parent=None):
        if parent is None or not parent.winfo_exists():
            parent = self.root
        win = tk.Toplevel(parent)
        win.title(title)
        win.transient(parent)
        win.configure(bg=self.colors["bg"])
        win.resizable(False, False)
        try:
            win.attributes("-topmost", True)
        except tk.TclError:
            pass
        win.grab_set()

        frame = ttk.Frame(win, style="App.TFrame", padding=12)
        frame.pack(fill="both", expand=True)
        card = ttk.Frame(frame, style="Card.TFrame", padding=(16, 12))
        card.pack(fill="both", expand=True)

        ttk.Label(
            card,
            text=title,
            font=self.fonts["body_bold"],
            style="CardText.TLabel",
        ).pack(anchor="w")
        ttk.Label(
            card,
            text=message,
            style="CardText.TLabel",
            wraplength=420,
            justify="left",
        ).pack(anchor="w", pady=(8, 12))

        btn_row = ttk.Frame(card, style="CardInner.TFrame")
        btn_row.pack(fill="x")
        ok_btn = ttk.Button(btn_row, text="OK", command=win.destroy, style="Primary.TButton")
        ok_btn.pack(side="right")

        win.update_idletasks()
        px = parent.winfo_rootx()
        py = parent.winfo_rooty()
        pw = parent.winfo_width()
        ph = parent.winfo_height()
        ww = win.winfo_width()
        wh = win.winfo_height()
        x = px + max(0, (pw - ww) // 2)
        y = py + max(0, (ph - wh) // 2)
        win.geometry(f"+{x}+{y}")
        ok_btn.focus_set()
        win.wait_window()

    def _close_wizard(self, win):
        if win and win.winfo_exists():
            win.destroy()
        self.wizard_window = None

"""1アカウントのログイン・処理・再試行・ブラウザ復旧を担当する。"""

import time

from core.errors import (
    LoginSkipError,
    NetworkUnavailableError,
    StopRequestedError,
    is_network_error,
    is_transient_site_error,
    is_transient_site_error_text,
)


def should_stop_for_network_error(browser=None, exc=None):
    if isinstance(exc, NetworkUnavailableError) or is_network_error(exc):
        return True
    checker = getattr(browser, "is_network_error_page", None)
    if callable(checker):
        try:
            return bool(checker())
        except Exception as page_exc:
            return is_network_error(page_exc)
    return False


def stop_if_network_error(user_id, exc, request_stop_func, browser=None, context=""):
    if not should_stop_for_network_error(browser, exc):
        return False
    detail = str(exc).strip().splitlines()[0] if exc else ""
    if len(detail) > 180:
        detail = detail[:177] + "..."
    label = f"（{context}）" if context else ""
    suffix = f": {detail}" if detail else ""
    print(
        f"🚫 {user_id}: ネットワーク接続断を検出{label}{suffix} "
        "→ 全ワーカーを停止します。接続復旧後に再実行してください。"
    )
    request_stop_func()
    return True


class BrowserWorkerBase:
    def __init__(self, config, progress, browser_factory, should_stop_func, request_stop_func):
        self.config = config
        self.progress = progress
        self.browser_factory = browser_factory
        self.should_stop_func = should_stop_func
        self.request_stop_func = request_stop_func
        self.browser = None
        self._create_browser()

    def _create_browser(self):
        if self.should_stop_func():
            raise StopRequestedError("停止要求のためブラウザを起動しません")
        browser = self.browser_factory(self.config)
        if self.should_stop_func():
            browser.close()
            raise StopRequestedError("ブラウザ起動中に停止要求を受信しました")
        self.browser = browser

    def close(self):
        browser, self.browser = self.browser, None
        if browser:
            browser.close()

    def restart_browser(self):
        if self.should_stop_func():
            return
        try:
            self.close()
        except Exception:
            pass
        self._create_browser()

    def recover_browser_to_top(self, user_id):
        if self.should_stop_func():
            return
        try:
            self.browser.consume_alert_text()
        except Exception:
            pass
        try:
            self.browser.safe_get(self.config.url_top)
        except Exception as reset_error:
            if self.should_stop_func():
                return
            if self.stop_for_network_error(user_id, reset_error, "ブラウザ復旧"):
                return
            print(f"⚠ {user_id}: ブラウザ復旧失敗 → {reset_error} / ブラウザ再起動")
            self.restart_browser()
            if self.should_stop_func():
                return
            try:
                self.browser.safe_get(self.config.url_top)
            except Exception as second_error:
                if self.stop_for_network_error(user_id, second_error, "ブラウザ再起動後"):
                    return
                print(f"⚠ {user_id}: 再起動後の初期画面復旧にも失敗 → {second_error}")

    def stop_for_network_error(self, user_id, exc, context=""):
        return stop_if_network_error(
            user_id,
            exc,
            self.request_stop_func,
            self.browser,
            context,
        )


class SimpleAccountWorker(BrowserWorkerBase):
    def __init__(
        self,
        config,
        progress,
        browser_factory,
        process_account_func,
        should_stop_func,
        request_stop_func,
        *,
        output_width,
        start_action_label="の処理を開始",
        error_action_label="エラー発生",
        login_success_label="",
    ):
        super().__init__(config, progress, browser_factory, should_stop_func, request_stop_func)
        self.process_account_func = process_account_func
        self.output_width = output_width
        self.start_action_label = start_action_label
        self.error_action_label = error_action_label
        self.login_success_label = login_success_label

    @staticmethod
    def _user_id_from_row(row):
        if not row:
            return ""
        return str(row[0]).strip()

    def _login_skip_note(self, exc):
        if exc.kind == "login" and exc.reason:
            return exc.reason
        return "一時停止期間中"

    def _login_skip_row(self, user_id, note):
        row = [user_id, note]
        while len(row) < self.output_width:
            row.append("")
        return row

    def _print_login_success(self, user_id):
        if self.login_success_label:
            print(self.login_success_label.format(user_id=user_id))

    def handle_unexpected_error(self, row_index, row, exc):
        user_id = self._user_id_from_row(row)
        if not user_id:
            return
        if self.stop_for_network_error(user_id, exc, "ワーカー例外"):
            return
        if is_transient_site_error(exc):
            print(f"⚠ {user_id}: サイト一時エラーのため未実行扱いにします: {exc}")
            self.recover_browser_to_top(user_id)
            return
        self.progress.report_failure(user_id, "ERROR")
        self.recover_browser_to_top(user_id)

    def process_row(self, row_index, row):
        if self.should_stop_func():
            return
        user_id = self._user_id_from_row(row)
        if not user_id:
            return

        if self.progress.is_done(user_id):
            print(f"⏭ {user_id}: スキップ（既に完了）")
            return

        retries = 0
        while not self.should_stop_func() and retries < self.config.max_retries_per_user:
            try:
                print(
                    f"▶ {user_id} {self.start_action_label}"
                    f"（試行 {retries + 1}/{self.config.max_retries_per_user}）"
                )
                try:
                    self.browser.login(user_id)
                except LoginSkipError as exc:
                    note = self._login_skip_note(exc)
                    self.progress.append_progress(row_index, self._login_skip_row(user_id, note))
                    print(f"⏭ {user_id}: ログイン不可 ({note})")
                    self.recover_browser_to_top(user_id)
                    return

                self._print_login_success(user_id)
                row_data = self.process_account_func(self.browser, user_id)
                self.progress.append_progress(row_index, row_data)
                self.browser.logout()
                self.recover_browser_to_top(user_id)
                return

            except Exception as exc:
                retries += 1
                if self.should_stop_func():
                    return
                if self.stop_for_network_error(user_id, exc, "処理中"):
                    return
                alert_text = self.browser.consume_alert_text()
                transient_site_error = is_transient_site_error(exc) or is_transient_site_error_text(alert_text)
                if transient_site_error:
                    detail = alert_text or str(exc)
                    print(f"⚠ {user_id}: サイト一時エラー → 再試行（{detail}）")
                    self.recover_browser_to_top(user_id)
                    if self.should_stop_func():
                        return
                    if retries >= self.config.max_retries_per_user:
                        print(f"⏸ {user_id}: サイト一時エラーが続いたため未実行扱いにします")
                        return
                    time.sleep(1)
                    continue
                alert_source = f"{alert_text} {exc}"
                if self.config.bot_alert_text in alert_source:
                    if self.should_stop_func():
                        return
                    print(f"⚠ {user_id}: bot検知アラート検出 → ブラウザ再起動")
                    self.restart_browser()
                    if self.should_stop_func():
                        return
                    time.sleep(self.config.bot_alert_cooldown_sec)
                print(f"⚠ {user_id}: {self.error_action_label} → {exc}（再試行）")
                self.recover_browser_to_top(user_id)
                if self.should_stop_func():
                    return
                time.sleep(1)
                if retries >= self.config.max_retries_per_user:
                    print(f"❌ {user_id}: 最大再試行回数に達しました")
                    self.progress.report_failure(user_id)
                    break

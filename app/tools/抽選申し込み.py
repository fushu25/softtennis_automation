import calendar
import datetime
import sys
import re
import time
from pathlib import Path

from selenium.common.exceptions import (
    StaleElementReferenceException,
    UnexpectedAlertPresentException,
)
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core.browser import BaseBrowser
from core.errors import (
    LoginSkipError,
    StopRequestedError,
    SubmissionOutcomeUnknownError,
    is_transient_site_error,
    is_transient_site_error_text,
)
from core.lottery_progress import ProgressReporter, LotteryProgressTracker as ProgressTracker
from core.lottery_sheets import SheetsClient as _DefaultSheetsClient
from core.storage import create_storage_client, get_storage_mode
from core.tool_config import resolve_password_for_user
from core.account_worker import BrowserWorkerBase

SheetsClient = _DefaultSheetsClient
from core.tool_runtime import build_row_index_by_user, load_input_rows
from core.stop_control import create_stop_api
from core.worker_pool import run_workers
from tools.lottery_apply_support import (
    InputParser,
    Locators,
    LogFormatter,
    OUTPUT_HEADER,
    load_config,
)

STOP, request_stop, should_stop, register_driver_process, request_force_stop = create_stop_api()

# === Browser ===
class LotteryBrowser(BaseBrowser):
    PLACE_CODE_MAP = {
        "1301190": "光",
        "1301040": "猿江",
        "1301140": "舎人",
        "1301010": "芝",
    }
    TIME_SLOT_MAP = {
        1: "09:00-11:00",
        2: "11:00-13:00",
        3: "13:00-15:00",
        4: "15:00-17:00",
        5: "17:00-19:00",
        6: "19:00-21:00",
    }

    def __init__(self, config):
        super().__init__(config, stop_controller=STOP, disable_images=False)

    def select_by_id(self, select_id, select_value, wait_option=False):
        value_str = str(select_value)
        if wait_option:
            def _select_when_ready(driver):
                try:
                    # 画面更新中は同じIDのselectが差し替わることがあるため、
                    # 候補の検出と選択を同じポーリング内で行う。
                    elements = driver.find_elements(
                        By.CSS_SELECTOR,
                        f"select#{select_id}",
                    )
                    if not elements:
                        elements = [driver.find_element(By.ID, select_id)]

                    for element in elements:
                        if not element.is_displayed() or not element.is_enabled():
                            continue
                        select = Select(element)
                        has_value = any(
                            option.get_attribute("value") == value_str
                            for option in select.options
                        )
                        if not has_value:
                            continue

                        select.select_by_value(value_str)
                        selected = select.first_selected_option
                        return (
                            str(selected.get_attribute("value") or "")
                            == value_str
                        )
                    return False
                except Exception:
                    return False

            self.wait.until(
                _select_when_ready,
                f"{select_id} の候補 {value_str} を選択できませんでした",
            )
            return
        Select(self.wait.until(EC.element_to_be_clickable((By.ID, select_id)))).select_by_value(value_str)

    def safe_js(self, script, sleep=1):
        super().safe_js(script, sleep=sleep)

    def safe_wait_invisible(self, id_name):
        self.wait.until(EC.invisibility_of_element_located((By.ID, id_name)))

    def pause_between_apply_steps(self):
        """申込み処理の順番を変えず、サイト側の反映時間だけ確保する。"""
        self.check_stopped()
        wait_sec = getattr(self.config, "apply_step_wait_sec", 1)
        try:
            wait_sec = max(int(wait_sec), 0)
        except (TypeError, ValueError):
            wait_sec = 1
        if wait_sec:
            time.sleep(wait_sec)
        self.check_stopped()

    def get_usedate_html(self):
        return self.driver.find_element(By.ID, Locators.USEDATE_TABLE).get_attribute("innerHTML")

    def get_usedate_key(self):
        try:
            return str(
                self.driver.execute_script(
                    "return (document.querySelector('input[name=topUseDay]')"
                    " || document.querySelector('input[name=selectUseYMD]'))?.value || '';"
                )
            )
        except Exception:
            return ""

    def wait_usedate_table_changed(self, prev_html, prev_key=""):
        # 週移動後にカレンダー表のDOMが更新されるまで待つ
        end_time = time.time() + self.config.usedate_change_timeout_sec
        while time.time() < end_time:
            try:
                current_key = self.get_usedate_key()
                current = self.get_usedate_html()
                if prev_key and current_key and current_key != prev_key:
                    return current
                if current and current != prev_html:
                    return current
            except Exception:
                pass
            time.sleep(0.2)
        raise TimeoutError("usedate-table did not change")

    def is_application_complete(self):
        """カレンダーへの復帰ではなく、実際に表示された受付完了文言を確認する。"""
        articles = self.driver.find_elements(By.CSS_SELECTOR, Locators.COMPLETION_ARTICLE)
        for article in articles:
            try:
                if article.is_displayed():
                    text = re.sub(r"\s+", "", article.text)
                    if "抽選の申込みが完了しました。" in text:
                        return True
            except StaleElementReferenceException:
                # ページが切り替わっている間は次の確認で読み直す。
                continue
        return False

    def wait_for_application_complete(self):
        """従来の申込み・確認アラート操作を続け、完了ページで止まる。"""
        end_time = time.monotonic() + self.config.recaptcha_wait_sec
        while time.monotonic() < end_time:
            self.check_stopped()
            if self.is_application_complete():
                return
            try:
                self.driver.find_element(By.ID, Locators.BTN_GO).send_keys(Keys.ENTER)
                time.sleep(1)
                self.consume_alert_text()
            except Exception:
                pass
            self.pause_between_apply_steps()
            if self.is_application_complete():
                return
            self.pause_between_apply_steps()
            time.sleep(self.config.recaptcha_poll_sec)
        raise TimeoutError("申込み完了ページの『抽選の申込みが完了しました。』を確認できませんでした")

    def is_lottery_page_ready(self):
        return self.any_displayed(self.driver.find_elements(By.ID, Locators.BNAME))

    def continue_application(self):
        """前の希望のDONEを記録した後、次の希望用にカレンダーへ戻る。"""
        self.safe_js("doAction(document.form1, gWOpeTransLotInstSrchVacantAction)")
        self.wait.until(
            lambda driver: self.is_lottery_page_ready(),
            "次の申込み用のカレンダーを表示できませんでした",
        )
        self.pause_between_apply_steps()

    # =========================
    # 機能関数群
    # =========================
    def login(self, member_id):
        self.login_common(
            member_id,
            resolve_password_for_user(self.config, member_id),
            url_top=self.config.url_top,
            login_button_id=Locators.BTN_LOGIN,
            user_id_id=Locators.USER_ID,
            password_id=Locators.PASSWORD,
            submit=lambda: self.safe_js(
                "submitLogin(document.form1,gRsvWUserAttestationLoginAction, event)",
                sleep=1,
            ),
            nav_home_id=Locators.NAV_HOME,
            sys_error_id=Locators.SYS_ERROR,
            logout_icon_css=Locators.LOGOUT_ICON,
        )

    def logout(self):
        self.safe_click(By.ID, Locators.USER_MENU)
        self.safe_js("doAction(document.form1, gRsvWTransUserAttestationEndAction)")
        self.consume_alert_text()

    def go_lottery_page(self):
        self.safe_js("doAction(document.form1, gLotWOpeLotSearchAction)")
        self.wait.until(EC.presence_of_element_located((By.ID, Locators.LOTTERY_INFO_LIST)))
        self.safe_js("doLotEntry(130)")
        self.wait.until(EC.element_to_be_clickable((By.ID, Locators.BNAME)))

    @staticmethod
    def build_cell_xpath(row_index, col_index):
        return (
            "/html/body/div[2]/div/form/main/div/article/div[4]/div[1]/table/"
            f"tbody/tr[{row_index}]/td[{col_index}]"
        )

    @staticmethod
    def next_month_year_month():
        today = datetime.date.today()
        if today.month == 12:
            return today.year + 1, 1
        return today.year, today.month + 1

    @staticmethod
    def expected_day_from_grid_position(week_offset, col_index, month_days):
        # 最終週は「月末日が一番右」に寄るため、29日以降は通常の 7*week+col では逆算できない。
        simple_day = week_offset * 7 + col_index
        if simple_day < 29:
            return simple_day
        return month_days - 7 + col_index

    def build_expected_from_csv(self, spec):
        place_text = self.PLACE_CODE_MAP.get(str(spec.bname), str(spec.bname))
        year, month = self.next_month_year_month()
        month_days = calendar.monthrange(year, month)[1]
        day = self.expected_day_from_grid_position(
            spec.week_offset,
            spec.col_index,
            month_days,
        )
        date_text = f"{month}/{day}"
        time_text = self.TIME_SLOT_MAP.get(spec.row_index, "")
        return LogFormatter.make_entry(place_text, date_text, time_text)

    def wait_usedate_table_ready(self):
        self.wait.until(EC.element_to_be_clickable((By.ID, Locators.USEDATE_TABLE)))

    def advance_one_week(self, prev_html, prev_key):
        self.safe_wait_invisible(Locators.USEDATE_LOADING)
        self.safe_js("doNextWeek(document.form1, gLotWTransLotInstSrchVacantAjaxAction)")
        self.safe_wait_invisible(Locators.USEDATE_LOADING)
        return self.wait_usedate_table_changed(prev_html, prev_key)

    def advance_weeks(self, week_offset):
        prev_html = self.get_usedate_html()
        prev_key = self.get_usedate_key()
        for _ in range(week_offset):
            prev_html = self.advance_one_week(prev_html, prev_key)
            prev_key = self.get_usedate_key()

    def prepare_lottery(self, spec):
        self.select_by_id(Locators.BNAME, spec.bname)
        self.select_by_id(Locators.INAME, spec.iname, wait_option=True)
        self.pause_between_apply_steps()
        self.wait_usedate_table_ready()
        self.advance_weeks(spec.week_offset)

    def wait_for_confirm_page(self):
        self.wait.until(lambda d: self.find_confirm_tds() is not None)
        self.pause_between_apply_steps()

    def open_confirm_entry(self, spec):
        cell_xpath = self.build_cell_xpath(spec.row_index, spec.col_index)
        self.safe_click(By.XPATH, cell_xpath)
        self.safe_js("doApplay(document.form1, gLotWInstTempLotApplyAction);")
        self.wait_for_confirm_page()
        return self.extract_confirm_entry()

    def submit_application(self, pref_index, before_submit=None):
        # 確認ページの申込み候補が遅れて表示される環境では、候補が揃うまで待つ。
        self.select_by_id(Locators.APPLY, f"{pref_index}-1", wait_option=True)
        self.pause_between_apply_steps()
        cb = before_submit or getattr(self, "_before_submit_hook", None)
        if callable(cb):
            cb(pref_index)
        try:
            self.safe_js("sendLotApply(document.form1, gLotWInstLotApplyAction);")
            self.pause_between_apply_steps()
            try:
                # 以前の「続けて申込み」による遷移を、完了表示の読み取りに置き換える。
                # ここで初回の確認アラートに遭遇する場合の挙動は従来どおりとし、
                # 続くボタン操作と確認アラートの許可は待機ループで行う。
                if self.is_application_complete():
                    return
            except UnexpectedAlertPresentException:
                pass
            self.pause_between_apply_steps()
            self.wait_for_application_complete()
        except SubmissionOutcomeUnknownError:
            raise
        except Exception as exc:
            raise SubmissionOutcomeUnknownError(
                f"送信実行後の完了確認に失敗しました: {type(exc).__name__}: {exc}"
            ) from exc

    def find_confirm_tds(self):
        tables = self.driver.find_elements(By.CSS_SELECTOR, Locators.CONFIRM_TABLE)
        for table in tables:
            try:
                tbody = table.find_elements(By.TAG_NAME, "tbody")
                if not tbody:
                    continue
                rows = tbody[0].find_elements(By.TAG_NAME, "tr")
                if not rows:
                    continue
                tds = rows[0].find_elements(By.TAG_NAME, "td")
                if len(tds) >= 5:
                    return tds
            except Exception:
                continue
        return None

    def extract_confirm_entry(self):
        tds = self.find_confirm_tds()
        if not tds:
            return None
        place_text = tds[1].text.strip()
        date_text = tds[3].text.strip()
        time_text = tds[4].text.strip()
        return LogFormatter.make_entry(place_text, date_text, time_text)

    @staticmethod
    def extract_month_day(date_text):
        if not date_text:
            return None
        m = re.search(r"(\d{1,2})\s*/\s*(\d{1,2})", date_text)
        if not m:
            return None
        return int(m.group(1)), int(m.group(2))

    def confirm_entries_match(self, expected, actual):
        if not expected or not actual:
            return False
        expected_md = self.extract_month_day(expected["date"])
        actual_md = self.extract_month_day(actual["date"])
        if not expected_md or not actual_md:
            return False
        date_ok = expected_md == actual_md
        return expected["place"] == actual["place"] and date_ok and expected["time"] == actual["time"]

    def apply_lottery(self, user_id, spec):
        pref_index = spec.pref_index
        expected = self.build_expected_from_csv(spec)
        expected_label = LogFormatter.format_entry(expected)
        last_actual = ""

        for attempt in range(1, self.config.confirm_max_attempts + 1):
            self.prepare_lottery(spec)
            actual_confirm = self.open_confirm_entry(spec)

            if self.confirm_entries_match(expected, actual_confirm):
                self.submit_application(pref_index)
                print(f"{user_id}：第{pref_index}希望完了")
                return expected

            last_actual = LogFormatter.format_entry(actual_confirm) if actual_confirm else "取得失敗"
            print(
                f"⚠ {user_id}: 確認不一致（第{pref_index}希望/試行 {attempt}） "
                f"期待={expected_label} / 実際={last_actual} / 再試行"
            )
            self.go_lottery_page()

        raise RuntimeError(
            f"confirm mismatch: user={user_id}, pref={pref_index}, "
            f"expected={expected_label}, actual={last_actual}"
        )


# === Worker ===
class AccountWorker(BrowserWorkerBase):
    def __init__(self, config, progress, parser):
        super().__init__(config, progress, LotteryBrowser, should_stop, request_stop)
        self.parser = parser

    def handle_unexpected_error(self, row_index, row, exc):
        if not row or not row[0].strip():
            return
        user_id = row[0].strip()
        if self.stop_for_network_error(user_id, exc, "ワーカー例外"):
            return
        if is_transient_site_error(exc):
            print(f"⚠ {user_id}: サイト一時エラーのため未実行扱いにします: {exc}")
            self.recover_browser_to_top(user_id)
            return
        entries, _ = self.parser.collect_entries(row)
        pending_entries = [
            spec
            for spec in entries
            if not self.progress.is_done(user_id, spec.pref_index)
        ]
        if not pending_entries:
            return
        note = f"ワーカークラッシュ: {type(exc).__name__}: {exc}"
        for spec in pending_entries:
            self.progress.append_progress(
                user_id,
                spec.pref_index,
                "ERROR",
                None,
                note,
                row_index,
            )
        self.recover_browser_to_top(user_id)

    def process_row(self, row_index, row):
        if should_stop():
            return
        if not row or not row[0].strip():
            return
        user_id = row[0].strip()

        entries, skips = self.parser.collect_entries(row)
        self.record_skips(user_id, skips, row_index)

        pending_entries = [
            spec
            for spec in entries
            if not self.progress.is_done(user_id, spec.pref_index)
        ]
        if not pending_entries:
            return

        self.apply_with_retries(user_id, pending_entries, row_index)

    def record_skips(self, user_id, skips, row_index):
        for pref_index, note in skips:
            if self.progress.is_done(user_id, pref_index):
                continue
            status = "SKIP"
            memo = note
            if "データ不足" in note:
                status = "ERROR"
                memo = "申し込み内容一部欠け"
            self.progress.append_progress(user_id, pref_index, status, None, memo, row_index)
            icon = "⏭" if status == "SKIP" else "⚠"
            print(f"{icon} {user_id}: 第{pref_index}希望 {memo}")

    def apply_with_retries(self, user_id, pending_entries, row_index):
        retries = 0
        while pending_entries and not should_stop() and retries < self.config.max_retries_per_user:
            remaining_entries = pending_entries
            try:
                pref_list = ",".join(str(spec.pref_index) for spec in pending_entries)
                print(
                    f"▶ {user_id} ログイン開始（希望: {pref_list} / 試行 {retries + 1}/{self.config.max_retries_per_user}）"
                )
                try:
                    self.browser.login(user_id)
                except LoginSkipError as e:
                    note = e.reason if e.kind == "login" else "一時停止期間中"
                    for spec in pending_entries:
                        if self.progress.is_done(user_id, spec.pref_index):
                            continue
                        self.progress.append_progress(
                            user_id,
                            spec.pref_index,
                            "SKIP",
                            None,
                            note,
                            row_index,
                        )
                    print(f"⏭ {user_id}: ログイン不可 ({note})")
                    self.recover_browser_to_top(user_id)
                    return
                self.browser.go_lottery_page()
                remaining_entries = []
                # 途中失敗したら、その時点以降の希望を次の再試行へ回す
                for idx, spec in enumerate(pending_entries):
                    try:
                        if idx > 0:
                            # 前の希望は既にDONE。復帰に失敗しても再試行は今回の希望から。
                            self.browser.continue_application()
                        if hasattr(self.progress, "mark_submitting"):
                            self.browser._before_submit_hook = (
                                lambda p_idx, sp=spec: self.progress.mark_submitting(user_id, p_idx, sp)
                            )
                        try:
                            expected = self.browser.apply_lottery(user_id, spec)
                        finally:
                            self.browser._before_submit_hook = None
                        self.progress.append_progress(
                            user_id,
                            spec.pref_index,
                            "DONE",
                            expected,
                            "",
                            row_index,
                        )
                    except SubmissionOutcomeUnknownError as e:
                        self.progress.append_progress(
                            user_id,
                            spec.pref_index,
                            "UNKNOWN",
                            None,
                            f"結果不明: {e}",
                            row_index,
                        )
                        print(f"❓ {user_id}: 第{spec.pref_index}希望は送信後の結果不明のため再試行しません ({e})")
                        for rem in pending_entries[idx + 1:]:
                            if hasattr(self.progress, "mark_stopped_before_submit"):
                                self.progress.mark_stopped_before_submit(
                                    user_id,
                                    rem.pref_index,
                                    "前希望の送信結果が不明のため送信を停止しました",
                                )
                        self.recover_browser_to_top(user_id)
                        return
                    except Exception as e:
                        remaining_entries = pending_entries[idx:]
                        raise e

                pending_entries = remaining_entries
                self.browser.logout()
                self.recover_browser_to_top(user_id)

            except Exception as e:
                pending_entries = remaining_entries
                if isinstance(e, StopRequestedError) or should_stop():
                    for spec in pending_entries:
                        if hasattr(self.progress, "mark_stopped_before_submit"):
                            self.progress.mark_stopped_before_submit(user_id, spec.pref_index)
                    return
                retries += 1
                if self.stop_for_network_error(user_id, e, "処理中"):
                    for spec in pending_entries:
                        if hasattr(self.progress, "mark_stopped_before_submit"):
                            self.progress.mark_stopped_before_submit(user_id, spec.pref_index, "ネットワークエラーにより停止")
                    return
                alert_text = self.browser.consume_alert_text()
                transient_site_error = is_transient_site_error(e) or is_transient_site_error_text(alert_text)
                if transient_site_error:
                    detail = alert_text or str(e)
                    print(f"⚠ {user_id}: サイト一時エラー → 再試行（{detail}）")
                    self.recover_browser_to_top(user_id)
                    if should_stop():
                        for spec in pending_entries:
                            if hasattr(self.progress, "mark_stopped_before_submit"):
                                self.progress.mark_stopped_before_submit(user_id, spec.pref_index)
                        return
                    if retries >= self.config.max_retries_per_user:
                        print(f"⏸ {user_id}: サイト一時エラーが続いたため未実行扱いにします")
                        for spec in pending_entries:
                            if hasattr(self.progress, "mark_stopped_before_submit"):
                                self.progress.mark_stopped_before_submit(user_id, spec.pref_index, f"サイト一時エラー: {detail}")
                        return
                    time.sleep(1)
                    continue
                alert_source = f"{alert_text} {e}"
                if self.config.bot_alert_text in alert_source:
                    if should_stop():
                        return
                    print(f"⚠ {user_id}: bot検知アラート検出 → ブラウザ再起動")
                    self.restart_browser()
                    if should_stop():
                        return
                    time.sleep(self.config.bot_alert_cooldown_sec)
                print(f"⚠ {user_id}: エラー → {e}（再試行）")
                self.recover_browser_to_top(user_id)
                if should_stop():
                    return
                time.sleep(1)
                if retries >= self.config.max_retries_per_user:
                    for spec in pending_entries:
                        self.progress.append_progress(
                            user_id,
                            spec.pref_index,
                            "ERROR",
                            None,
                            f"例外: {e}",
                            row_index,
                        )
                    print(f"❌ {user_id}: 最大再試行回数に達しました")
                    break


# === Runner ===
class LotteryRunner:
    def __init__(self, config):
        self.config = config
        if SheetsClient is not _DefaultSheetsClient or get_storage_mode(config) == "sheets":
            self.sheets = SheetsClient(config, OUTPUT_HEADER)
        else:
            self.sheets = create_storage_client(config, OUTPUT_HEADER, tool_key="apply")
        self.progress = ProgressTracker(self.sheets, OUTPUT_HEADER, LogFormatter.format_entry)
        self.parser = InputParser()

    def close(self):
        pass

    def run(self):
        storage_mode = getattr(self.config, "storage_mode", "sheets")
        if storage_mode == "sqlite":
            print(
                "🔧 設定: "
                f"storage=sqlite db={self.config.db_path} "
                f"target_ym={self.config.target_ym} phase={self.config.alloc_phase}"
            )
        else:
            print(
                "🔧 設定: "
                f"input={self.config.sheets_input_id}:{self.config.sheets_input_range} "
                f"output={self.config.sheets_output_id or self.config.sheets_input_id}:{self.config.sheets_output_range} "
                f"progress={self.config.progress_sheet_title} "
                f"delete_progress_sheet={self.config.delete_progress_sheet}"
            )
        self.sheets.ensure_progress_header(["行番号"] + OUTPUT_HEADER)
        rows = load_input_rows(self.sheets)
        row_index_by_user = build_row_index_by_user(rows)
        restored = self.progress.flush_progress_to_output(
            row_index_by_user,
            # 転記成功後だけ旧進捗を削除。処理済み判定は結果シートから復元する。
            delete_progress=True,
            quiet=True,
        )
        if restored:
            print(f"♻ 進捗シートから記録シートへ復元: {restored}行")

        self.progress.load_done_entries()
        stats = self.progress.last_load_stats
        print(
            f"✅ 既に完了済み: {len(self.progress.done_entries)}件（希望単位 / "
            f"記録={stats['output_done']} 進捗={stats['progress_done']}）"
        )

        total_units = self.count_pending_units(rows)
        reporter = ProgressReporter(total_units)
        self.progress.set_reporter(reporter)
        reporter.start()

        run_workers(
            rows,
            self.config.workers,
            worker_factory=lambda: AccountWorker(self.config, self.progress, self.parser),
            should_stop_func=should_stop,
        )

        if should_stop():
            if hasattr(self.sheets, "mark_apply_stopped_before_submit"):
                self.sheets.mark_apply_stopped_before_submit(note="ユーザー操作により停止")
            print("⏸ 停止しました。保存済み進捗を保持しています。")
            return
        self.progress.flush_progress_to_output(row_index_by_user)
        print("✅ すべてのアカウント処理が完了しました。")

    def count_pending_units(self, rows):
        total = 0
        for _, row in rows:
            if not row or not str(row[0]).strip():
                continue
            user_id = str(row[0]).strip()
            entries, skips = self.parser.collect_entries(row)
            for spec in entries:
                if not self.progress.is_done(user_id, spec.pref_index):
                    total += 1
            for pref_index, _ in skips:
                if not self.progress.is_done(user_id, pref_index):
                    total += 1
        return total

def main():
    STOP.reset()
    config = load_config()
    runner = LotteryRunner(config)
    try:
        runner.run()
    finally:
        runner.close()


if __name__ == "__main__":
    main()

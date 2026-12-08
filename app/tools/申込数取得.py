import sys
import time
from pathlib import Path

from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core.browser import BaseBrowser
from core.errors import (
    LoginSkipError,
    TransientSiteError,
    is_network_error,
)
from core.lottery_sheets import SimpleSheetsClient as SheetsClient
from core.storage import LocalCountsStorageClient, get_storage_mode
from core.stop_control import create_stop_api
from tools.counts_support import (
    AppConfig,
    Locators,
    TARGETS,
    TARGET_STIMES,
    build_rows,
    collect_counts,
    count_missing,
    find_layout,
    load_config,
    load_counts_mode,
    md_key,
    parse_md,
    parse_usedate_counts,
    read_dates,
    read_login_info,
)

STOP, request_stop, should_stop, register_driver_process, request_force_stop = create_stop_api()


class LotteryBrowser(BaseBrowser):
    def __init__(self, config: AppConfig):
        super().__init__(config, stop_controller=STOP, disable_images=True)

    def safe_js(self, script, sleep=0.3):
        super().safe_js(script, sleep=sleep)

    def safe_wait_invisible(self, id_name):
        try:
            self.wait.until(EC.invisibility_of_element_located((By.ID, id_name)))
        except Exception:
            pass

    def get_select_value(self, select_id):
        try:
            select = Select(self.driver.find_element(By.ID, select_id))
            return str(select.first_selected_option.get_attribute("value") or "")
        except Exception:
            return ""

    def get_select_options(self, select_id):
        try:
            select = Select(self.driver.find_element(By.ID, select_id))
            return [
                (
                    str(option.get_attribute("value") or ""),
                    option.text.strip(),
                    option.is_enabled(),
                )
                for option in select.options
            ]
        except Exception:
            return []

    def dispatch_select_change(self, select_id):
        self.driver.execute_script(
            """
            const el = document.getElementById(arguments[0]);
            if (!el) return false;
            el.dispatchEvent(new Event('input', { bubbles: true }));
            el.dispatchEvent(new Event('change', { bubbles: true }));
            return true;
            """,
            select_id,
        )

    def set_select_value_by_js(self, select_id, select_value):
        return self.driver.execute_script(
            """
            const el = document.getElementById(arguments[0]);
            const value = String(arguments[1]);
            if (!el) return 'missing-select';
            const option = Array.from(el.options).find(o => o.value === value);
            if (!option) return 'missing-option';
            el.value = value;
            el.dispatchEvent(new Event('input', { bubbles: true }));
            el.dispatchEvent(new Event('change', { bubbles: true }));
            return el.value;
            """,
            select_id,
            str(select_value),
        )

    def wait_select_value(self, select_id, select_value):
        value_str = str(select_value)

        def _selected(driver):
            try:
                select = Select(driver.find_element(By.ID, select_id))
                return str(select.first_selected_option.get_attribute("value") or "") == value_str
            except Exception:
                return False

        self.wait.until(_selected)

    def select_by_id(self, select_id, select_value, wait_option=False, dispatch_change=False):
        value_str = str(select_value)
        if wait_option:
            def _has_value(driver):
                try:
                    select = Select(driver.find_element(By.ID, select_id))
                    return any(option.get_attribute("value") == value_str for option in select.options)
                except Exception:
                    return False

            self.wait.until(_has_value)
        element = self.wait.until(EC.element_to_be_clickable((By.ID, select_id)))
        Select(element).select_by_value(value_str)
        self.wait_select_value(select_id, value_str)
        if dispatch_change:
            self.dispatch_select_change(select_id)

    def is_loading_visible(self):
        return self.any_displayed(self.driver.find_elements(By.ID, Locators.USEDATE_LOADING))

    def wait_loading_idle(self, max_sec=None, appear_grace_sec=1.0):
        start_time = time.time()
        end_time = time.time() + (max_sec or self.config.usedate_change_timeout_sec)
        saw_loading = False
        while time.time() < end_time:
            try:
                self.raise_if_network_error_page()
                visible = self.is_loading_visible()
                if visible:
                    saw_loading = True
                elif saw_loading:
                    return
                elif time.time() - start_time >= appear_grace_sec:
                    return
            except Exception as e:
                if is_network_error(e):
                    raise
                pass
            time.sleep(0.2)
        self.safe_wait_invisible(Locators.USEDATE_LOADING)

    def wait_iname_option(self, bname, iname, attempt_label):
        bname = str(bname)
        iname = str(iname)
        end_time = time.time() + self.config.usedate_change_timeout_sec
        last_options = []
        last_bname = ""
        last_disabled = ""
        while time.time() < end_time:
            self.raise_if_network_error_page()
            last_bname = self.get_select_value(Locators.BNAME)
            options = self.get_select_options(Locators.INAME)
            last_options = [value for value, _, _ in options if value]
            try:
                iname_el = self.driver.find_element(By.ID, Locators.INAME)
                last_disabled = iname_el.get_attribute("disabled") or ""
            except Exception:
                last_disabled = "missing"
            if last_bname == bname and not last_disabled and iname in last_options:
                return
            time.sleep(0.2)
        raise TimeoutError(
            f"iname候補が更新されません ({attempt_label}): "
            f"bname={bname} current_bname={last_bname or '-'} "
            f"iname={iname} options={last_options[:8]} disabled={last_disabled or '-'}"
        )

    def select_bname_and_wait_iname(self, bname, iname):
        bname = str(bname)
        iname = str(iname)
        self.select_by_id(Locators.BNAME, bname, dispatch_change=True)
        self.wait_loading_idle(max_sec=3)
        try:
            self.wait_iname_option(bname, iname, "after-bname-change")
            return
        except TimeoutError as first_error:
            print(f"⚠ iname候補待ちがタイムアウト → bname変更を再送します: {first_error}")
        result = self.set_select_value_by_js(Locators.BNAME, bname)
        if result != bname:
            raise TimeoutError(f"bname再選択に失敗しました: bname={bname} result={result}")
        self.wait_loading_idle()
        self.wait_iname_option(bname, iname, "after-bname-change-retry")

    def get_usedate_html(self):
        return self.driver.find_element(By.ID, Locators.USEDATE_TABLE).get_attribute("innerHTML")

    def get_usedate_html_or_empty(self):
        try:
            return self.get_usedate_html()
        except Exception:
            return ""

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

    def wait_usedate_table_ready(self):
        self.wait.until(EC.presence_of_element_located((By.ID, Locators.USEDATE_TABLE)))

    def wait_usedate_counts_ready(self, required_dates=None):
        required_dates = set(required_dates or [])
        end_time = time.time() + self.config.usedate_change_timeout_sec
        last_summary = "no table"
        while time.time() < end_time:
            try:
                html = self.get_usedate_html()
                week_counts, week_dates = parse_usedate_counts(html)
                visible_required = required_dates & week_dates
                if week_dates and not visible_required:
                    return html
                if visible_required:
                    missing = [
                        f"{md}_{stime}"
                        for md in visible_required
                        for stime in TARGET_STIMES
                        if f"{md}_{stime}" not in week_counts
                    ]
                    if not missing:
                        return html
                    last_summary = f"dates={sorted(week_dates)} missing={missing[:4]}"
                elif week_dates:
                    last_summary = f"dates={sorted(week_dates)} counts={len(week_counts)}"
            except Exception as e:
                last_summary = str(e)
            time.sleep(0.2)
        raise TimeoutError(f"申込数テーブルの読み込みが完了しませんでした ({last_summary})")

    def login(self, user_id, password):
        self.login_common(
            user_id,
            password,
            url_top=self.config.url_top,
            login_button_id=Locators.BTN_LOGIN,
            user_id_id=Locators.USER_ID,
            password_id=Locators.PASSWORD,
            submit=lambda: self.safe_js(
                "submitLogin(document.form1,gRsvWUserAttestationLoginAction, event)",
                sleep=0.5,
            ),
            nav_home_id=Locators.NAV_HOME,
        )

    def go_lottery_page(self):
        self.safe_js("doAction(document.form1, gLotWOpeLotSearchAction)")
        self.wait.until(EC.presence_of_element_located((By.ID, Locators.LOTTERY_INFO_LIST)))
        self.safe_js("doLotEntry(130)")
        self.wait.until(EC.element_to_be_clickable((By.ID, Locators.BNAME)))

    def select_facility(self, bname, iname):
        prev_html = self.get_usedate_html_or_empty()
        prev_key = self.get_usedate_key()
        print(f"▶ 施設選択: bname={bname} iname={iname}")
        self.select_bname_and_wait_iname(bname, iname)
        self.select_by_id(Locators.INAME, iname, wait_option=True, dispatch_change=True)
        self.wait_loading_idle()
        self.wait_usedate_table_ready()
        if prev_html:
            try:
                self.wait_usedate_table_changed(prev_html, prev_key)
            except TimeoutError:
                pass
        self.wait_usedate_counts_ready()
        self.reset_to_first_week()

    def next_week(self, prev_html, prev_key, required_dates=None):
        try:
            next_btn = self.driver.find_element(By.ID, Locators.NEXT_WEEK)
            if not next_btn.is_enabled():
                return None
        except Exception:
            pass
        self.safe_wait_invisible(Locators.USEDATE_LOADING)
        self.safe_js("doNextWeek(document.form1, gLotWTransLotInstSrchVacantAjaxAction)")
        self.safe_wait_invisible(Locators.USEDATE_LOADING)
        self.wait_usedate_table_changed(prev_html, prev_key)
        return self.wait_usedate_counts_ready(required_dates)

    def reset_to_first_week(self):
        try:
            first_btn = self.driver.find_element(By.ID, Locators.FIRST_WEEK)
            if not first_btn.is_enabled():
                return
        except Exception:
            return
        prev_html = self.get_usedate_html()
        prev_key = self.get_usedate_key()
        self.safe_wait_invisible(Locators.USEDATE_LOADING)
        self.safe_js("doFirstWeek(document.form1, gLotWTransLotInstSrchVacantAjaxAction)")
        self.safe_wait_invisible(Locators.USEDATE_LOADING)
        try:
            self.wait_usedate_table_changed(prev_html, prev_key)
        except TimeoutError:
            pass
        self.wait_usedate_counts_ready()


def main():
    STOP.reset()
    config = load_config()
    storage_mode = get_storage_mode(config)
    mode = load_counts_mode()

    if storage_mode == "sqlite":
        local_client = LocalCountsStorageClient(config)
        user_id, password = local_client.get_login_info()
        if not user_id or not password:
            raise RuntimeError("ログイン情報が未設定です（月次計画の申込数取得用アカウント、またはアカウント台帳を設定してください）。")
        evening_dates, night_dates = local_client.get_target_dates(mode)
        sheets = None
        layout = None
    else:
        sheets = SheetsClient(config)
        layout = find_layout(sheets, config.sheet_name)
        user_id, password = read_login_info(sheets, config.sheet_name)
        if not user_id or not password:
            raise RuntimeError("ログイン情報が未入力です（J3/J4）。")
        evening_dates, night_dates, _ = read_dates(sheets, config.sheet_name, layout)
        local_client = None

    if mode == "evening":
        target_date_values = evening_dates
    elif mode == "night":
        target_date_values = night_dates
    else:
        target_date_values = evening_dates + night_dates

    target_dates = []
    for d in target_date_values:
        md = parse_md(d)
        if md:
            target_dates.append(md_key(*md))
    target_dates = list(dict.fromkeys(target_dates))

    if not target_dates:
        raise RuntimeError("対象日付が見つかりません。")

    sarue_counts = {}
    hikari_counts = {}
    missing_label = ""
    last_error = ""
    transient_site_error = False

    for attempt in range(1, config.max_retries + 1):
        if should_stop():
            print("⚠ 停止しました。")
            return
        browser = LotteryBrowser(config)
        try:
            print(f"▶ 申込数取得 試行 {attempt}/{config.max_retries}")
            browser.login(user_id, password)
            browser.go_lottery_page()

            browser.select_facility(**TARGETS["sarue"])
            sarue_counts = collect_counts(browser, target_dates, "猿江")
            print("PROGRESS 1/2 猿江")

            browser.select_facility(**TARGETS["hikari"])
            hikari_counts = collect_counts(browser, target_dates, "光")
            print("PROGRESS 2/2 光")

            missing = count_missing(target_date_values, sarue_counts) + count_missing(
                target_date_values, hikari_counts
            )
            if missing == 0:
                last_error = ""
                transient_site_error = False
                break
            last_error = f"取得不可 {missing}件"
            transient_site_error = False
        except LoginSkipError as e:
            last_error = f"ログイン不可: {e.reason}"
            sarue_counts = {}
            hikari_counts = {}
            break
        except TransientSiteError as e:
            last_error = f"サイト一時エラー: {e}"
            transient_site_error = True
            sarue_counts = {}
            hikari_counts = {}
        except Exception as e:
            last_error = str(e)
            transient_site_error = False
            sarue_counts = {}
            hikari_counts = {}
        finally:
            browser.close()

        if should_stop():
            print("⏸ 停止しました。申込数シートには書き込みません。")
            return
        if attempt < config.max_retries:
            time.sleep(config.retry_wait_sec)

    if should_stop():
        print("⏸ 停止しました。申込数シートには書き込みません。")
        return
    if last_error:
        if transient_site_error:
            print(f"⏸ {last_error} / 未実行扱いのため申込数シートには書き込みません。")
            return
        missing_label = "取得不可"
        print(f"⚠ {last_error}")

    if storage_mode == "sqlite":
        if last_error and not sarue_counts and not hikari_counts:
            print("⚠ 申込数を取得できなかったため、ローカルDBへの反映をスキップしました。")
            return
        local_client.save_counts(
            mode,
            evening_dates,
            night_dates,
            sarue_counts,
            hikari_counts,
            missing_label,
        )
        print("✅ 申込数の書き込みが完了しました（ローカルDB）。")
        return

    if mode in {"evening", "both"}:
        evening_rows = build_rows(evening_dates, sarue_counts, hikari_counts, missing_label)
    else:
        evening_rows = None
    if mode in {"night", "both"}:
        night_rows = build_rows(night_dates, sarue_counts, hikari_counts, missing_label)
    else:
        night_rows = None

    if evening_rows is not None:
        sheets.update_values(
            f"{config.sheet_name}!D{layout.evening_start}:G{layout.evening_end}",
            evening_rows,
        )
    if night_rows is not None:
        sheets.update_values(
            f"{config.sheet_name}!D{layout.night_start}:G{layout.night_end}",
            night_rows,
        )
    print("✅ 申込数の書き込みが完了しました。")


if __name__ == "__main__":
    main()

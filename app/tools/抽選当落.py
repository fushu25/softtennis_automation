import sys
from pathlib import Path

from bs4 import BeautifulSoup
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core.browser import BaseBrowser
from core.text_normalizer import TextNormalizer
from core.tool_config import load_account_tool_config, resolve_password_for_user
from core.account_worker import SimpleAccountWorker
from core.stop_control import create_stop_api
from core.tool_runtime import run_simple_account_tool
from tool_registry import get_output_header

STOP, request_stop, should_stop, register_driver_process, request_force_stop = create_stop_api()

TOOL_FILE = "tools/抽選当落.py"
OUTPUT_HEADER = get_output_header(TOOL_FILE)

def normalize_row_data(row_data):
    return TextNormalizer.normalize_row_triplets(row_data)


# === Locators ===
class Locators:
    USER_ID = "userId"
    PASSWORD = "password"
    BTN_LOGIN = "btn-login"
    BTN_GO = "btn-go"
    NAV_HOME = "nav-home"
    SYS_ERROR = "sys-error"
    LOGOUT_ICON = "span.fj-icon.fj-icon-logout.fj-icon-20"
    LOTTERY_PAGE_READY = "plwfa2000"


# === Browser ===
class LotteryResultBrowser(BaseBrowser):
    def __init__(self, config):
        super().__init__(config, stop_controller=STOP, disable_images=True)

    def login(self, user_id):
        self.login_common(
            user_id,
            resolve_password_for_user(self.config, user_id),
            url_top=self.config.url_top,
            login_button_id=Locators.BTN_LOGIN,
            user_id_id=Locators.USER_ID,
            password_id=Locators.PASSWORD,
            submit=lambda: self.safe_click(By.ID, Locators.BTN_GO),
            nav_home_id=Locators.NAV_HOME,
            sys_error_id=Locators.SYS_ERROR,
            logout_icon_css=Locators.LOGOUT_ICON,
        )

    def logout(self):
        self.safe_js("doAction(document.form1, gRsvWTransUserAttestationEndAction)")
        self.consume_alert_text()
        print("🚪 ログアウト完了")

    def go_lottery_page(self):
        self.safe_js("doAction(document.form1, gLotWTransLotElectListAction)")
        self.wait.until(EC.element_to_be_clickable((By.ID, Locators.LOTTERY_PAGE_READY)))

    def extract_lottery(self, user_id):
        soup = BeautifulSoup(self.driver.page_source, "html.parser")
        if soup.find(string=lambda s: s and "該当する抽選はありません。" in s):
            return [user_id, "", "", "", "", "", ""]

        table = soup.find("table", {"class": "table sp-block-table"})
        if not table:
            return [user_id, "取得失敗", "", "", "", "", ""]

        row_data = [user_id]
        trs = table.find_all("tr")[1:]

        for tr in trs:
            tds = tr.find_all("td")
            if len(tds) >= 3:
                place_text = tds[0].get_text(" ", strip=True)
                date_text = tds[1].get_text(" ", strip=True)
                time_text = tds[2].get_text(" ", strip=True)
                row_data += [date_text, time_text, place_text]
        if len(row_data) == 1:
            return [user_id, "読取失敗", "", "", "", "", ""]
        return row_data


def fetch_lottery_result(browser, user_id):
    browser.go_lottery_page()
    return normalize_row_data(browser.extract_lottery(user_id))


class AccountWorker(SimpleAccountWorker):
    def __init__(self, config, progress):
        super().__init__(
            config,
            progress,
            LotteryResultBrowser,
            fetch_lottery_result,
            should_stop,
            request_stop,
            output_width=len(OUTPUT_HEADER),
            start_action_label="の処理を開始",
            error_action_label="エラー発生",
            login_success_label="🔓 ログイン成功：{user_id}",
        )


def main():
    STOP.reset()
    run_simple_account_tool(
        load_account_tool_config(TOOL_FILE),
        OUTPUT_HEADER,
        AccountWorker,
        should_stop,
    )


if __name__ == "__main__":
    main()

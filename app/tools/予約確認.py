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

TOOL_FILE = "tools/予約確認.py"
OUTPUT_HEADER = get_output_header(TOOL_FILE)


# === Browser ===
class ReservationBrowser(BaseBrowser):
    def __init__(self, config):
        super().__init__(config, stop_controller=STOP, disable_images=True)

    def login(self, user_id):
        self.login_common(
            user_id,
            resolve_password_for_user(self.config, user_id),
            url_top=self.config.url_top,
            login_button_id="btn-login",
            user_id_id="userId",
            password_id="password",
            submit=lambda: self.safe_click(By.ID, "btn-go"),
            nav_home_id="nav-home",
        )

    def logout(self):
        self.safe_js("doAction(document.form1, gRsvWTransUserAttestationEndAction)")

    def go_reservation_page(self):
        self.safe_js("doAction(document.form1, gRsvWGetCancelRsvDataAction)")
        self.wait.until(EC.element_to_be_clickable((By.ID, "prwha1000")))

    def extract_reservation(self, user_id):
        soup = BeautifulSoup(self.driver.page_source, "html.parser")
        if soup.find(string=lambda s: s and "該当する予約はありません。" in s):
            return [[user_id, "", "", ""]]
        table = soup.find("table", class_="table sp-block-table")
        if not table:
            return [[user_id, "取得失敗", "", ""]]
        tbody = table.find("tbody", recursive=False)
        rows = []
        tr_iter = tbody.find_all("tr", recursive=False) if tbody else table.find_all("tr")[1:]
        for tr in tr_iter:
            tds = tr.find_all("td")
            if len(tds) >= 4:
                date_text = TextNormalizer.normalize_date_text(tds[1].text)
                time_text = TextNormalizer.normalize_time_text(tds[2].text)
                place_text = TextNormalizer.normalize_place_text(tds[3].text)
                rows.append([user_id, date_text, time_text, place_text])
        if not rows:
            return [[user_id, "取得失敗", "", ""]]
        return rows


def fetch_reservations(browser, user_id):
    browser.go_reservation_page()
    return browser.extract_reservation(user_id)


class AccountWorker(SimpleAccountWorker):
    def __init__(self, config, progress):
        super().__init__(
            config,
            progress,
            ReservationBrowser,
            fetch_reservations,
            should_stop,
            request_stop,
            output_width=len(OUTPUT_HEADER),
            start_action_label="の処理を開始",
            error_action_label="エラー発生",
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

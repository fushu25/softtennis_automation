import re
import sys
import unicodedata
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

TOOL_FILE = "tools/申し込み内容確認.py"
OUTPUT_HEADER = get_output_header(TOOL_FILE)


# === Browser ===
class ApplyListBrowser(BaseBrowser):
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
            post_submit_sleep=0.2,
        )

    def logout(self):
        self.safe_js("doAction(document.form1, gRsvWTransUserAttestationEndAction)")
        self.safe_get(self.config.url_top)

    def go_apply_list_page(self):
        self.safe_js("doAction(document.form1, gLotWTransLotCancelListAction)")
        self.wait.until(EC.presence_of_element_located((By.ID, "lottery-application")))
        self.wait.until(lambda d: d.execute_script("return document.readyState") == "complete")

    def extract_apply_list(self, user_id):
        soup = BeautifulSoup(self.driver.page_source, "html.parser")
        if soup.find(string=lambda s: s and "該当する" in s):
            return [user_id, "", "", "", "", "", ""]
        table = soup.select_one("#lottery-application table.sp-block-table")
        if not table:
            return [user_id, "取得失敗", "", "", "", "", ""]

        items = []
        valid_rows = 0
        for tr in table.find_all("tr")[1:]:
            tds = tr.find_all("td")
            if len(tds) < 6:
                continue
            valid_rows += 1
            # 「分類」列で絞ってから2件を数える。先頭が野球等でも読み飛ばす。
            # モバイル用の「分類：」ラベルは競技名に含めない。
            category = BeautifulSoup(str(tds[2]), "html.parser")
            for label in category.select(".title-sp"):
                label.decompose()
            sport = unicodedata.normalize("NFKC", category.get_text(strip=True))
            if not re.fullmatch(r"テニス(?:\s*\([^)]*\))?", sport):
                continue
            place_text = TextNormalizer.normalize_place_text(tds[3].text)
            date_text = TextNormalizer.normalize_date_text(tds[4].text)
            time_text = TextNormalizer.normalize_time_text(tds[5].text)
            items.append([place_text, date_text, time_text])
            if len(items) >= 2:
                break

        if valid_rows == 0:
            return [user_id, "取得失敗", "", "", "", "", ""]

        row_data = [user_id]
        for item in items:
            row_data.extend(item)
        while len(row_data) < 7:
            row_data.append("")
        return row_data


def fetch_apply_list(browser, user_id):
    browser.go_apply_list_page()
    return browser.extract_apply_list(user_id)


class AccountWorker(SimpleAccountWorker):
    def __init__(self, config, progress):
        super().__init__(
            config,
            progress,
            ApplyListBrowser,
            fetch_apply_list,
            should_stop,
            request_stop,
            output_width=len(OUTPUT_HEADER),
            start_action_label="処理中",
            error_action_label="エラー",
        )


def main():
    STOP.reset()
    run_simple_account_tool(
        load_account_tool_config(TOOL_FILE),
        OUTPUT_HEADER,
        AccountWorker,
        should_stop,
        completion_message="🎉 all done!（追記完了）",
    )


if __name__ == "__main__":
    main()

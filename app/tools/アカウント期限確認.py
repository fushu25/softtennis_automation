import sys
import re
import time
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

TOOL_FILE = "tools/アカウント期限確認.py"
OUTPUT_HEADER = get_output_header(TOOL_FILE)


def format_progress_label(user_id, row_data):
    if len(row_data) > 1 and row_data[1] == "ログイン不可":
        return f"{user_id} ログイン不可"
    return f"{user_id} 完了"


# === Browser ===
class LimitBrowser(BaseBrowser):
    def __init__(self, config):
        super().__init__(config, stop_controller=STOP, disable_images=True)
        self.penalty_note = ""

    def login(self, user_id):
        self.penalty_note = ""
        self.login_common(
            user_id,
            resolve_password_for_user(self.config, user_id),
            url_top=self.config.url_top,
            login_button_id="btn-login",
            user_id_id="userId",
            password_id="password",
            submit=lambda: self.safe_click(By.ID, "btn-go"),
            nav_home_id=None,
            penalty_text="",
        )
        penalty_note = self.capture_penalty_note()
        if penalty_note:
            self.penalty_note = penalty_note
        self.wait.until(EC.visibility_of_element_located((By.ID, "nav-home")))
        return True

    def capture_penalty_note(self, timeout_sec=1.5):
        end_time = time.time() + timeout_sec
        while time.time() < end_time:
            if "一時停止期間中です" in self.driver.page_source:
                break
            time.sleep(0.1)
        else:
            return ""

        period = self.extract_penalty_period()
        if not period:
            self.advance_penalty_page()
            period = self.extract_penalty_period(wait_for_header=True)

        if period:
            return f"一時停止期間中：{period}"
        return "一時停止期間中"

    def advance_penalty_page(self):
        try:
            self.safe_click(By.ID, "btn-go")
        except Exception:
            try:
                self.safe_js(
                    "document.getElementById('btn-go') && document.getElementById('btn-go').click()",
                    sleep=0.7,
                )
            except Exception:
                pass
        self.wait_login_settled()

    def extract_penalty_period(self, wait_for_header=False):
        period_text = ""
        try:
            if wait_for_header:
                self.wait.until(EC.presence_of_element_located((By.ID, "title_pana")))
            elem = self.driver.find_elements(By.ID, "title_pana")
            if elem:
                period_text = elem[0].text.strip()
        except Exception:
            period_text = ""
        if not period_text:
            match = re.search(r"一時停止期間[:：]\s*([0-9/]+[～~\\-][0-9/]+)", self.driver.page_source)
            if match:
                period_text = f"一時停止期間：{match.group(1)}"

        return period_text.replace("一時停止期間：", "").strip()

    def logout(self):
        self.safe_js("doAction(document.form1, gRsvWTransUserAttestationEndAction)")

    def extract_penalty_and_limit(self, user_id):
        soup = BeautifulSoup(self.driver.page_source, "html.parser")
        penalty_text = self.penalty_note or ""
        if not penalty_text and soup.find(
            string="一時停止期間中です。一時停止期間中は新規の予約申込み、抽選申込みはできません。"
        ):
            self.safe_js("doAction(document.form1, gRsvWUserMessageNextAction)", sleep=0.7)
            soup = BeautifulSoup(self.driver.page_source, "html.parser")
            penalty = soup.find(string=re.compile("一時停止期間"))
            penalty_text = penalty.strip() if penalty else "一時停止中"

        self.safe_js("doAction(document.form1, gRsvWTransUserUpdateItemSetAction)", sleep=0.7)
        self.wait.until(EC.presence_of_element_located((By.ID, "text-description")))
        soup = BeautifulSoup(self.driver.page_source, "html.parser")
        table = soup.find("table", class_="table sp-table")
        rows = table.find_all("tr") if table else []
        limit = rows[2].find_all("td")[0].text.strip() if len(rows) > 2 and rows[2].find_all("td") else ""

        penalty_text = TextNormalizer.normalize_limit_text(penalty_text)
        limit_text = TextNormalizer.normalize_limit_text(limit)
        self.penalty_note = ""
        return [user_id, penalty_text, limit_text]


def fetch_limit(browser, user_id):
    return browser.extract_penalty_and_limit(user_id)


class AccountWorker(SimpleAccountWorker):
    def __init__(self, config, progress):
        super().__init__(
            config,
            progress,
            LimitBrowser,
            fetch_limit,
            should_stop,
            request_stop,
            output_width=len(OUTPUT_HEADER),
            start_action_label="の処理開始",
            error_action_label="エラー発生",
        )


def main():
    STOP.reset()
    run_simple_account_tool(
        load_account_tool_config(TOOL_FILE),
        OUTPUT_HEADER,
        AccountWorker,
        should_stop,
        progress_label_formatter=format_progress_label,
    )


if __name__ == "__main__":
    main()

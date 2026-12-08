import json
import os
import sys
from datetime import datetime
from pathlib import Path

from bs4 import BeautifulSoup
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core.account_worker import SimpleAccountWorker
from core.browser import BaseBrowser
from core.environment import env_path, env_str
from core.stop_control import create_stop_api
from core.text_normalizer import TextNormalizer
from core.tool_config import (
    DEFAULT_CONFIG_DIR,
    load_account_tool_config,
    resolve_password_for_user,
)
from core.tool_runtime import run_simple_account_tool
from tool_registry import get_output_header

STOP, request_stop, should_stop, register_driver_process, request_force_stop = create_stop_api()

TOOL_FILE = "tools/当選確定.py"
OUTPUT_HEADER = get_output_header(TOOL_FILE)
DEFAULT_SELECTORS_PATH = DEFAULT_CONFIG_DIR / "confirm_win_selectors.json"
DEFAULT_DIAG_DIR = DEFAULT_CONFIG_DIR / "diagnostics"


class Locators:
    USER_ID = "userId"
    PASSWORD = "password"
    BTN_LOGIN = "btn-login"
    BTN_GO = "btn-go"
    NAV_HOME = "nav-home"
    SYS_ERROR = "sys-error"
    LOGOUT_ICON = "span.fj-icon.fj-icon-logout.fj-icon-20"
    LOTTERY_PAGE_READY = "plwfa2000"


def resolve_confirm_win_mode():
    mode = env_str("LOTTERY_CONFIRM_WIN_MODE", "capture").lower()
    if mode not in {"capture", "execute"}:
        return "capture"
    return mode


def resolve_selectors_path():
    return env_path("LOTTERY_CONFIRM_SELECTORS_PATH", DEFAULT_SELECTORS_PATH)


def load_verified_selectors(selectors_path=None):
    path = Path(selectors_path or resolve_selectors_path())
    if not path.exists():
        raise RuntimeError(
            "予約確定の実行モードには検証済みの confirm_win_selectors.json が必要です。"
            "先に DOM採取モード（capture）で当選画面のHTMLを取得し、セレクタを検証してください。"
        )
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"confirm_win_selectors.json を読み込めません: {exc}") from exc

    if not isinstance(data, dict) or data.get("verified") is not True:
        raise RuntimeError(
            "confirm_win_selectors.json が未検証（verified != true）のため、"
            "誤操作防止のため確定実行を中止しました。"
        )
    required_keys = ("confirm_button_selector", "completion_text")
    missing = [k for k in required_keys if not str(data.get(k, "")).strip()]
    if missing:
        raise RuntimeError(
            f"confirm_win_selectors.json に必須項目がありません: {', '.join(missing)}"
        )
    return data


def validate_confirm_win_runtime(mode=None, selectors_path=None):
    resolved_mode = mode or resolve_confirm_win_mode()
    if resolved_mode == "execute":
        return resolved_mode, load_verified_selectors(selectors_path)
    return resolved_mode, None


class ConfirmWinBrowser(BaseBrowser):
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

    def go_elect_list_page(self):
        self.safe_js("doAction(document.form1, gLotWTransLotElectListAction)")
        self.wait.until(EC.element_to_be_clickable((By.ID, Locators.LOTTERY_PAGE_READY)))

    def extract_wins(self):
        soup = BeautifulSoup(self.driver.page_source, "html.parser")
        if soup.find(string="該当する抽選はありません。"):
            return []
        table = soup.find("table", {"class": "table sp-block-table"})
        if not table:
            return []
        wins = []
        for tr in table.find_all("tr")[1:]:
            tds = tr.find_all("td")
            if len(tds) >= 3:
                place_text = TextNormalizer.normalize_place_text(tds[0].get_text(" ", strip=True))
                date_text = TextNormalizer.normalize_date_text(tds[1].get_text(" ", strip=True))
                time_text = TextNormalizer.normalize_time_text(tds[2].get_text(" ", strip=True))
                wins.append({"place": place_text, "date": date_text, "time": time_text})
        return wins

    def capture_dom_snapshot(self, user_id, diag_dir=None):
        target_dir = Path(diag_dir or os.getenv("LOTTERY_DIAG_DIR", "") or DEFAULT_DIAG_DIR)
        target_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = target_dir / f"win_dom_{stamp}_{user_id}.html"
        out_path.write_text(self.driver.page_source or "", encoding="utf-8")
        return out_path

    def execute_confirm_with_selectors(self, user_id, selectors):
        wins = self.extract_wins()
        if not wins:
            return [[user_id, "", "", "", "SKIP", "当選なし"]]

        button_selector = str(selectors["confirm_button_selector"]).strip()
        completion_text = str(selectors["completion_text"]).strip()
        submit_selector = str(selectors.get("submit_button_selector", "")).strip()

        results = []
        for win in wins:
            buttons = self.driver.find_elements(By.CSS_SELECTOR, button_selector)
            if not buttons:
                results.append([
                    user_id,
                    win["date"],
                    win["time"],
                    win["place"],
                    "SKIP",
                    "確定ボタンなし",
                ])
                continue
            buttons[0].click()
            self.consume_alert_text()
            if submit_selector:
                self.safe_click(By.CSS_SELECTOR, submit_selector)
                self.consume_alert_text()
            self.wait.until(
                lambda d: completion_text in (d.page_source or ""),
                f"予約確定の完了表示({completion_text})を確認できませんでした",
            )
            results.append([
                user_id,
                win["date"],
                win["time"],
                win["place"],
                "CONFIRMED",
                "予約確定完了",
            ])
            self.go_elect_list_page()
        return results


def process_confirm_win_account(browser, user_id, *, mode="capture", selectors=None):
    browser.go_elect_list_page()
    if mode == "capture":
        wins = browser.extract_wins()
        snapshot_path = browser.capture_dom_snapshot(user_id)
        if not wins:
            return [[user_id, "", "", "", "CAPTURED", f"当選なし / DOM保存: {snapshot_path.name}"]]
        return [
            [
                user_id,
                win["date"],
                win["time"],
                win["place"],
                "CAPTURED",
                f"DOM保存: {snapshot_path.name}",
            ]
            for win in wins
        ]
    return browser.execute_confirm_with_selectors(user_id, selectors)


class AccountWorker(SimpleAccountWorker):
    def __init__(self, config, progress, *, mode="capture", selectors=None):
        super().__init__(
            config,
            progress,
            ConfirmWinBrowser,
            lambda b, uid: process_confirm_win_account(b, uid, mode=mode, selectors=selectors),
            should_stop,
            request_stop,
            output_width=len(OUTPUT_HEADER),
            start_action_label="の当選確認を開始",
            error_action_label="エラー発生",
        )


def main():
    STOP.reset()
    mode, selectors = validate_confirm_win_runtime()
    print(f"🔧 当選確定モード: {mode}")
    run_simple_account_tool(
        load_account_tool_config(TOOL_FILE),
        OUTPUT_HEADER,
        lambda cfg, prog: AccountWorker(cfg, prog, mode=mode, selectors=selectors),
        should_stop,
    )


if __name__ == "__main__":
    main()

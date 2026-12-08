"""Chrome操作・待機・共通ログイン。各ツール固有の画面遷移はtoolsに置く。"""

import random
import re
import time

from selenium import webdriver
from selenium.webdriver.common.alert import Alert
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from core.environment import env_int
from core.errors import (
    LoginSkipError,
    NetworkUnavailableError,
    TransientSiteError,
    StopRequestedError,
    is_network_error,
    is_transient_site_error_text,
)
from core.stop_control import env_stop_requested


class InterruptibleWait(WebDriverWait):
    def __init__(self, driver, timeout, check_stopped):
        super().__init__(driver, timeout)
        self.check_stopped = check_stopped

    def _guard(self, method):
        def guarded(driver):
            self.check_stopped()
            return method(driver)
        return guarded

    def until(self, method, message=""):
        return super().until(self._guard(method), message)

    def until_not(self, method, message=""):
        return super().until_not(self._guard(method), message)


class BaseBrowser:
    CONGESTION_NOTICE_TEXT = "施設予約システムからのお知らせ"
    CONGESTION_UNAVAILABLE_TEXT = "現在、ご指定のページはアクセスできません"
    CONGESTION_RETRY_LATER_TEXT = "しばらく経ってから、アクセスしてください"
    NETWORK_ERROR_PAGE_TOKENS = (
        "err_internet_disconnected",
        "err_network_changed",
        "err_name_not_resolved",
        "err_address_unreachable",
        "err_tunnel_connection_failed",
        "err_proxy_connection_failed",
        "dns_probe_finished_no_internet",
        "dns_probe_finished_nxdomain",
        "インターネットに接続されていません",
    )
    DEFAULT_CONGESTION_RETRY_ATTEMPTS = 180
    DEFAULT_CONGESTION_RETRY_WAIT_SEC = 1
    DEFAULT_CONGESTION_RETRY_MAX_WAIT_SEC = 5

    def __init__(self, config, register_cb=None, *, stop_controller=None, incognito=True, disable_images=True):
        self.config = config
        self._stop_controller = stop_controller
        self.driver = None
        self.check_stopped()
        options = Options()
        if incognito:
            options.add_argument("--incognito")
        if disable_images:
            options.add_argument("--blink-settings=imagesEnabled=false")
        self.driver = webdriver.Chrome(options=options)
        register = stop_controller.register_driver_process if stop_controller else register_cb
        try:
            if register:
                register(self.driver.service.process)
                register(self.driver)
            self.check_stopped()
            self.wait = InterruptibleWait(self.driver, self.config.wait_timeout_sec, self.check_stopped)
        except Exception:
            self.close()
            raise

    def check_stopped(self):
        controller = getattr(self, "_stop_controller", None)
        if (controller.should_stop() if controller else env_stop_requested()):
            raise StopRequestedError("停止要求によりブラウザ操作を中断しました")

    def _config_int(self, attr_name, env_name, default):
        value = getattr(self.config, attr_name, None)
        if value is None:
            value = env_int(env_name, default)
        try:
            value = int(value)
        except (TypeError, ValueError):
            return default
        return value if value >= 1 else default

    def is_congestion_page(self):
        try:
            source = self.driver.page_source or ""
        except Exception:
            return False
        normalized = re.sub(r"\s+", "", source)
        has_notice = self.CONGESTION_NOTICE_TEXT in normalized
        has_unavailable = self.CONGESTION_UNAVAILABLE_TEXT in normalized
        has_retry_later = self.CONGESTION_RETRY_LATER_TEXT in normalized
        return has_notice and (has_unavailable or has_retry_later)

    def is_network_error_page(self):
        try:
            source = self.driver.page_source or ""
        except Exception as exc:
            return is_network_error(exc)
        try:
            title = self.driver.title or ""
        except Exception:
            title = ""
        try:
            current_url = self.driver.current_url or ""
        except Exception:
            current_url = ""
        text = f"{source} {title} {current_url}".lower()
        return any(token in text for token in self.NETWORK_ERROR_PAGE_TOKENS)

    def raise_if_network_error_page(self, url=None):
        if self.is_network_error_page():
            target = f": {url}" if url else ""
            raise NetworkUnavailableError(f"ネットワーク接続断を検出しました{target}")

    def wait_through_congestion_page(self):
        attempts = self._config_int(
            "congestion_retry_attempts",
            "LOTTERY_CONGESTION_RETRY_ATTEMPTS",
            self.DEFAULT_CONGESTION_RETRY_ATTEMPTS,
        )
        wait_sec = self._config_int(
            "congestion_retry_wait_sec",
            "LOTTERY_CONGESTION_RETRY_WAIT_SEC",
            self.DEFAULT_CONGESTION_RETRY_WAIT_SEC,
        )
        max_wait_sec = self._config_int(
            "congestion_retry_max_wait_sec",
            "LOTTERY_CONGESTION_RETRY_MAX_WAIT_SEC",
            self.DEFAULT_CONGESTION_RETRY_MAX_WAIT_SEC,
        )

        for attempt in range(1, attempts + 1):
            self.check_stopped()
            if not self.is_congestion_page():
                return
            if attempt == 1 or attempt % 10 == 0:
                print(f"⚠ サイト混雑ページを検出 → 再読み込み中 ({attempt}/{attempts})")
            time.sleep(min(wait_sec + random.uniform(0, wait_sec), max_wait_sec))
            self.check_stopped()
            try:
                self.driver.refresh()
                self.wait.until(lambda driver: driver.execute_script("return document.readyState") == "complete")
                self.raise_if_network_error_page()
            except Exception as exc:
                if is_network_error(exc):
                    raise NetworkUnavailableError("混雑ページ再読み込み中にネットワーク接続断を検出しました") from exc
                if attempt >= attempts:
                    raise TimeoutError("サイト混雑ページの再読み込みに失敗しました") from exc

        if self.is_congestion_page():
            raise TimeoutError("サイト混雑ページが解消されませんでした")

    def close(self):
        driver = getattr(self, "driver", None)
        self.driver = None
        if not driver:
            return
        controller = getattr(self, "_stop_controller", None)
        if controller:
            controller.close_driver(driver)
            return
        try:
            driver.quit()
        except Exception:
            try:
                driver.close()
            except Exception:
                pass

    def safe_get(self, url):
        self.check_stopped()
        try:
            self.driver.get(url)
            self.wait.until(lambda driver: driver.execute_script("return document.readyState") == "complete")
            self.raise_if_network_error_page(url)
            self.wait_through_congestion_page()
            self.raise_if_network_error_page(url)
        except NetworkUnavailableError:
            raise
        except Exception as exc:
            if is_network_error(exc):
                raise NetworkUnavailableError(f"ネットワーク接続断を検出しました: {url}") from exc
            raise

    def safe_click(self, by, value):
        self.check_stopped()
        self.wait.until(EC.element_to_be_clickable((by, value))).click()

    def safe_send_keys(self, by, value, text):
        self.check_stopped()
        el = self.wait.until(EC.presence_of_element_located((by, value)))
        el.clear()
        el.send_keys(text)

    def safe_js(self, script, sleep=0.5):
        self.check_stopped()
        self.driver.execute_script(script)
        time.sleep(sleep)

    def consume_alert_text(self):
        try:
            alert = Alert(self.driver)
            text = (alert.text or "").strip()
            alert.accept()
            time.sleep(1)
            return text
        except Exception:
            return ""

    @staticmethod
    def any_displayed(elems):
        for elem in elems:
            try:
                if elem.is_displayed():
                    return True
            except Exception:
                pass
        return False

    def wait_login_settled(self, wait_sec=0.3):
        self.wait.until(lambda driver: driver.execute_script("return document.readyState") == "complete")
        time.sleep(wait_sec)

    def detect_login_error(self, user_id, sys_error_id="sys-error", logout_icon_css="span.fj-icon.fj-icon-logout.fj-icon-20"):
        sys_error_elems = self.driver.find_elements(By.ID, sys_error_id)
        if self.any_displayed(sys_error_elems):
            error_parts = []
            for elem in sys_error_elems:
                try:
                    elem_text = (elem.text or "").strip()
                except Exception:
                    elem_text = ""
                if elem_text:
                    error_parts.append(elem_text)
            error_text = " ".join(error_parts)
            if is_transient_site_error_text(f"{error_text} {self.driver.page_source or ''}"):
                print(f"⚠ {user_id}: サイト一時エラー検出 → 再試行")
                raise TransientSiteError("データ通信エラー")
            print(f"⚠ {user_id}: エラーアイコン（表示）検出 → 再試行")
            return True
        if self.any_displayed(self.driver.find_elements(By.CSS_SELECTOR, logout_icon_css)):
            print(f"⚠ {user_id}: ログアウトアイコン（表示）検出 → 再試行")
            return True
        return False

    def login_common(
        self,
        user_id,
        password,
        *,
        url_top,
        login_button_id,
        user_id_id,
        password_id,
        submit,
        nav_home_id=None,
        penalty_text="一時停止期間中です",
        post_submit_sleep=0.2,
        sys_error_id="sys-error",
        logout_icon_css="span.fj-icon.fj-icon-logout.fj-icon-20",
    ):
        self.safe_get(url_top)
        self.safe_click(By.ID, login_button_id)
        self.safe_send_keys(By.ID, user_id_id, user_id)
        self.safe_send_keys(By.ID, password_id, password)
        if submit:
            submit()
        else:
            self.safe_click(By.ID, "btn-go")
        time.sleep(post_submit_sleep)
        alert_text = self.consume_alert_text()
        if alert_text:
            if is_transient_site_error_text(alert_text):
                raise TransientSiteError(alert_text)
            raise LoginSkipError(alert_text, kind="login")
        self.wait.until(lambda driver: driver.execute_script("return document.readyState") == "complete")
        if penalty_text and penalty_text in self.driver.page_source:
            raise LoginSkipError("一時停止期間中", kind="penalty")
        if nav_home_id:
            self.wait.until(EC.visibility_of_element_located((By.ID, nav_home_id)))
        self.wait_login_settled()
        if self.detect_login_error(user_id, sys_error_id=sys_error_id, logout_icon_css=logout_icon_css):
            raise RuntimeError("login not settled (error/logout icon visible)")

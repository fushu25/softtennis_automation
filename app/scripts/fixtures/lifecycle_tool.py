"""終了制御の検証専用。実サイト・Google Sheetsには接続しない。"""

import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

APP_DIR = Path(__file__).resolve().parents[2]
if str(APP_DIR) not in sys.path and not getattr(sys, "frozen", False):
    sys.path.insert(0, str(APP_DIR))

from core.stop_control import create_stop_api

STOP, request_stop, should_stop, register_driver_process, request_force_stop = create_stop_api()


def main():
    mode = os.environ["LOTTERY_TEST_MODE"]
    if mode in {"tree", "crash"}:
        child = subprocess.Popen([os.environ.get("LOTTERY_TEST_PYTHON", sys.executable), "-c", "import time; time.sleep(60)"])
        print(f"CHILD {child.pid}", flush=True)
        if mode == "crash":
            os._exit(7)
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        while True:
            time.sleep(0.1)
    if mode == "chrome":
        from selenium import webdriver
        from selenium.webdriver.chrome.service import Service
        from unittest.mock import patch
        from core.browser import BaseBrowser

        original_chrome = webdriver.Chrome

        def headless_chrome(*, options):
            options.add_argument("--headless=new")
            service = Service(os.environ["LOTTERY_TEST_CHROMEDRIVER"])
            return original_chrome(options=options, service=service)

        with patch("core.browser.webdriver.Chrome", side_effect=headless_chrome):
            browser = BaseBrowser(SimpleNamespace(wait_timeout_sec=5), stop_controller=STOP)
        try:
            browser.safe_get("about:blank")
            print(f"DRIVER {browser.driver.service.process.pid}", flush=True)
            while not should_stop():
                time.sleep(0.1)
        finally:
            browser.close()
        return
    print("READY", flush=True)
    while not should_stop():
        time.sleep(0.1)


if __name__ == "__main__":
    main()

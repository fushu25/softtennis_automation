import sys

import tkinter as tk

try:
    import webview
except Exception:
    webview = None

from launcher_core.tk_app import LauncherApp
from launcher_core.tool_process import (
    resource_path,
    run_tool_cli,
)
from launcher_core.web_api import WebLauncherAPI
from launcher_core.web_assets import read_launcher_html


if False:  # pragma: no cover
    import bs4  # noqa: F401
    import selenium  # noqa: F401
    import googleapiclient.discovery  # noqa: F401
    import google.oauth2.service_account  # noqa: F401
    from bs4 import BeautifulSoup  # noqa: F401
    from selenium.webdriver.common.alert import Alert  # noqa: F401
    from selenium.webdriver.common.by import By  # noqa: F401
    from selenium.webdriver.common.keys import Keys  # noqa: F401
    from selenium.webdriver.chrome.options import Options  # noqa: F401
    from selenium.webdriver.support import expected_conditions  # noqa: F401
    from selenium.webdriver.support.ui import Select, WebDriverWait  # noqa: F401
    from selenium.common.exceptions import NoAlertPresentException  # noqa: F401


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "--run-tool":
        raise SystemExit(run_tool_cli(sys.argv[2]))

    if webview is None:
        root = tk.Tk()
        app = LauncherApp(root)
        root.mainloop()
        return

    try:
        html = read_launcher_html()
    except OSError:
        html_path = resource_path("launcher_ui.html")
        if not html_path.exists():
            root = tk.Tk()
            app = LauncherApp(root)
            root.mainloop()
            return
        try:
            html = html_path.read_text(encoding="utf-8")
        except OSError:
            root = tk.Tk()
            app = LauncherApp(root)
            root.mainloop()
            return
    except Exception:
        root = tk.Tk()
        app = LauncherApp(root)
        root.mainloop()
        return

    api = WebLauncherAPI()
    window = webview.create_window(
        "抽選ツール ランチャー",
        html=html,
        js_api=api,
        width=1200,
        height=900,
        min_size=(960, 720),
        background_color="#1C1C1E",
    )
    api.set_window(window)
    webview.start()


if __name__ == "__main__":
    main()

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


def _parse_demo_port(argv, default=8765):
    for idx, arg in enumerate(argv):
        if arg == "--port" and idx + 1 < len(argv):
            try:
                return int(argv[idx + 1])
            except ValueError:
                return default
        if arg.startswith("--port="):
            try:
                return int(arg.split("=", 1)[1])
            except ValueError:
                return default
    return default


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "--run-tool":
        raise SystemExit(run_tool_cli(sys.argv[2]))

    demo_web_flag = "--demo-web" in sys.argv
    demo_flag = "--demo" in sys.argv
    demo_reset_flag = "--demo-reset" in sys.argv
    if demo_web_flag or (demo_flag and webview is None):
        from launcher_core.demo_mode import DemoWebLauncherAPI, run_demo_web_server

        port = _parse_demo_port(sys.argv, default=8765)
        open_browser = "--no-open" not in sys.argv
        api = DemoWebLauncherAPI(reset=demo_reset_flag, web_event_mode=True)
        run_demo_web_server(api, port=port, open_browser=open_browser)
        return

    if demo_flag:
        from launcher_core.demo_mode import DemoWebLauncherAPI

        html = read_launcher_html()
        api = DemoWebLauncherAPI(reset=demo_reset_flag, web_event_mode=False)
        window = webview.create_window(
            "【仮データ検証】抽選ツール ランチャー",
            html=html,
            js_api=api,
            width=1200,
            height=900,
            min_size=(960, 720),
            background_color="#1C1C1E",
        )
        api.set_window(window)
        webview.start()
        return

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

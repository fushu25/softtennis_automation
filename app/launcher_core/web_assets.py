from .tool_process import resource_path


def read_launcher_html():
    index_path = resource_path("launcher_web/index.html")
    css_path = resource_path("launcher_web/style.css")
    js_path = resource_path("launcher_web/app.js")

    html = index_path.read_text(encoding="utf-8")
    css = css_path.read_text(encoding="utf-8")
    js = js_path.read_text(encoding="utf-8")

    html = html.replace(
        '  <link rel="stylesheet" href="style.css" />',
        f"  <style>\n{css.rstrip()}\n  </style>",
    )
    html = html.replace(
        '  <script src="app.js"></script>',
        f"  <script>\n{js.rstrip()}\n  </script>",
    )
    return html

import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


ROOT_DIR = Path(__file__).resolve().parents[2]


STALE_PATTERNS = [
    "launcher.py.*ランチャー本体",
    "_execute_tool\\(\\) で子プロセス",
    "app/launcher.py`: 実行UI",
    "app/launcher.py` ランチャーUI",
    "onefile.*非推奨",
]


GENERATED_NAMES = {"__pycache__", ".DS_Store"}
GENERATED_SUFFIXES = {".pyc", ".tmp", ".log"}


def run(cmd, *, check=True):
    result = subprocess.run(
        cmd,
        cwd=ROOT_DIR,
        env={
            **os.environ,
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONUTF8": "1",
            "PYTHONIOENCODING": "utf-8",
        },
        text=True,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    if check and result.returncode != 0:
        raise RuntimeError(
            f"command failed ({result.returncode}): {' '.join(cmd)}\n{result.stdout}"
        )
    return result


def check_compileall():
    with tempfile.TemporaryDirectory() as cache:
        run([sys.executable, "-X", f"pycache_prefix={cache}", "-m", "compileall", "-q", "app"])


def check_imports():
    code = (
        "import sys; "
        "sys.path.insert(0, 'app'); "
        "from launcher_core.tk_app import LauncherApp; "
        "from launcher_core.tk_runtime import TkRuntimeMixin; "
        "from launcher_core.web_api import WebLauncherAPI; "
        "from launcher_core.web_assets import read_launcher_html; "
        "from launcher_core.run_controller import parse_progress_line; "
        "from launcher_core.run_context import resolve_effective_sheet_settings; "
        "from launcher_core.settings_store import normalize_a1_range; "
        "from core.lottery_common import NetworkUnavailableError, TransientSiteError, is_network_error, is_transient_site_error, is_transient_site_error_text; "
        "from core.lottery_sheets import RETRYABLE_API_STATUSES; "
        "from core.local_db import LocalDatabase; "
        "from core.storage import LocalDBStorageClient; "
        "from core.planner import date_to_grid_position, calculate_required_votes; "
        "from core.import_export import export_rows_to_csv; "
        "from launcher_core.updater import parse_version; "
        "from version import APP_VERSION, GITHUB_REPO; "
        "from tool_registry import get_output_header; "
        "from tools.lottery_apply_support import InputParser, OUTPUT_HEADER; "
        "from tools.counts_support import parse_md, build_rows; "
        "import importlib; "
        "apply_mod = importlib.import_module('tools.抽選申し込み'); "
        "browser = object.__new__(apply_mod.LotteryBrowser); "
        "assert LauncherApp.__name__ == 'LauncherApp'; "
        "assert TkRuntimeMixin.__name__ == 'TkRuntimeMixin'; "
        "assert WebLauncherAPI.__name__ == 'WebLauncherAPI'; "
        "assert parse_progress_line('PROGRESS 2/4 test') == ('完了件数: 2 / 4', 50); "
        "assert 'pywebviewready' in read_launcher_html(); "
        "assert normalize_a1_range('抽選申し込み!A;E') == '抽選申し込み!A:E'; "
        "assert resolve_effective_sheet_settings({'sheets_output_range':'抽選申し込み!A;E','progress_sheet_title':'抽選申し込み_進捗'}, 'tools/予約確認.py') == ('予約確認!A:D', '予約確認_進捗'); "
        "assert is_network_error(NetworkUnavailableError('manual stop')); "
        "assert is_network_error(Exception('net::ERR_INTERNET_DISCONNECTED')); "
        "assert not is_network_error(Exception('net::ERR_CONNECTION_TIMED_OUT')); "
        "assert not is_network_error(Exception('net::ERR_CONNECTION_RESET')); "
        "assert not is_network_error(Exception('Max retries exceeded with url')); "
        "assert is_transient_site_error_text('データ通信を正しく行うことができませんでした。時間をあけ再度操作を行って下さい。'); "
        "assert is_transient_site_error(TransientSiteError('temporary')); "
        "assert 429 in RETRYABLE_API_STATUSES; "
        "assert browser.confirm_entries_match({'place':'猿江','date':'9/15','time':'17:00-19:00'}, {'place':'猿江','date':'9/15','time':'17:00-19:00'}); "
        "assert not browser.confirm_entries_match({'place':'猿江','date':'9/15','time':'17:00-19:00'}, {'place':'猿江','date':'10/15','time':'17:00-19:00'}); "
        "assert get_output_header('tools/予約確認.py') == ['会員番号', '日付', '時間帯', 'コート']; "
        "assert OUTPUT_HEADER[0] == '会員番号'; "
        "assert InputParser().collect_entries(['u','','','','','','','','','','']) == ([], []); "
        "assert parse_md('2026/7/5') == (7, 5); "
        "assert build_rows(['7/5'], {'7/5_1700': 1}, {}, '取得不可')[0][0] == 1"
    )
    run([sys.executable, "-c", code])


def check_run_tool_missing_file():
    result = run(
        [sys.executable, "app/launcher.py", "--run-tool", "tools/存在しない.py"],
        check=False,
    )
    if result.returncode != 2:
        raise RuntimeError(
            f"--run-tool missing-file check failed: {result.returncode}\n{result.stdout}"
        )
    if "ファイルが見つかりません" not in result.stdout:
        raise RuntimeError(f"missing-file output was unexpected:\n{result.stdout}")


def check_core_behavior():
    result = run([sys.executable, "-B", "app/scripts/check_core.py"])
    print(result.stdout.strip())


def check_lifecycle_behavior():
    result = run([sys.executable, "-B", "app/scripts/check_lifecycle.py"])
    print(result.stdout.strip())


def check_result_behavior():
    result = run([sys.executable, "-B", "app/scripts/check_results.py"])
    print(result.stdout.strip())


def check_v2_behavior():
    result = run([sys.executable, "-B", "app/scripts/check_v2.py"])
    print(result.stdout.strip())


def check_account_management_behavior():
    result = run([sys.executable, "-B", "app/scripts/check_account_management.py"])
    print(result.stdout.strip())


def check_court_planning_behavior():
    result = run([sys.executable, "-B", "app/scripts/check_court_planning.py"])
    print(result.stdout.strip())


def check_court_allocation_behavior():
    result = run([sys.executable, "-B", "app/scripts/check_court_allocation.py"])
    print(result.stdout.strip())


def check_monthly_workflow_behavior():
    result = run([sys.executable, "-B", "app/scripts/check_monthly_workflow.py"])
    print(result.stdout.strip())


def check_generated_files():
    findings = []
    for directory, subdirs, files in os.walk(ROOT_DIR):
        folder = Path(directory)
        subdirs[:] = [name for name in subdirs if name != "__pycache__"]
        if folder == ROOT_DIR / "artifacts":
            subdirs[:] = [name for name in subdirs if name not in {"build", "dist"}]
        for name in files:
            if Path(name).suffix in GENERATED_SUFFIXES:
                findings.append(str((folder / name).relative_to(ROOT_DIR)))
    if findings:
        raise RuntimeError("generated files remain:\n" + "\n".join(sorted(findings)))


def check_docs_stale_text():
    targets = [ROOT_DIR / "README.md", *sorted((ROOT_DIR / "docs").rglob("*.md"))]
    for path in targets:
        for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if any(re.search(pattern, line) for pattern in STALE_PATTERNS):
                raise RuntimeError(f"stale docs text: {path.relative_to(ROOT_DIR)}:{line_no}: {line}")


def check_docs_layout():
    docs_dir = ROOT_DIR / "docs"
    required = [
        docs_dir / "README.md",
        docs_dir / "operations" / "TROUBLESHOOTING.md",
        docs_dir / "operations" / "SHEETS_FORMAT.md",
        docs_dir / "development" / "BUILD.md",
        docs_dir / "development" / "PROJECT_STRUCTURE.md",
        docs_dir / "development" / "MODULE_STRUCTURE.md",
        docs_dir / "development" / "TOOL_COMMON_MAP.md",
        docs_dir / "development" / "README_FILES.md",
        docs_dir / "development" / "diagrams",
        docs_dir / "handoff" / "HANDOFF.md",
        docs_dir / "handoff" / "build_handoff_pdf.py",
        docs_dir / "handoff" / "assets" / "抽選ツール_引き継ぎ教科書.pdf",
    ]
    missing = [str(path.relative_to(ROOT_DIR)) for path in required if not path.exists()]
    if missing:
        raise RuntimeError("docs layout is missing entries:\n" + "\n".join(missing))

    allowed_root_entries = {"README.md", "operations", "development", "handoff"}
    actual_root_entries = {path.name for path in docs_dir.iterdir()}
    unexpected = sorted(actual_root_entries - allowed_root_entries - GENERATED_NAMES)
    if unexpected:
        raise RuntimeError("unexpected docs root entries:\n" + "\n".join(unexpected))


def check_root_layout():
    allowed = {".git", ".github", ".gitignore", "AGENTS.md", "HANDOVER.md", "README.md", "app", "artifacts", "docs", "packaging"}
    actual = {path.name for path in ROOT_DIR.iterdir()}
    unexpected = sorted(actual - allowed - GENERATED_NAMES)
    if unexpected:
        raise RuntimeError("unexpected root entries:\n" + "\n".join(unexpected))


def check_web_assets():
    required = [
        ROOT_DIR / "app" / "launcher_web" / "index.html",
        ROOT_DIR / "app" / "launcher_web" / "design_system.css",
        ROOT_DIR / "app" / "launcher_web" / "style.css",
        ROOT_DIR / "app" / "launcher_web" / "app.js",
    ]
    missing = [str(path.relative_to(ROOT_DIR)) for path in required if not path.exists()]
    if missing:
        raise RuntimeError("web assets are missing:\n" + "\n".join(missing))
    legacy_lines = (ROOT_DIR / "app" / "launcher_ui.html").read_text(encoding="utf-8").splitlines()
    if len(legacy_lines) > 80:
        raise RuntimeError("launcher_ui.html should stay a small compatibility fallback")


def check_simple_tools_use_shared_runtime():
    simple_tools = [
        ROOT_DIR / "app" / "tools" / "予約確認.py",
        ROOT_DIR / "app" / "tools" / "抽選当落.py",
        ROOT_DIR / "app" / "tools" / "申し込み内容確認.py",
        ROOT_DIR / "app" / "tools" / "アカウント期限確認.py",
    ]
    forbidden = [
        "DEFAULT_PASSWORD",
        "DEFAULT_SHEETS_CREDENTIALS",
        "class ReservationRunner",
        "class LotteryRunner",
        "class ApplyListRunner",
        "class LimitRunner",
    ]
    findings = []
    for path in simple_tools:
        text = path.read_text(encoding="utf-8")
        for pattern in forbidden:
            if pattern in text:
                findings.append(f"{path.relative_to(ROOT_DIR)}: {pattern}")
        if "run_simple_account_tool" not in text:
            findings.append(f"{path.relative_to(ROOT_DIR)}: missing run_simple_account_tool")
        if "load_account_tool_config" not in text:
            findings.append(f"{path.relative_to(ROOT_DIR)}: missing load_account_tool_config")
    if findings:
        raise RuntimeError("simple tools are not using shared runtime:\n" + "\n".join(findings))


def main():
    checks = [
        ("compileall", check_compileall),
        ("imports", check_imports),
        ("core behavior", check_core_behavior),
        ("result behavior", check_result_behavior),
        ("v2 behavior", check_v2_behavior),
        ("account management behavior", check_account_management_behavior),
        ("court planning behavior", check_court_planning_behavior),
        ("court allocation behavior", check_court_allocation_behavior),
        ("monthly workflow behavior", check_monthly_workflow_behavior),
        ("lifecycle behavior", check_lifecycle_behavior),
        ("run-tool missing file", check_run_tool_missing_file),
        ("generated files", check_generated_files),
        ("stale docs text", check_docs_stale_text),
        ("docs layout", check_docs_layout),
        ("root layout", check_root_layout),
        ("web assets", check_web_assets),
        ("simple tools shared runtime", check_simple_tools_use_shared_runtime),
    ]
    for label, check in checks:
        check()
        print(f"OK {label}")
    print("OK project checks")


if __name__ == "__main__":
    main()

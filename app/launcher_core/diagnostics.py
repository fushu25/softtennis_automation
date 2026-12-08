import json
import os
import platform
import shutil
import sys
from datetime import datetime
from pathlib import Path

try:
    from importlib import metadata as importlib_metadata
except Exception:
    importlib_metadata = None

from .constants import CONFIG_PATH, DIAG_DIR, SETTINGS_ENV_MAP
from .logging_utils import ensure_dir, get_log_path
from .settings_store import validate_settings


def _mask_value(value):
    if value is None:
        return ""
    raw = str(value)
    if not raw:
        return ""
    if len(raw) <= 2:
        return "*" * len(raw)
    return f"{raw[0]}{'*' * (len(raw) - 2)}{raw[-1]}"


def mask_settings(settings):
    masked = dict(settings)
    for secret_key in ("password", "github_token"):
        if secret_key in masked:
            masked[secret_key] = _mask_value(masked[secret_key])
    return masked


def _get_package_version(name):
    if importlib_metadata is None:
        return "not installed"
    try:
        return importlib_metadata.version(name)
    except Exception:
        return "not installed"


def _find_chrome_paths():
    paths = []
    candidates = []
    if sys.platform == "darwin":
        candidates.extend([
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            str(Path.home() / "Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
        ])
    elif sys.platform == "win32":
        program_files = os.environ.get("ProgramFiles", "")
        program_files_x86 = os.environ.get("ProgramFiles(x86)", "")
        candidates.extend([
            os.path.join(program_files, "Google/Chrome/Application/chrome.exe"),
            os.path.join(program_files_x86, "Google/Chrome/Application/chrome.exe"),
        ])
    else:
        for name in ("google-chrome", "chrome", "chromium", "chromium-browser"):
            candidate = shutil.which(name)
            if candidate:
                candidates.append(candidate)

    for candidate in candidates:
        if candidate and Path(candidate).exists():
            paths.append(candidate)
    return sorted(set(paths))


def create_diagnostic_report(settings):
    ensure_dir(DIAG_DIR)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    report_dir = DIAG_DIR / f"diagnostic_{timestamp}"
    report_dir.mkdir(parents=True, exist_ok=True)

    masked = mask_settings(settings)
    launcher_path = Path(__file__).resolve().parents[1] / "launcher.py"
    report_lines = [
        "=== Launcher Diagnostic Report ===",
        f"Timestamp: {datetime.now().isoformat(sep=' ', timespec='seconds')}",
        f"Platform: {platform.platform()}",
        f"Python: {sys.version.split()[0]}",
        f"Launcher: {launcher_path}",
        f"Config: {CONFIG_PATH}",
    ]

    report_path = report_dir / "report.txt"
    settings_path = report_dir / "settings.json"

    try:
        settings_path.write_text(json.dumps(masked, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        report_lines.append("Settings: failed to write settings.json")

    report_lines.append("")
    report_lines.append("== Environment ==")
    for key, env_name in SETTINGS_ENV_MAP.items():
        value = masked.get(key, "")
        report_lines.append(f"{env_name}: {value}")
    report_lines.append(f"LOTTERY_WORKERS: {os.environ.get('LOTTERY_WORKERS', '')}")

    report_lines.append("")
    report_lines.append("== Dependencies ==")
    for pkg in ("selenium", "google-api-python-client", "google-auth", "beautifulsoup4"):
        report_lines.append(f"{pkg}: {_get_package_version(pkg)}")

    report_lines.append("")
    report_lines.append("== Chrome/Driver ==")
    chrome_paths = _find_chrome_paths()
    chromedriver_path = shutil.which("chromedriver")
    report_lines.append(f"Chrome: {', '.join(chrome_paths) if chrome_paths else 'not found'}")
    report_lines.append(f"Chromedriver: {chromedriver_path or 'not found'}")

    report_lines.append("")
    report_lines.append("== Settings Check ==")
    try:
        ok, report = validate_settings(settings)
        report_lines.append("OK" if ok else "NG")
        report_lines.append(report)
    except Exception as exc:
        report_lines.append(f"ERROR: {exc}")

    log_path = get_log_path()
    if log_path.exists():
        try:
            shutil.copy2(log_path, report_dir / log_path.name)
            report_lines.append("")
            report_lines.append(f"Log copied: {log_path.name}")
        except OSError:
            report_lines.append("")
            report_lines.append("Log copy: failed")

    try:
        report_path.write_text("\n".join(report_lines), encoding="utf-8")
    except OSError as exc:
        return {"ok": False, "message": f"診断レポートの作成に失敗しました: {exc}"}

    return {"ok": True, "path": str(report_path), "dir": str(report_dir)}

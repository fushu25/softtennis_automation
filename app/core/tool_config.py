from dataclasses import dataclass, field
from pathlib import Path

from core.environment import (
    env_int,
    env_path,
    env_str,
    resolve_workers,
)
from core.local_db import DEFAULT_DB_FILENAME, LocalDatabase, default_target_ym
from tool_registry import require_tool


DEFAULT_URL_TOP = "https://kouen.sports.metro.tokyo.lg.jp/web/index.jsp"
DEFAULT_CONFIG_DIR = Path.home() / "Documents/抽選申込ツール"
DEFAULT_PASSWORD = "34Softtennis"
DEFAULT_WAIT_TIMEOUT_SEC = 10
DEFAULT_MAX_RETRIES_PER_USER = 5
DEFAULT_BOT_ALERT_TEXT = "確認のため、チェックを入れてから、再度「申込み」ボタンをクリックしてください。"
DEFAULT_BOT_ALERT_COOLDOWN_SEC = 3
DEFAULT_WORKERS = 3

DEFAULT_STORAGE_MODE = "sqlite"
DEFAULT_DB_PATH = DEFAULT_CONFIG_DIR / DEFAULT_DB_FILENAME

DEFAULT_SHEETS_CREDENTIALS = DEFAULT_CONFIG_DIR / "lateral-imagery-484213-u2-1573d1fece7c.json"
DEFAULT_SHEETS_INPUT_ID = "1ky9mVMqWoT0-VjrqpI60z7Xb34a1st_OfDM1n4Z_2aI"
DEFAULT_SHEETS_INPUT_RANGE = "出力一部!A:K"
DEFAULT_SHEETS_OUTPUT_ID = "1ky9mVMqWoT0-VjrqpI60z7Xb34a1st_OfDM1n4Z_2aI"
DEFAULT_DELETE_PROGRESS_SHEET = True


@dataclass(frozen=True)
class AccountToolConfig:
    url_top: str = DEFAULT_URL_TOP
    password: str = DEFAULT_PASSWORD
    wait_timeout_sec: int = DEFAULT_WAIT_TIMEOUT_SEC
    max_retries_per_user: int = DEFAULT_MAX_RETRIES_PER_USER
    bot_alert_text: str = DEFAULT_BOT_ALERT_TEXT
    bot_alert_cooldown_sec: int = DEFAULT_BOT_ALERT_COOLDOWN_SEC
    workers: int = DEFAULT_WORKERS
    storage_mode: str = DEFAULT_STORAGE_MODE
    db_path: Path = DEFAULT_DB_PATH
    target_ym: str = ""
    tool_key: str = ""
    alloc_phase: str = "all"
    password_map: dict = field(default_factory=dict)
    sheets_credentials: Path = DEFAULT_SHEETS_CREDENTIALS
    sheets_input_id: str = DEFAULT_SHEETS_INPUT_ID
    sheets_input_range: str = DEFAULT_SHEETS_INPUT_RANGE
    sheets_output_id: str = DEFAULT_SHEETS_OUTPUT_ID
    sheets_output_range: str = ""
    progress_sheet_title: str = ""
    delete_progress_sheet: bool = DEFAULT_DELETE_PROGRESS_SHEET


def load_password_map(storage_mode, db_path):
    if storage_mode != "sqlite" or not db_path or not Path(db_path).exists():
        return {}
    try:
        return LocalDatabase(db_path).get_password_map()
    except Exception:
        return {}


def resolve_password_for_user(config, user_id):
    uid = str(user_id or "").strip()
    pw_map = getattr(config, "password_map", None) or {}
    custom = str(pw_map.get(uid, "") or "").strip()
    return custom if custom else config.password


def load_account_tool_config(filename):
    tool = require_tool(filename)
    storage_mode = env_str("LOTTERY_STORAGE", DEFAULT_STORAGE_MODE).lower()
    if storage_mode not in {"sqlite", "sheets"}:
        storage_mode = DEFAULT_STORAGE_MODE
    db_path = env_path("LOTTERY_DB_PATH", DEFAULT_DB_PATH)
    target_ym = env_str("LOTTERY_TARGET_YM", default_target_ym())
    alloc_phase = env_str("LOTTERY_ALLOC_PHASE", "all")
    return AccountToolConfig(
        password=env_str("LOTTERY_PASSWORD", DEFAULT_PASSWORD),
        wait_timeout_sec=env_int(
            "LOTTERY_WAIT_TIMEOUT_SEC",
            tool.get("default_wait_timeout_sec", DEFAULT_WAIT_TIMEOUT_SEC),
        ),
        max_retries_per_user=env_int(
            "LOTTERY_MAX_RETRIES_PER_USER",
            tool.get("default_max_retries_per_user", DEFAULT_MAX_RETRIES_PER_USER),
        ),
        storage_mode=storage_mode,
        db_path=db_path,
        target_ym=target_ym,
        tool_key=tool.get("tool_key", ""),
        alloc_phase=alloc_phase,
        password_map=load_password_map(storage_mode, db_path),
        sheets_credentials=env_path(
            "LOTTERY_SHEETS_CREDENTIALS",
            DEFAULT_SHEETS_CREDENTIALS,
        ),
        sheets_input_id=env_str("LOTTERY_SHEETS_INPUT_ID", DEFAULT_SHEETS_INPUT_ID),
        sheets_input_range=env_str("LOTTERY_SHEETS_INPUT_RANGE", DEFAULT_SHEETS_INPUT_RANGE),
        sheets_output_id=env_str("LOTTERY_SHEETS_OUTPUT_ID", DEFAULT_SHEETS_OUTPUT_ID),
        sheets_output_range=env_str(
            "LOTTERY_SHEETS_OUTPUT_RANGE",
            tool.get("output_range", ""),
        ),
        progress_sheet_title=env_str(
            "LOTTERY_PROGRESS_SHEET_TITLE",
            tool.get("progress_title", ""),
        ),
        workers=resolve_workers(tool.get("default_workers", DEFAULT_WORKERS)),
    )

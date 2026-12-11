from core.tool_config import (
    DEFAULT_CONFIG_DIR,
    DEFAULT_DB_PATH,
    DEFAULT_MAX_RETRIES_PER_USER,
    DEFAULT_PASSWORD,
    DEFAULT_SHEETS_CREDENTIALS,
    DEFAULT_SHEETS_INPUT_ID,
    DEFAULT_SHEETS_INPUT_RANGE,
    DEFAULT_SHEETS_OUTPUT_ID,
    DEFAULT_STORAGE_MODE,
    DEFAULT_WORKERS,
)
from tool_registry import require_tool
from version import GITHUB_REPO


_DEFAULT_TOOL = require_tool("tools/抽選申し込み.py")
DEFAULT_SHEETS_OUTPUT_RANGE = _DEFAULT_TOOL["output_range"]
DEFAULT_PROGRESS_SHEET_TITLE = _DEFAULT_TOOL["progress_title"]

CONFIG_DIR = DEFAULT_CONFIG_DIR
CONFIG_PATH = CONFIG_DIR / "launcher_settings.json"
SETTINGS_BACKUP_PATH = CONFIG_DIR / "launcher_settings.backup.json"
LOG_DIR = CONFIG_DIR / "logs"
DIAG_DIR = CONFIG_DIR / "diagnostics"
RUN_DIR = CONFIG_DIR / "run"

SETTINGS_DEFAULTS = {
    "storage_mode": DEFAULT_STORAGE_MODE,
    "db_path": str(DEFAULT_DB_PATH),
    "password": DEFAULT_PASSWORD,
    "max_retries_per_user": DEFAULT_MAX_RETRIES_PER_USER,
    "default_target_ym": "",
    "github_repo": GITHUB_REPO,
    "github_token": "",
    "roster_sheet_id": "1GZSXCS6TYkfvarsYJoHVhCnqmgbffmKGxTWelqh4pFI",
    "roster_tab_name": "",
    "sheets_credentials": str(DEFAULT_SHEETS_CREDENTIALS),
    "sheets_input_id": DEFAULT_SHEETS_INPUT_ID,
    "sheets_input_range": DEFAULT_SHEETS_INPUT_RANGE,
    "sheets_output_id": DEFAULT_SHEETS_OUTPUT_ID,
    "sheets_output_range": DEFAULT_SHEETS_OUTPUT_RANGE,
    "progress_sheet_title": DEFAULT_PROGRESS_SHEET_TITLE,
}

SETTINGS_ENV_MAP = {
    "storage_mode": "LOTTERY_STORAGE",
    "db_path": "LOTTERY_DB_PATH",
    "password": "LOTTERY_PASSWORD",
    "max_retries_per_user": "LOTTERY_MAX_RETRIES_PER_USER",
    "sheets_credentials": "LOTTERY_SHEETS_CREDENTIALS",
    "sheets_input_id": "LOTTERY_SHEETS_INPUT_ID",
    "sheets_input_range": "LOTTERY_SHEETS_INPUT_RANGE",
    "sheets_output_id": "LOTTERY_SHEETS_OUTPUT_ID",
    "sheets_output_range": "LOTTERY_SHEETS_OUTPUT_RANGE",
    "progress_sheet_title": "LOTTERY_PROGRESS_SHEET_TITLE",
}

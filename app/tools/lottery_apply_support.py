from dataclasses import dataclass, field
from pathlib import Path

from core.local_db import default_target_ym
from core.tool_config import (
    DEFAULT_BOT_ALERT_COOLDOWN_SEC,
    DEFAULT_BOT_ALERT_TEXT,
    DEFAULT_DB_PATH,
    DEFAULT_DELETE_PROGRESS_SHEET,
    DEFAULT_MAX_RETRIES_PER_USER,
    DEFAULT_PASSWORD,
    DEFAULT_SHEETS_CREDENTIALS,
    DEFAULT_SHEETS_INPUT_ID,
    DEFAULT_SHEETS_INPUT_RANGE,
    DEFAULT_SHEETS_OUTPUT_ID,
    DEFAULT_STORAGE_MODE,
    DEFAULT_URL_TOP,
    DEFAULT_WAIT_TIMEOUT_SEC as COMMON_DEFAULT_WAIT_TIMEOUT_SEC,
    load_password_map,
)
from core.text_normalizer import TextNormalizer
from core.environment import (
    env_int,
    env_path,
    env_str,
    resolve_workers,
)
from tool_registry import get_output_header, require_tool, upgrade_lottery_output_range


TOOL_FILE = "tools/抽選申し込み.py"
_TOOL = require_tool(TOOL_FILE)

DEFAULT_WAIT_TIMEOUT_SEC = _TOOL.get("default_wait_timeout_sec", COMMON_DEFAULT_WAIT_TIMEOUT_SEC)
DEFAULT_USEDATE_CHANGE_TIMEOUT_SEC = 10
DEFAULT_RECAPTCHA_WAIT_SEC = 600
DEFAULT_RECAPTCHA_POLL_SEC = 5
DEFAULT_CONFIRM_MAX_ATTEMPTS = 3
DEFAULT_APPLY_STEP_WAIT_SEC = 1
DEFAULT_WORKERS = _TOOL.get("default_workers", 1)
DEFAULT_SHEETS_OUTPUT_RANGE = _TOOL["output_range"]
DEFAULT_PROGRESS_SHEET_TITLE = _TOOL["progress_title"]

OUTPUT_HEADER = get_output_header(TOOL_FILE)


@dataclass(frozen=True)
class AppConfig:
    url_top: str = DEFAULT_URL_TOP
    password: str = DEFAULT_PASSWORD
    max_retries_per_user: int = DEFAULT_MAX_RETRIES_PER_USER
    wait_timeout_sec: int = DEFAULT_WAIT_TIMEOUT_SEC
    usedate_change_timeout_sec: int = DEFAULT_USEDATE_CHANGE_TIMEOUT_SEC
    recaptcha_wait_sec: int = DEFAULT_RECAPTCHA_WAIT_SEC
    recaptcha_poll_sec: int = DEFAULT_RECAPTCHA_POLL_SEC
    confirm_max_attempts: int = DEFAULT_CONFIRM_MAX_ATTEMPTS
    apply_step_wait_sec: int = DEFAULT_APPLY_STEP_WAIT_SEC
    bot_alert_text: str = DEFAULT_BOT_ALERT_TEXT
    bot_alert_cooldown_sec: int = DEFAULT_BOT_ALERT_COOLDOWN_SEC
    workers: int = DEFAULT_WORKERS
    storage_mode: str = DEFAULT_STORAGE_MODE
    db_path: Path = DEFAULT_DB_PATH
    target_ym: str = ""
    tool_key: str = "apply"
    alloc_phase: str = "all"
    password_map: dict = field(default_factory=dict)
    sheets_credentials: Path = DEFAULT_SHEETS_CREDENTIALS
    sheets_input_id: str = DEFAULT_SHEETS_INPUT_ID
    sheets_input_range: str = DEFAULT_SHEETS_INPUT_RANGE
    sheets_output_id: str = DEFAULT_SHEETS_OUTPUT_ID
    sheets_output_range: str = DEFAULT_SHEETS_OUTPUT_RANGE
    progress_sheet_title: str = DEFAULT_PROGRESS_SHEET_TITLE
    delete_progress_sheet: bool = DEFAULT_DELETE_PROGRESS_SHEET


@dataclass(frozen=True)
class LotterySpec:
    pref_index: int
    week_offset: int
    col_index: int
    row_index: int
    bname: str
    iname: str


class Locators:
    USER_ID = "userId"
    PASSWORD = "password"
    BTN_LOGIN = "btn-login"
    NAV_HOME = "nav-home"
    USER_MENU = "userMenu"
    SYS_ERROR = "sys-error"
    LOGOUT_ICON = "span.fj-icon.fj-icon-logout.fj-icon-20"
    LOTTERY_INFO_LIST = "lottery-info-list-area"
    BNAME = "bname"
    INAME = "iname"
    APPLY = "apply"
    USEDATE_TABLE = "usedate-table"
    USEDATE_LOADING = "usedate-loading"
    BTN_GO = "btn-go"
    CONFIRM_TABLE = "table.table.sp-block-table"
    COMPLETION_ARTICLE = "main#plwdc1000 article#fin-lottery"


class LogFormatter:
    @staticmethod
    def normalize_place_text(text):
        return TextNormalizer.normalize_place_text(text)

    @staticmethod
    def normalize_date_text(text):
        return TextNormalizer.normalize_date_text(text)

    @staticmethod
    def normalize_time_text(text):
        return TextNormalizer.normalize_time_text(text)

    @staticmethod
    def format_entry(entry):
        if not entry:
            return ""
        place = entry.get("place") or entry.get("raw_place") or ""
        date = entry.get("date") or entry.get("raw_date") or ""
        time_text = entry.get("time") or entry.get("raw_time") or ""
        return " ".join(p for p in [place, date, time_text] if p)

    @staticmethod
    def make_entry(place_text, date_text, time_text):
        return {
            "place": LogFormatter.normalize_place_text(place_text),
            "date": LogFormatter.normalize_date_text(date_text),
            "time": LogFormatter.normalize_time_text(time_text),
            "raw_place": place_text,
            "raw_date": date_text,
            "raw_time": time_text,
        }


class InputParser:
    def parse_entry(self, row, offset, pref_index):
        idxs = [1 + offset, 2 + offset, 3 + offset, 4 + offset, 5 + offset]
        if len(row) <= max(idxs):
            return None, ""
        values = [row[i].strip() for i in idxs]
        if not any(values):
            return None, ""
        if not all(values):
            return None, f"{pref_index}件目データ不足"
        try:
            return (
                LotterySpec(
                    pref_index=pref_index,
                    week_offset=int(values[0]),
                    col_index=int(values[1]),
                    row_index=int(values[2]),
                    bname=values[3],
                    iname=values[4],
                ),
                "",
            )
        except ValueError:
            return None, f"{pref_index}件目数値不正"

    def collect_entries(self, row):
        entries = []
        skips = []
        for pref_index, offset in [(1, 0), (2, 5)]:
            spec, note = self.parse_entry(row, offset, pref_index)
            if spec:
                entries.append(spec)
            elif note:
                skips.append((pref_index, note))
        return entries, skips


def load_config():
    storage_mode = env_str("LOTTERY_STORAGE", DEFAULT_STORAGE_MODE).lower()
    if storage_mode not in {"sqlite", "sheets"}:
        storage_mode = DEFAULT_STORAGE_MODE
    db_path = env_path("LOTTERY_DB_PATH", DEFAULT_DB_PATH)
    target_ym = env_str("LOTTERY_TARGET_YM", default_target_ym())
    alloc_phase = env_str("LOTTERY_ALLOC_PHASE", "all")
    return AppConfig(
        password=env_str("LOTTERY_PASSWORD", DEFAULT_PASSWORD),
        max_retries_per_user=env_int(
            "LOTTERY_MAX_RETRIES_PER_USER",
            DEFAULT_MAX_RETRIES_PER_USER,
        ),
        storage_mode=storage_mode,
        db_path=db_path,
        target_ym=target_ym,
        tool_key="apply",
        alloc_phase=alloc_phase,
        password_map=load_password_map(storage_mode, db_path),
        sheets_credentials=env_path(
            "LOTTERY_SHEETS_CREDENTIALS",
            DEFAULT_SHEETS_CREDENTIALS,
        ),
        sheets_input_id=env_str("LOTTERY_SHEETS_INPUT_ID", DEFAULT_SHEETS_INPUT_ID),
        sheets_input_range=env_str("LOTTERY_SHEETS_INPUT_RANGE", DEFAULT_SHEETS_INPUT_RANGE),
        sheets_output_id=env_str("LOTTERY_SHEETS_OUTPUT_ID", DEFAULT_SHEETS_OUTPUT_ID),
        sheets_output_range=upgrade_lottery_output_range(
            env_str("LOTTERY_SHEETS_OUTPUT_RANGE", DEFAULT_SHEETS_OUTPUT_RANGE)
        ),
        progress_sheet_title=env_str(
            "LOTTERY_PROGRESS_SHEET_TITLE",
            DEFAULT_PROGRESS_SHEET_TITLE,
        ),
        apply_step_wait_sec=env_int(
            "LOTTERY_APPLY_STEP_WAIT_SEC",
            DEFAULT_APPLY_STEP_WAIT_SEC,
        ),
        workers=resolve_workers(DEFAULT_WORKERS),
    )

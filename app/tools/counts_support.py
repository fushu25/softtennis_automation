import datetime
import os
import re
from dataclasses import dataclass
from pathlib import Path

from bs4 import BeautifulSoup

from core.environment import (
    env_int,
    env_path,
    env_str,
)
from core.local_db import default_target_ym
from core.tool_config import (
    DEFAULT_DB_PATH,
    DEFAULT_PASSWORD,
    DEFAULT_SHEETS_CREDENTIALS,
    DEFAULT_SHEETS_INPUT_ID,
    DEFAULT_STORAGE_MODE,
    DEFAULT_URL_TOP,
)


DEFAULT_WAIT_TIMEOUT_SEC = 30
DEFAULT_USEDATE_CHANGE_TIMEOUT_SEC = 20
DEFAULT_MAX_RETRIES = 3
DEFAULT_MAX_WEEKS = 10
DEFAULT_RETRY_WAIT_SEC = 2

DEFAULT_SHEETS_ID = DEFAULT_SHEETS_INPUT_ID
DEFAULT_SHEET_NAME = "申し込み数用"

LOGIN_ID_CELL = "J3"
LOGIN_PW_CELL = "J4"

TARGETS = {
    "sarue": {"bname": "1301040", "iname": "10400030"},
    "hikari": {"bname": "1301190", "iname": "11900050"},
}
TARGET_STIMES = ["1700", "1900"]


class Locators:
    USER_ID = "userId"
    PASSWORD = "password"
    BTN_LOGIN = "btn-login"
    NAV_HOME = "nav-home"
    LOTTERY_INFO_LIST = "lottery-info-list-area"
    BNAME = "bname"
    INAME = "iname"
    USEDATE_TABLE = "usedate-table"
    USEDATE_LOADING = "usedate-loading"
    NEXT_WEEK = "next-week"
    FIRST_WEEK = "first-week"


@dataclass(frozen=True)
class AppConfig:
    url_top: str = DEFAULT_URL_TOP
    password: str = DEFAULT_PASSWORD
    wait_timeout_sec: int = DEFAULT_WAIT_TIMEOUT_SEC
    usedate_change_timeout_sec: int = DEFAULT_USEDATE_CHANGE_TIMEOUT_SEC
    max_retries: int = DEFAULT_MAX_RETRIES
    max_weeks: int = DEFAULT_MAX_WEEKS
    retry_wait_sec: int = DEFAULT_RETRY_WAIT_SEC
    storage_mode: str = DEFAULT_STORAGE_MODE
    db_path: Path = DEFAULT_DB_PATH
    target_ym: str = ""
    sheets_credentials: Path = DEFAULT_SHEETS_CREDENTIALS
    sheets_id: str = DEFAULT_SHEETS_ID
    sheet_name: str = DEFAULT_SHEET_NAME


class Layout:
    def __init__(self, evening_start, night_start, count):
        self.evening_start = evening_start
        self.night_start = night_start
        self.count = count

    @property
    def evening_end(self):
        return self.evening_start + self.count - 1

    @property
    def night_end(self):
        return self.night_start + self.count - 1


def load_config():
    sheets_id = env_str("LOTTERY_SHEETS_INPUT_ID", "")
    if not sheets_id:
        sheets_id = env_str("LOTTERY_SHEETS_OUTPUT_ID", DEFAULT_SHEETS_ID)
    storage_mode = env_str("LOTTERY_STORAGE", DEFAULT_STORAGE_MODE).lower()
    if storage_mode not in {"sqlite", "sheets"}:
        storage_mode = DEFAULT_STORAGE_MODE
    return AppConfig(
        password=env_str("LOTTERY_PASSWORD", DEFAULT_PASSWORD),
        wait_timeout_sec=env_int("LOTTERY_WAIT_TIMEOUT_SEC", DEFAULT_WAIT_TIMEOUT_SEC),
        usedate_change_timeout_sec=env_int(
            "LOTTERY_USEDATE_CHANGE_TIMEOUT_SEC",
            DEFAULT_USEDATE_CHANGE_TIMEOUT_SEC,
        ),
        max_retries=env_int("LOTTERY_COUNTS_MAX_RETRIES", DEFAULT_MAX_RETRIES),
        max_weeks=env_int("LOTTERY_COUNTS_MAX_WEEKS", DEFAULT_MAX_WEEKS),
        retry_wait_sec=env_int("LOTTERY_COUNTS_RETRY_WAIT_SEC", DEFAULT_RETRY_WAIT_SEC),
        storage_mode=storage_mode,
        db_path=env_path("LOTTERY_DB_PATH", DEFAULT_DB_PATH),
        target_ym=env_str("LOTTERY_TARGET_YM", default_target_ym()),
        sheets_credentials=env_path(
            "LOTTERY_SHEETS_CREDENTIALS",
            DEFAULT_SHEETS_CREDENTIALS,
        ),
        sheets_id=sheets_id or DEFAULT_SHEETS_ID,
    )


def load_counts_mode():
    return normalize_mode(os.getenv("LOTTERY_COUNTS_MODE", "both"))


def parse_md(value):
    if not value:
        return None
    if isinstance(value, datetime.date):
        return value.month, value.day
    text = str(value).strip()
    text = text.translate(str.maketrans("０１２３４５６７８９／", "0123456789/"))
    m = re.search(r"(\d{4})\s*[/-]\s*(\d{1,2})\s*[/-]\s*(\d{1,2})", text)
    if m:
        return int(m.group(2)), int(m.group(3))
    m = re.search(r"(\d{1,2})\s*月\s*(\d{1,2})\s*日", text)
    if m:
        return int(m.group(1)), int(m.group(2))
    m = re.search(r"(\d{1,2})[/-](\d{1,2})", text)
    if m:
        return int(m.group(1)), int(m.group(2))
    return None


def md_key(month, day):
    return f"{month}/{day}"


def read_login_info(sheets, sheet_name: str):
    values = sheets.read_values(f"{sheet_name}!{LOGIN_ID_CELL}:{LOGIN_PW_CELL}")
    user_id = values[0][0] if len(values) > 0 and values[0] else ""
    password = values[1][0] if len(values) > 1 and values[1] else ""
    return str(user_id).strip(), str(password).strip()


def find_layout(sheets, sheet_name: str):
    col_a = sheets.read_values(f"{sheet_name}!A1:A200")
    night_label_row = None
    for idx, row in enumerate(col_a, start=1):
        if row and row[0] == "夜の最終調整":
            night_label_row = idx
            break
    if night_label_row is None:
        raise RuntimeError("「夜の最終調整」が見つかりません。")
    evening_start = 10
    count = night_label_row - evening_start - 2
    if count < 1:
        raise RuntimeError("日付行数が取得できません。")
    night_start = night_label_row + 3
    return Layout(evening_start, night_start, count)


def read_dates(sheets, sheet_name: str, layout: Layout):
    evening_values = sheets.read_values(
        f"{sheet_name}!A{layout.evening_start}:A{layout.evening_end}"
    )
    night_values = sheets.read_values(
        f"{sheet_name}!A{layout.night_start}:A{layout.night_end}"
    )
    evening_dates = [row[0] if row else "" for row in evening_values]
    night_dates = [row[0] if row else "" for row in night_values]
    all_dates = [d for d in evening_dates + night_dates if d]
    return evening_dates, night_dates, all_dates


def parse_usedate_counts(html):
    soup = BeautifulSoup(html, "html.parser")
    header_dates = []
    for inp in soup.select('input[name="selectUseYMD"]'):
        ymd = inp.get("value", "")
        if len(ymd) == 8 and ymd.isdigit():
            month = int(ymd[4:6])
            day = int(ymd[6:8])
            key = md_key(month, day)
            if key not in header_dates:
                header_dates.append(key)
    if not header_dates:
        first_row = soup.select_one("tr")
        if first_row:
            cells = first_row.find_all(["td", "th"], recursive=False) or first_row.find_all(["td", "th"])
            for cell in cells[1:]:
                md = parse_md(cell.get_text(" ", strip=True))
                if md:
                    key = md_key(*md)
                    if key not in header_dates:
                        header_dates.append(key)
    counts = {}
    for row in soup.select("tr"):
        stime = extract_stime(row)
        if not stime:
            continue
        if stime not in TARGET_STIMES:
            continue
        bold_values = [
            int(span.get_text(strip=True))
            for span in row.select("span.font-weight-bold")
            if span.get_text(strip=True).isdigit()
        ]
        if len(bold_values) >= len(header_dates):
            for idx, md in enumerate(header_dates):
                counts[f"{md}_{stime}"] = bold_values[idx]
            continue

        cells = row.find_all(["td", "th"], recursive=False) or row.find_all(["td", "th"])
        if not cells:
            continue
        for idx, md in enumerate(header_dates):
            cell_index = idx + 1
            if cell_index >= len(cells):
                break
            cell = cells[cell_index]
            bold = cell.select_one("span.font-weight-bold")
            if bold and bold.get_text(strip=True).isdigit():
                counts[f"{md}_{stime}"] = int(bold.get_text(strip=True))
            else:
                cell_text = cell.get_text(" ", strip=True)
                m = re.search(r"(\d+)", cell_text)
                if m:
                    counts[f"{md}_{stime}"] = int(m.group(1))
    return counts, set(header_dates)


def normalize_stime(value):
    text = str(value or "").strip()
    text = text.translate(str.maketrans("０１２３４５６７８９：", "0123456789:"))
    m = re.search(r"(\d{1,2})\s*[:時]\s*00", text)
    if m:
        return f"{int(m.group(1)):02d}00"
    digits = re.sub(r"\D", "", text)
    if len(digits) >= 4:
        return digits[:4]
    return ""


def extract_stime(row):
    for inp in row.select('input[name="selectStime"], input[name*="Stime"], input[name*="stime"]'):
        stime = normalize_stime(inp.get("value", ""))
        if stime:
            return stime
    return normalize_stime(row.get_text(" ", strip=True))


def collect_counts(browser, target_dates, label):
    remaining = set(target_dates)
    counts = {}
    for week_index in range(browser.config.max_weeks):
        html = browser.wait_usedate_counts_ready(remaining)
        week_counts, week_dates = parse_usedate_counts(html)
        visible_required = remaining & week_dates
        missing_keys = [
            f"{md}_{stime}"
            for md in visible_required
            for stime in TARGET_STIMES
            if f"{md}_{stime}" not in week_counts
        ]
        if missing_keys:
            raise TimeoutError(
                f"{label}: {week_index + 1}週目の申込数が未取得 "
                f"({', '.join(missing_keys[:6])})"
            )
        counts.update(week_counts)
        remaining -= visible_required
        if not remaining:
            break
        prev_html = html
        prev_key = browser.get_usedate_key()
        if browser.next_week(prev_html, prev_key, remaining) is None:
            break
    return counts


def build_rows(dates, sarue_counts, hikari_counts, missing_label):
    rows = []
    for value in dates:
        md = parse_md(value)
        if not md:
            rows.append(["", "", "", ""])
            continue
        key = md_key(*md)
        row = [
            sarue_counts.get(f"{key}_1700", missing_label),
            sarue_counts.get(f"{key}_1900", missing_label),
            hikari_counts.get(f"{key}_1700", missing_label),
            hikari_counts.get(f"{key}_1900", missing_label),
        ]
        rows.append(row)
    return rows


def count_missing(dates, counts):
    missing = 0
    for value in dates:
        md = parse_md(value)
        if not md:
            continue
        key = md_key(*md)
        for stime in TARGET_STIMES:
            if f"{key}_{stime}" not in counts:
                missing += 1
    return missing


def normalize_mode(value):
    mode = str(value or "").strip().lower()
    if mode in {"evening", "night", "both"}:
        return mode
    return "both"

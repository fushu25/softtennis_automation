import os
import random
import time
from pathlib import Path

try:
    from googleapiclient.errors import HttpError
except Exception:  # pragma: no cover - handled when Google API libs are absent
    HttpError = None


RETRYABLE_API_STATUSES = {429, 500, 502, 503, 504}
DEFAULT_API_MAX_ATTEMPTS = 7
DEFAULT_API_BASE_WAIT_SEC = 2.0
DEFAULT_API_MAX_WAIT_SEC = 60.0


class SheetsApiRetryLimitError(RuntimeError):
    pass


def _env_number(name, default, cast):
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = cast(raw)
    except ValueError:
        return default
    return value if value > 0 else default


def _http_status(exc):
    if HttpError is not None and isinstance(exc, HttpError):
        return getattr(getattr(exc, "resp", None), "status", None)
    return None


def _is_retryable_google_api_error(exc):
    status = _http_status(exc)
    if status in RETRYABLE_API_STATUSES:
        return True
    text = str(exc).lower()
    retry_tokens = (
        "rate_limit_exceeded",
        "user_rate_limit_exceeded",
        "quota exceeded",
        "backend error",
        "internal error",
        "service unavailable",
    )
    return any(token in text for token in retry_tokens)


def _is_quota_error(exc):
    status = _http_status(exc)
    text = str(exc).lower()
    return status == 429 or "rate_limit_exceeded" in text or "quota exceeded" in text


def execute_google_request(request, operation="Google Sheets API"):
    max_attempts = _env_number(
        "LOTTERY_SHEETS_API_MAX_ATTEMPTS",
        DEFAULT_API_MAX_ATTEMPTS,
        int,
    )
    base_wait = _env_number(
        "LOTTERY_SHEETS_API_BASE_WAIT_SEC",
        DEFAULT_API_BASE_WAIT_SEC,
        float,
    )
    max_wait = _env_number(
        "LOTTERY_SHEETS_API_MAX_WAIT_SEC",
        DEFAULT_API_MAX_WAIT_SEC,
        float,
    )

    for attempt in range(1, max_attempts + 1):
        try:
            return request.execute()
        except Exception as exc:
            if not _is_retryable_google_api_error(exc):
                raise
            if attempt >= max_attempts:
                if _is_quota_error(exc):
                    raise SheetsApiRetryLimitError(
                        "Google Sheets APIの読み取り/書き込み制限に達しています。"
                        "1分ほど待ってから再実行してください。"
                        "同じサービスアカウントJSONを複数PCで同時に使うと、"
                        "制限を共有するため発生しやすくなります。"
                    ) from exc
                raise SheetsApiRetryLimitError(
                    f"{operation} が一時エラーの再試行上限に達しました。"
                    "時間を置いて再実行してください。"
                ) from exc

            wait_sec = min(max_wait, base_wait * (2 ** (attempt - 1)))
            wait_sec += random.uniform(0, min(1.0, base_wait))
            status = _http_status(exc)
            status_label = f"HTTP {status}" if status else type(exc).__name__
            print(
                f"⚠ {operation}: {status_label} のため "
                f"{wait_sec:.1f}秒待機して再試行します "
                f"({attempt}/{max_attempts})"
            )
            time.sleep(wait_sec)

    raise RuntimeError(f"{operation} failed unexpectedly")


def build_sheets_service(credentials_path, scopes):
    try:
        from google.oauth2.service_account import Credentials
        from googleapiclient.discovery import build
    except Exception as exc:
        raise RuntimeError(
            "Google Sheets APIが未インストールです。"
            "python -m pip install google-api-python-client google-auth"
        ) from exc
    cred_path = Path(credentials_path)
    if not cred_path.exists():
        raise RuntimeError(f"認証ファイルが見つかりません: {cred_path}")
    creds = Credentials.from_service_account_file(
        str(cred_path),
        scopes=scopes,
    )
    return build("sheets", "v4", credentials=creds)


class SheetsClient:
    SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]

    def __init__(self, config, output_header=None):
        self.config = config
        self.output_header = output_header
        self.service = self._build_service()
        self._progress_ready = False
        self._sheet_id_cache = None

    def _build_service(self):
        return build_sheets_service(self.config.sheets_credentials, self.SCOPES)

    def _get_output_id(self):
        return self.config.sheets_output_id or self.config.sheets_input_id

    @staticmethod
    def _range_to_title(range_name):
        title = range_name.rsplit("!", 1)[0]
        if title.startswith("'") and title.endswith("'"):
            return title[1:-1].replace("''", "'")
        return title

    def _sheet_exists(self, title):
        return self._get_sheet_id(title) is not None

    def _get_progress_title(self):
        title = self.config.progress_sheet_title
        # 一時シートは処理後に削除するため、同一ファイルの入出力タブは使えない。
        protected_ranges = [self.config.sheets_output_range]
        if self._get_output_id() == self.config.sheets_input_id:
            protected_ranges.append(self.config.sheets_input_range)
        if any(title.casefold() == self._range_to_title(r).casefold() for r in protected_ranges):
            raise ValueError(f"進捗シート「{title}」には、入力・結果シートと別の名前を指定してください。")
        return title

    def _get_progress_range(self, cells="A:Z"):
        title = self._get_progress_title().replace("'", "''")
        return f"'{title}'!{cells}"

    def _get_progress_spreadsheet_id(self):
        return self._get_output_id()

    def _get_sheet_id(self, title):
        spreadsheet_id = self._get_progress_spreadsheet_id()
        if self._sheet_id_cache is None:
            meta = execute_google_request(
                self.service.spreadsheets().get(
                    spreadsheetId=spreadsheet_id,
                    fields="sheets(properties(sheetId,title))",
                ),
                "Google Sheetsシート一覧取得",
            )
            self._sheet_id_cache = {}
            for sheet in meta.get("sheets", []):
                props = sheet.get("properties", {})
                sheet_title = props.get("title")
                if sheet_title:
                    self._sheet_id_cache[sheet_title] = props.get("sheetId")
        return self._sheet_id_cache.get(title)

    def _batch_update(self, requests):
        spreadsheet_id = self._get_progress_spreadsheet_id()
        result = execute_google_request(
            self.service.spreadsheets().batchUpdate(
                spreadsheetId=spreadsheet_id,
                body={"requests": requests},
            ),
            "Google Sheetsシート更新",
        )
        self._sheet_id_cache = None
        return result

    def ensure_sheet(self, title):
        if self._get_sheet_id(title) is not None:
            return
        self._batch_update([{"addSheet": {"properties": {"title": title}}}])

    def ensure_progress_sheet(self):
        self.ensure_sheet(self._get_progress_title())

    def read_values(self, spreadsheet_id, range_name):
        result = execute_google_request(
            self.service.spreadsheets().values().get(
                spreadsheetId=spreadsheet_id,
                range=range_name,
            ),
            f"Google Sheets読取 {range_name}",
        )
        return result.get("values", [])

    def append_values(self, spreadsheet_id, range_name, rows):
        if not rows:
            return
        body = {"values": rows}
        execute_google_request(
            self.service.spreadsheets().values().append(
                spreadsheetId=spreadsheet_id,
                range=range_name,
                valueInputOption="RAW",
                insertDataOption="INSERT_ROWS",
                body=body,
            ),
            f"Google Sheets追記 {range_name}",
        )

    def update_values(self, spreadsheet_id, range_name, rows):
        execute_google_request(
            self.service.spreadsheets().values().update(
                spreadsheetId=spreadsheet_id,
                range=range_name,
                valueInputOption="RAW",
                body={"values": rows},
            ),
            f"Google Sheets更新 {range_name}",
        )

    def read_input_rows(self):
        if not self.config.sheets_input_id:
            raise RuntimeError("sheets_input_id が未設定です。")
        return self.read_values(self.config.sheets_input_id, self.config.sheets_input_range)

    def load_output_rows(self):
        output_id = self._get_output_id()
        title = self._range_to_title(self.config.sheets_output_range)
        if not self._sheet_exists(title):
            return []
        rows = self.read_values(output_id, self.config.sheets_output_range)
        if self.output_header and rows and rows[0] == self.output_header:
            return rows[1:]
        return rows

    def ensure_output_header(self, header=None):
        header = header or self.output_header
        if not header:
            return
        output_id = self._get_output_id()
        title = self._range_to_title(self.config.sheets_output_range)
        self.ensure_sheet(title)
        rows = self.read_values(output_id, self.config.sheets_output_range)
        if rows:
            if rows[0] != header and header[:len(rows[0])] == rows[0]:
                self.update_values(output_id, self.config.sheets_output_range, [header])
            return
        self.append_values(output_id, self.config.sheets_output_range, [header])

    def append_output_rows(self, rows):
        output_id = self._get_output_id()
        self.append_values(output_id, self.config.sheets_output_range, rows)

    def replace_output_rows(self, rows, header):
        """結果範囲の値を一括更新する。先に消去せず、失敗時の空白化を防ぐ。"""
        output_id = self._get_output_id()
        range_name = self.config.sheets_output_range
        self.ensure_sheet(self._range_to_title(range_name))
        previous = self.read_values(output_id, range_name)
        width = len(header)
        values = [list(header)] + [
            list(row[:width]) + [""] * max(0, width - len(row)) for row in rows
        ]
        # 重複をまとめて短くなった分も、同じ更新リクエストで空にする。
        values += [[""] * width for _ in range(max(0, len(previous) - len(values)))]
        self.update_values(output_id, range_name, values)

    def ensure_progress_header(self, header):
        if self._progress_ready:
            return
        self.ensure_progress_sheet()
        spreadsheet_id = self._get_progress_spreadsheet_id()
        header_range = self._get_progress_range("A1:Z1")
        rows = self.read_values(spreadsheet_id, header_range)
        if not rows:
            self.append_values(spreadsheet_id, self._get_progress_range(), [header])
        elif rows[0] != header and header[:len(rows[0])] == rows[0]:
            self.update_values(spreadsheet_id, header_range, [header])
        self._progress_ready = True

    def load_progress_rows(self):
        spreadsheet_id = self._get_progress_spreadsheet_id()
        title = self._get_progress_title()
        if not self._sheet_exists(title):
            return []
        rows = self.read_values(spreadsheet_id, self._get_progress_range())
        if rows and rows[0] and rows[0][0] == "行番号":
            return rows[1:]
        return rows

    def append_progress_rows(self, rows, header=None):
        if not rows:
            return
        if header is None and self.output_header:
            header = ["行番号"] + list(self.output_header)
        if header:
            self.ensure_progress_header(header)
        self.append_values(self._get_progress_spreadsheet_id(), self._get_progress_range(), rows)

    def delete_progress_sheet(self):
        title = self._get_progress_title()
        sheet_id = self._get_sheet_id(title)
        if sheet_id is None:
            return
        self._batch_update([{"deleteSheet": {"sheetId": sheet_id}}])
        self._progress_ready = False


class SimpleSheetsClient:
    SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]

    def __init__(self, config):
        self.config = config
        self.service = build_sheets_service(self.config.sheets_credentials, self.SCOPES)

    def read_values(self, range_name):
        result = execute_google_request(
            self.service.spreadsheets().values().get(
                spreadsheetId=self.config.sheets_id,
                range=range_name,
            ),
            f"Google Sheets読取 {range_name}",
        )
        return result.get("values", [])

    def update_values(self, range_name, values):
        body = {"values": values}
        execute_google_request(
            self.service.spreadsheets().values().update(
                spreadsheetId=self.config.sheets_id,
                range=range_name,
                valueInputOption="RAW",
                body=body,
            ),
            f"Google Sheets更新 {range_name}",
        )

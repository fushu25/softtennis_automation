import json
import os
import re
import shutil
from pathlib import Path

from .constants import (
    CONFIG_DIR,
    CONFIG_PATH,
    SETTINGS_BACKUP_PATH,
    SETTINGS_DEFAULTS,
    SETTINGS_ENV_MAP,
)


_settings_recovery_notice = ""
RANGE_SETTING_KEYS = {"sheets_input_range", "sheets_output_range"}


try:
    from core.lottery_sheets import SheetsApiRetryLimitError, execute_google_request
except Exception:  # pragma: no cover - validate_settings reports missing Google API libs
    class SheetsApiRetryLimitError(RuntimeError):
        pass

    def execute_google_request(request, operation="Google Sheets API"):
        return request.execute()


def normalize_a1_range(value):
    raw = str(value or "").strip()
    if not raw:
        return raw
    sheet, separator, cells = raw.rpartition("!")
    return sheet + separator + (
        cells.replace("；", ":")
        .replace(";", ":")
        .replace("：", ":")
    )


def normalize_settings_values(settings):
    normalized = dict(settings or {})
    for key in RANGE_SETTING_KEYS:
        if key in normalized:
            normalized[key] = normalize_a1_range(normalized[key])
    mode = str(normalized.get("storage_mode", "") or "").strip().lower()
    if mode in {"sqlite", "sheets"}:
        normalized["storage_mode"] = mode
    # 保存済みの旧初期値も移行し、他ツールの出力先の自動切替を維持する。
    if normalized.get("sheets_output_range") == "抽選申し込み!A:E":
        normalized["sheets_output_range"] = "抽選申し込み!A:F"
    return normalized


def looks_like_a1_range(value):
    raw = normalize_a1_range(value)
    if not raw or "!" not in raw:
        return False
    sheet, cell_range = raw.rsplit("!", 1)
    if "!" in sheet and not re.fullmatch(r"'(?:[^']|'')+'", sheet):
        return False
    if not sheet.strip() or not cell_range.strip():
        return False
    # Reject the common malformed cases before Google returns a vague
    # "Unable to parse range" error.
    if any(ch in cell_range for ch in ";；："):
        return False
    return bool(re.match(r"^\$?[A-Za-z]{1,3}\$?\d*(?::\$?[A-Za-z]{1,3}\$?\d*)?$", cell_range))


def get_settings_recovery_notice():
    return _settings_recovery_notice


def _read_settings_file(path):
    with path.open(encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict):
        return data
    return None


def load_settings():
    global _settings_recovery_notice
    settings = SETTINGS_DEFAULTS.copy()
    failures = []
    for path in (CONFIG_PATH, SETTINGS_BACKUP_PATH):
        try:
            data = _read_settings_file(path)
        except FileNotFoundError:
            continue
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            data = None
        if not data:
            failures.append(path.name)
            continue
        settings.update(data)
        _settings_recovery_notice = (
            "バックアップ設定を読み込みました。設定内容を確認してください。"
            if path == SETTINGS_BACKUP_PATH else ""
        )
        return normalize_settings_values(settings)

    _settings_recovery_notice = (
        f"{'、'.join(failures)} を読み込めなかったため、初期値を使用します。"
        if failures else ""
    )
    return settings


def save_settings(overrides):
    settings = SETTINGS_DEFAULTS.copy()
    settings.update(overrides)
    settings = normalize_settings_values(settings)
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    tmp_path = CONFIG_PATH.with_suffix(".json.tmp")
    with tmp_path.open("w", encoding="utf-8") as f:
        json.dump(settings, f, ensure_ascii=False, indent=2)
    tmp_path.replace(CONFIG_PATH)
    try:
        shutil.copy2(CONFIG_PATH, SETTINGS_BACKUP_PATH)
    except OSError:
        pass


def apply_settings_env(settings):
    for key, env_name in SETTINGS_ENV_MAP.items():
        value = settings.get(key, "")
        if value is None or value == "":
            os.environ.pop(env_name, None)
            continue
        os.environ[env_name] = str(value)


def coerce_settings(settings):
    new_settings = {}
    for key, value in settings.items():
        raw = str(value).strip()
        if not raw:
            continue
        if key == "storage_mode":
            raw = raw.lower()
            if raw not in {"sqlite", "sheets"}:
                return {}, "保存モードは sqlite または sheets を指定してください。"
        if key in {"sheets_input_id", "sheets_output_id", "roster_sheet_id"}:
            raw = parse_sheet_id(raw)
        if key in RANGE_SETTING_KEYS:
            raw = normalize_a1_range(raw)
        if key == "max_retries_per_user":
            try:
                raw = int(raw)
            except ValueError:
                return {}, "最大再試行回数は数字で入力してください。"
            if raw < 1:
                return {}, "最大再試行回数は1以上で入力してください。"
        new_settings[key] = raw
    return new_settings, ""


def merge_settings(overrides):
    settings = SETTINGS_DEFAULTS.copy()
    if overrides:
        settings.update(overrides)
    return normalize_settings_values(settings)


def stringify_settings(settings):
    merged = merge_settings(settings)
    return {key: "" if value is None else str(value) for key, value in merged.items()}


def stringify_default_settings():
    return {key: "" if value is None else str(value) for key, value in SETTINGS_DEFAULTS.items()}


def parse_sheet_id(value):
    if not value:
        return value
    m = re.search(r"/spreadsheets/d/([a-zA-Z0-9-_]+)", value)
    if m:
        return m.group(1)
    return value.strip()


def validate_settings(settings):
    settings = normalize_settings_values(settings)
    storage_mode = str(settings.get("storage_mode", "sqlite") or "sqlite").lower()
    if storage_mode == "sqlite":
        from core.local_db import LocalDatabase

        db_path = str(settings.get("db_path", "") or "").strip() or str(SETTINGS_DEFAULTS["db_path"])
        try:
            db = LocalDatabase(db_path)
            info = db.check_integrity()
            if not info.get("ok"):
                return False, f"ローカルDBの整合性チェックに失敗しました: {info.get('status')}"
            return True, (
                f"ローカルDB: OK ({db.db_path})\n"
                f"登録アカウント数: {info['account_count']}件 / 月次計画数: {info['plan_count']}件"
            )
        except Exception as e:
            return False, f"ローカルDBの確認に失敗しました: {e}"

    errors = []
    infos = []

    cred = settings.get("sheets_credentials", "")
    if not cred:
        errors.append("サービスアカウントJSONが未設定です。")
    else:
        cred_path = Path(cred)
        if not cred_path.exists():
            errors.append(f"サービスアカウントJSONが見つかりません: {cred_path}")
        else:
            infos.append(f"認証ファイル: OK ({cred_path})")

    sheets_id = settings.get("sheets_input_id", "")
    output_id = settings.get("sheets_output_id", "")
    input_range = settings.get("sheets_input_range", "")
    output_range = settings.get("sheets_output_range", "")

    if not sheets_id:
        errors.append("入力シートIDが未設定です。")
    if not output_id:
        errors.append("出力シートIDが未設定です。")
    if not input_range:
        errors.append("入力範囲が未設定です。")
    if not output_range:
        errors.append("出力範囲が未設定です。")
    if input_range and not looks_like_a1_range(input_range):
        errors.append(f"入力範囲の形式が不正です: {input_range}")
    if output_range and not looks_like_a1_range(output_range):
        errors.append(f"出力範囲の形式が不正です: {output_range}")

    if errors:
        return False, "\n".join(errors)

    try:
        from google.oauth2.service_account import Credentials
        from googleapiclient.discovery import build
        from googleapiclient.errors import HttpError
    except Exception as e:
        return False, f"Google APIライブラリが不足しています: {e}"

    try:
        creds = Credentials.from_service_account_file(
            str(settings["sheets_credentials"]),
            scopes=["https://www.googleapis.com/auth/spreadsheets.readonly"],
        )
        service = build("sheets", "v4", credentials=creds)
        execute_google_request(
            service.spreadsheets().values().get(
                spreadsheetId=sheets_id,
                range=input_range,
            ),
            f"Google Sheets読取 {input_range}",
        )
        infos.append("入力シート: OK")
        execute_google_request(
            service.spreadsheets().get(
                spreadsheetId=output_id,
                fields="spreadsheetId",
            ),
            "Google Sheets出力シート確認",
        )
        infos.append(f"出力シートID: OK（出力範囲: {output_range}）")
    except SheetsApiRetryLimitError as e:
        return False, str(e)
    except HttpError as e:
        return False, f"Google Sheets APIエラー: {e}"
    except Exception as e:
        return False, f"設定チェック失敗: {e}"

    return True, "\n".join(infos)

"""固定名簿同期・紹介者別更新依頼・安全な自動反映・月次①（有効アカウント確認）。"""

import datetime
import json
import re
from pathlib import Path

from core.local_db import JST, default_target_ym, now_jst_iso
from core.lottery_sheets import build_sheets_service, execute_google_request

try:
    from googleapiclient.errors import HttpError
except Exception:  # pragma: no cover
    HttpError = None


DEFAULT_ROSTER_SHEET_ID = "1GZSXCS6TYkfvarsYJoHVhCnqmgbffmKGxTWelqh4pFI"
RENEWAL_WINDOW_DAYS = 14


class RosterPermissionError(PermissionError):
    """スプレッドシートへの書き込み権限不足。"""


class RosterWriteUncertainError(RuntimeError):
    """書き込みリクエスト後の成否が不明なエラー。"""


class RosterNotConfiguredError(ValueError):
    """固定名簿のタブ名・シート設定がまだ完了していない。"""


def today_jst():
    return datetime.datetime.now(JST).date()


def _to_halfwidth_ascii(text):
    trans = str.maketrans("０１２３４５６７８９／－", "0123456789/-")
    return str(text or "").translate(trans)


def parse_expiry_date(value):
    raw = _to_halfwidth_ascii(value).strip()
    if not raw:
        return None
    normalized = raw.replace("年", "/").replace("月", "/").replace("日", "")
    m = re.search(r"(\d{4})[/-](\d{1,2})[/-](\d{1,2})", normalized)
    if not m:
        return None
    try:
        return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def normalize_expiry_str(value):
    d = parse_expiry_date(value)
    if d is None:
        return str(value or "").strip()
    return f"{d.year:04d}/{d.month:02d}/{d.day:02d}"


def normalize_penalty_value(value):
    raw = str(value or "").strip()
    if raw in {"", "なし", "無し", "-", "ー", "−"}:
        return ""
    return raw


def is_penalty_blocking(penalty_value):
    raw = str(penalty_value or "").strip()
    if not raw:
        return False
    return ("一時停止" in raw) or ("無効" in raw) or ("無功" in raw) or ("ログイン不可" in raw)


def classify_renewal_status(expiry_date, *, today=None):
    ref_today = today or today_jst()
    parsed = parse_expiry_date(expiry_date)
    if parsed is None:
        return {
            "category": "unknown",
            "days_remaining": None,
            "parsed_date": None,
            "normalized_expiry": str(expiry_date or "").strip(),
            "label": "期限不明（要確認）",
        }
    days_left = (parsed - ref_today).days
    norm = f"{parsed.year:04d}/{parsed.month:02d}/{parsed.day:02d}"
    if days_left < 0:
        return {
            "category": "expired",
            "days_remaining": days_left,
            "parsed_date": parsed.isoformat(),
            "normalized_expiry": norm,
            "label": f"期限切れ（{abs(days_left)}日超過）",
        }
    if days_left <= RENEWAL_WINDOW_DAYS:
        day_label = "今日期限" if days_left == 0 else f"あと{days_left}日"
        return {
            "category": "due_soon",
            "days_remaining": days_left,
            "parsed_date": parsed.isoformat(),
            "normalized_expiry": norm,
            "label": day_label,
        }
    return {
        "category": "ok",
        "days_remaining": days_left,
        "parsed_date": parsed.isoformat(),
        "normalized_expiry": norm,
        "label": f"あと{days_left}日",
    }


def extract_spreadsheet_id(value):
    raw = str(value or "").strip()
    if not raw:
        return ""
    m = re.search(r"/spreadsheets/d/([a-zA-Z0-9-_]+)", raw)
    if m:
        return m.group(1)
    return raw


def _col_index_to_letter(idx):
    n = int(idx)
    letters = ""
    while n >= 0:
        letters = chr(ord("A") + (n % 26)) + letters
        n = n // 26 - 1
    return letters


def match_fixed_roster_headers(header_row):
    headers = [str(c or "").strip() for c in (header_row or [])]
    col_map = {}
    for idx, col in enumerate(headers):
        if not col:
            continue
        # 担当者列は新仕様で廃止・無視し、読み書き対象外にする。
        if col in {"担当", "担当者"}:
            continue
        low = col.lower()
        if col in {"名前", "氏名", "名義", "名義人"}:
            col_map.setdefault("owner_name", idx)
        elif col in {"会員番号", "ログイン番号", "利用者番号"} or low == "id":
            col_map.setdefault("user_id", idx)
        elif col in {"有効期限", "期限"}:
            col_map.setdefault("expiry_date", idx)
        elif col in {"ペナルティ", "ペナ"}:
            col_map.setdefault("penalty_status", idx)
        elif col in {"紹介者"}:
            col_map.setdefault("referrer", idx)

    missing = []
    if "user_id" not in col_map:
        missing.append("会員番号（またはログイン番号）")
    if "owner_name" not in col_map:
        missing.append("名前（または名義人）")
    if missing:
        raise ValueError(
            "固定名簿タブの1行目に必要な見出しが見つかりません: " + " / ".join(missing)
        )
    return col_map


class GoogleSheetsRosterGateway:
    """Google Sheets API を使って固定名簿を読み書きするゲートウェイ。"""

    READ_SCOPES = ["https://www.googleapis.com/auth/spreadsheets.readonly"]
    WRITE_SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]

    def __init__(self, credentials_path):
        self.credentials_path = str(credentials_path or "").strip()

    def _service(self, write=False):
        if not self.credentials_path or not Path(self.credentials_path).exists():
            raise FileNotFoundError(f"サービスアカウントJSONが見つかりません: {self.credentials_path}")
        scopes = self.WRITE_SCOPES if write else self.READ_SCOPES
        return build_sheets_service(self.credentials_path, scopes)

    def get_spreadsheet_meta(self, spreadsheet_id):
        svc = self._service(write=False)
        meta = execute_google_request(
            svc.spreadsheets().get(
                spreadsheetId=spreadsheet_id,
                fields="properties(title),sheets(properties(title,sheetId))",
            ),
            "固定名簿メタデータ取得",
        )
        return {
            "title": meta.get("properties", {}).get("title", ""),
            "tabs": [
                s.get("properties", {}).get("title", "")
                for s in meta.get("sheets", [])
                if s.get("properties", {}).get("title")
            ],
        }

    def read_sheet_values_and_formulas(self, spreadsheet_id, tab_name):
        svc = self._service(write=False)
        escaped = str(tab_name).replace("'", "''")
        rng = f"'{escaped}'!A:Z"
        values = execute_google_request(
            svc.spreadsheets().values().get(
                spreadsheetId=spreadsheet_id,
                range=rng,
                valueRenderOption="FORMATTED_VALUE",
            ),
            f"固定名簿読取 {tab_name}",
        ).get("values", [])
        formulas = execute_google_request(
            svc.spreadsheets().values().get(
                spreadsheetId=spreadsheet_id,
                range=rng,
                valueRenderOption="FORMULA",
            ),
            f"固定名簿数式確認 {tab_name}",
        ).get("values", [])
        return values, formulas

    def write_cell(self, spreadsheet_id, tab_name, a1_cell, value):
        svc = self._service(write=True)
        escaped = str(tab_name).replace("'", "''")
        rng = f"'{escaped}'!{a1_cell}"
        try:
            execute_google_request(
                svc.spreadsheets().values().update(
                    spreadsheetId=spreadsheet_id,
                    range=rng,
                    valueInputOption="RAW",
                    body={"values": [[str(value)]]},
                ),
                f"固定名簿書込 {rng}",
            )
        except Exception as exc:
            status = getattr(getattr(exc, "resp", None), "status", None) if HttpError else None
            msg = str(exc).lower()
            if status in {401, 403} or "permission" in msg or "insufficient" in msg:
                raise RosterPermissionError("Googleスプレッドシートへの編集権限がありません。") from exc
            if isinstance(exc, TimeoutError) or "timeout" in msg or "timed out" in msg:
                raise RosterWriteUncertainError(f"書き込み応答がタイムアウトしました: {exc}") from exc
            raise


def resolve_roster_target(db, settings, *, spreadsheet_id="", tab_name=""):
    sync_cfg = db.get_roster_sync_config()
    sid = (
        extract_spreadsheet_id(spreadsheet_id)
        or extract_spreadsheet_id(sync_cfg.get("spreadsheet_id"))
        or extract_spreadsheet_id((settings or {}).get("roster_sheet_id"))
        or DEFAULT_ROSTER_SHEET_ID
    )
    resolved_tab = (
        str(tab_name or "").strip()
        or str(sync_cfg.get("tab_name") or "").strip()
        or str((settings or {}).get("roster_tab_name") or "").strip()
    )
    return sid, resolved_tab


def inspect_fixed_roster_sheet(gateway, spreadsheet_id, tab_name=""):
    sid = extract_spreadsheet_id(spreadsheet_id) or DEFAULT_ROSTER_SHEET_ID
    meta = gateway.get_spreadsheet_meta(sid)
    tabs = meta.get("tabs", [])
    selected_tab = str(tab_name or "").strip()
    mapping = None
    header_error = ""
    if selected_tab:
        if selected_tab not in tabs:
            raise ValueError(f"指定したタブ「{selected_tab}」が見つかりません。")
        values, _ = gateway.read_sheet_values_and_formulas(sid, selected_tab)
        if values:
            try:
                mapping = match_fixed_roster_headers(values[0])
            except ValueError as exc:
                header_error = str(exc)
    return {
        "spreadsheet_id": sid,
        "spreadsheet_title": meta.get("title", ""),
        "tabs": tabs,
        "tab_name": selected_tab,
        "column_map": mapping,
        "header_error": header_error,
    }


def _load_baseline(account):
    raw = str((account or {}).get("roster_baseline_json") or "{}")
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _is_same_expiry(a, b):
    na = normalize_expiry_str(a)
    nb = normalize_expiry_str(b)
    return na == nb


def _is_same_penalty(a, b):
    return normalize_penalty_value(a) == normalize_penalty_value(b)


def sync_fixed_roster(
    db,
    gateway,
    *,
    settings=None,
    spreadsheet_id="",
    tab_name="",
    target_ym=None,
):
    sid, resolved_tab = resolve_roster_target(
        db,
        settings,
        spreadsheet_id=spreadsheet_id,
        tab_name=tab_name,
    )
    if not resolved_tab:
        raise RosterNotConfiguredError("固定名簿のタブ名が未設定です。最初に固定タブを選択してください。")

    try:
        meta = gateway.get_spreadsheet_meta(sid)
        tabs = meta.get("tabs", [])
        if resolved_tab not in tabs:
            raise ValueError(f"固定タブ「{resolved_tab}」がスプレッドシート内に見つかりません。")
        values, _ = gateway.read_sheet_values_and_formulas(sid, resolved_tab)
    except Exception as exc:
        db.save_roster_sync_config(last_error=str(exc))
        raise

    if not values:
        err = f"固定タブ「{resolved_tab}」が空です。前回のデータを保持します。"
        db.save_roster_sync_config(last_error=err)
        raise ValueError(err)

    try:
        col_map = match_fixed_roster_headers(values[0])
    except Exception as exc:
        db.save_roster_sync_config(last_error=str(exc))
        raise

    data_rows = values[1:]
    if not any(any(str(c or "").strip() for c in r) for r in data_rows):
        err = f"固定タブ「{resolved_tab}」にデータ行がありません。前回のデータを保持します。"
        db.save_roster_sync_config(last_error=err)
        raise ValueError(err)

    def _cell(row, key):
        idx = col_map.get(key)
        if idx is None or idx >= len(row):
            return ""
        return str(row[idx] if row[idx] is not None else "").strip()

    pending_wb = db.list_writeback_items(
        status=["pending", "conflict", "permission_denied", "uncertain", "failed"]
    )
    pending_fields_by_user = {}
    for item in pending_wb:
        pending_fields_by_user.setdefault(item["user_id"], set()).add(item["field_name"])

    existing_accounts = {a["user_id"]: a for a in db.list_accounts()}
    seen_rows = {}
    issues = []
    parsed_entries = []

    for row_num, row in enumerate(data_rows, start=2):
        if not any(str(c or "").strip() for c in row):
            continue
        uid = _cell(row, "user_id")
        owner_name = _cell(row, "owner_name")
        raw_expiry = _cell(row, "expiry_date")
        raw_penalty = _cell(row, "penalty_status")
        referrer = _cell(row, "referrer")

        if not uid:
            issues.append(
                {
                    "issue_type": "blank_id",
                    "row_number": row_num,
                    "user_id": "",
                    "owner_name": owner_name,
                    "detail": f"{row_num}行目: 会員番号が空欄のため要確認",
                }
            )
            continue

        if uid in seen_rows:
            issues.append(
                {
                    "issue_type": "duplicate_id",
                    "row_number": row_num,
                    "user_id": uid,
                    "owner_name": owner_name,
                    "detail": f"{row_num}行目: 会員番号 {uid} が {seen_rows[uid]}行目 と重複",
                }
            )
            continue

        seen_rows[uid] = row_num
        parsed_entries.append(
            {
                "row_number": row_num,
                "user_id": uid,
                "owner_name": owner_name,
                "raw_expiry": raw_expiry,
                "raw_penalty": raw_penalty,
                "referrer": referrer,
            }
        )

    if not parsed_entries:
        err = f"固定タブ「{resolved_tab}」から有効な会員番号を読み取れませんでした。前回のデータを保持します。"
        db.save_roster_sync_config(last_error=err)
        raise ValueError(err)

    added_ids = []
    updated_ids = []
    unchanged_count = 0

    for idx, entry in enumerate(parsed_entries, start=1):
        uid = entry["user_id"]
        owner_name = entry["owner_name"]
        raw_expiry = entry["raw_expiry"]
        raw_penalty = entry["raw_penalty"]
        norm_expiry = normalize_expiry_str(raw_expiry)
        norm_penalty = normalize_penalty_value(raw_penalty)
        referrer = entry["referrer"]

        prev = existing_accounts.get(uid)
        baseline_obj = {
            "raw_expiry": raw_expiry,
            "raw_penalty": raw_penalty,
            "expiry_date": norm_expiry,
            "penalty_status": norm_penalty,
        }
        baseline_json = json.dumps(baseline_obj, ensure_ascii=False)

        if prev is None:
            db.upsert_account(
                uid,
                owner_name=owner_name,
                active=1,
                reserve_for_night=0,
                penalty_status=norm_penalty,
                expiry_date=norm_expiry,
                referrer=referrer,
                in_roster=1,
                manual_excluded=0,
                sort_order=idx,
                roster_baseline_json=baseline_json,
            )
            added_ids.append(uid)
            continue

        prev_baseline = _load_baseline(prev)
        user_pending = pending_fields_by_user.get(uid, set())

        # サイトで直近確認済みの値（または書き戻し待ちの値）を古いシート値で上書きしない。
        resolved_expiry = prev.get("expiry_date", "")
        if "expiry_date" in user_pending:
            pass
        elif prev.get("last_expiry_state") == "ok" and resolved_expiry:
            old_base_exp = prev_baseline.get("raw_expiry", "")
            sheet_changed = bool(raw_expiry) and old_base_exp != raw_expiry
            parsed_sheet_exp = parse_expiry_date(raw_expiry)
            parsed_app_exp = parse_expiry_date(resolved_expiry)
            if (
                sheet_changed
                and parsed_sheet_exp is not None
                and (parsed_app_exp is None or parsed_sheet_exp > parsed_app_exp)
            ):
                resolved_expiry = norm_expiry
        else:
            resolved_expiry = norm_expiry

        resolved_penalty = prev.get("penalty_status", "")
        if "penalty_status" in user_pending:
            pass
        elif prev.get("last_penalty_state") == "ok":
            old_base_pen = prev_baseline.get("raw_penalty", "")
            if prev_baseline and old_base_pen != raw_penalty and norm_penalty:
                resolved_penalty = norm_penalty
        else:
            resolved_penalty = norm_penalty

        changed = (
            prev.get("owner_name", "") != owner_name
            or prev.get("referrer", "") != referrer
            or prev.get("expiry_date", "") != resolved_expiry
            or prev.get("penalty_status", "") != resolved_penalty
            or int(prev.get("in_roster", 1) or 0) != 1
        )
        db.upsert_account(
            uid,
            owner_name=owner_name,
            password=prev.get("password", ""),
            active=prev.get("active", 1),
            reserve_for_night=prev.get("reserve_for_night", 0),
            penalty_status=resolved_penalty,
            expiry_date=resolved_expiry,
            notes=prev.get("notes", ""),
            sort_order=idx,
            last_checked_at=prev.get("last_checked_at", ""),
            referrer=referrer,
            in_roster=1,
            manual_excluded=prev.get("manual_excluded", 0),
            roster_baseline_json=baseline_json,
        )
        if changed:
            updated_ids.append(uid)
        else:
            unchanged_count += 1

    # 名簿から消えた既存アカウントは削除せず in_roster=0 にして過去履歴と割り振りを保持する。
    removed_ids = []
    for uid, prev in existing_accounts.items():
        if int(prev.get("in_roster", 1) or 0) == 1 and uid not in seen_rows:
            db.upsert_account(
                uid,
                owner_name=prev.get("owner_name", ""),
                password=prev.get("password", ""),
                active=prev.get("active", 1),
                reserve_for_night=prev.get("reserve_for_night", 0),
                penalty_status=prev.get("penalty_status", ""),
                expiry_date=prev.get("expiry_date", ""),
                notes=prev.get("notes", ""),
                sort_order=prev.get("sort_order", 0),
                last_checked_at=prev.get("last_checked_at", ""),
                referrer=prev.get("referrer", ""),
                in_roster=0,
                manual_excluded=prev.get("manual_excluded", 0),
            )
            removed_ids.append(uid)
            issues.append(
                {
                    "issue_type": "removed_from_roster",
                    "row_number": 0,
                    "user_id": uid,
                    "owner_name": prev.get("owner_name", ""),
                    "detail": f"{prev.get('owner_name') or uid} ({uid}): 今回の名簿から外れました（新規割り振り対象外・過去履歴は保持）",
                }
            )

    affected_allocations = db.count_pending_allocations_for_users(removed_ids)
    db.replace_roster_issues(issues)

    ym = str(target_ym or "").strip() or default_target_ym()
    db.ensure_monthly_checks(ym)

    now = now_jst_iso()
    diff_summary = {
        "added": len(added_ids),
        "added_ids": added_ids,
        "updated": len(updated_ids),
        "removed": len(removed_ids),
        "removed_ids": removed_ids,
        "unchanged": unchanged_count,
        "total_loaded": len(parsed_entries),
        "duplicates": sum(1 for i in issues if i["issue_type"] == "duplicate_id"),
        "blank_ids": sum(1 for i in issues if i["issue_type"] == "blank_id"),
        "affected_allocations": affected_allocations,
    }
    db.save_roster_sync_config(
        spreadsheet_id=sid,
        spreadsheet_title=meta.get("title", ""),
        tab_name=resolved_tab,
        column_map_json=json.dumps(col_map, ensure_ascii=False),
        last_loaded_at=now,
        last_diff_json=json.dumps(diff_summary, ensure_ascii=False),
        last_error="",
    )
    return {
        "ok": True,
        "spreadsheet_id": sid,
        "spreadsheet_title": meta.get("title", ""),
        "tab_name": resolved_tab,
        "last_loaded_at": now,
        "diff": diff_summary,
        "issues": db.list_roster_issues(),
    }


def evaluate_check_state(
    *,
    login_state,
    expiry_state,
    expiry_value,
    penalty_state,
    penalty_value,
    error_detail="",
    manual_excluded=False,
    today=None,
):
    if manual_excluded:
        return "excluded", "手動で対象外に設定"

    if login_state == "unverified":
        return "unverified", "今月は未確認"

    if login_state == "login_failed":
        detail = str(error_detail or "").strip()
        return "excluded", f"ログイン不可 ({detail})" if detail else "ログイン不可"

    if login_state == "error":
        detail = str(error_detail or "").strip()
        return "needs_review", detail or "サイト確認に失敗（再確認が必要）"

    # ログイン成功後: 項目別状態と停止/期限を判定
    pen_str = str(penalty_value or "").strip()
    exp_str = str(expiry_value or "").strip()

    if penalty_state == "ok" and is_penalty_blocking(pen_str):
        if expiry_state != "ok":
            return "excluded", f"{pen_str}（有効期限の再確認が必要）"
        return "excluded", pen_str

    if expiry_state == "ok":
        exp_parsed = parse_expiry_date(exp_str)
        if exp_parsed is None:
            return "needs_review", f"有効期限の形式を確認できません ({exp_str or '空欄'})"
        ref = today or today_jst()
        if exp_parsed < ref:
            return "excluded", f"期限切れ ({normalize_expiry_str(exp_str)})"
    else:
        detail = str(error_detail or "").strip()
        return "needs_review", detail or "有効期限を取得できませんでした（再確認が必要）"

    if penalty_state != "ok":
        detail = str(error_detail or "").strip()
        return "needs_review", detail or "ペナルティ状態を確認できませんでした（再確認が必要）"

    return "available", "利用可能"


def record_site_verification(
    db,
    user_id,
    *,
    target_ym=None,
    login_state="ok",
    expiry_state="unverified",
    expiry_value="",
    penalty_state="unverified",
    penalty_value="",
    error_detail="",
    checked_at=None,
    today=None,
):
    """サイト確認結果を DB へ保存し、変更成功項目だけを名簿書き戻しキューへ積む。"""
    uid = str(user_id).strip()
    if not uid:
        return None
    ym = str(target_ym or "").strip() or default_target_ym()
    now = checked_at or now_jst_iso()
    acc = db.get_account(uid) or {
        "user_id": uid,
        "owner_name": "",
        "password": "",
        "active": 1,
        "reserve_for_night": 0,
        "penalty_status": "",
        "expiry_date": "",
        "notes": "",
        "referrer": "",
        "in_roster": 1,
        "manual_excluded": 0,
        "roster_baseline_json": "{}",
    }
    baseline = _load_baseline(acc)
    sheet_raw_expiry = baseline.get("raw_expiry", acc.get("expiry_date", ""))
    sheet_raw_penalty = baseline.get("raw_penalty", acc.get("penalty_status", ""))

    new_expiry = acc.get("expiry_date", "")
    new_penalty = acc.get("penalty_status", "")
    queued_items = []

    if login_state == "ok":
        if expiry_state == "ok":
            norm_exp = normalize_expiry_str(expiry_value)
            new_expiry = norm_exp
            if not _is_same_expiry(norm_exp, sheet_raw_expiry):
                queued_items.append(
                    db.enqueue_writeback(
                        uid,
                        "expiry_date",
                        sheet_raw_expiry,
                        norm_exp,
                        source_checked_at=now,
                    )
                )
        if penalty_state == "ok":
            norm_pen = normalize_penalty_value(penalty_value)
            new_penalty = norm_pen
            if not _is_same_penalty(norm_pen, sheet_raw_penalty):
                target_sheet_pen = norm_pen if norm_pen else "なし"
                queued_items.append(
                    db.enqueue_writeback(
                        uid,
                        "penalty_status",
                        sheet_raw_penalty,
                        target_sheet_pen,
                        source_checked_at=now,
                    )
                )

    manual_excluded = bool(acc.get("manual_excluded", 0))
    existing_mc = db.get_monthly_check(ym, uid)
    if existing_mc is not None:
        manual_excluded = bool(existing_mc.get("manual_excluded", 0))

    check_state, reason = evaluate_check_state(
        login_state=login_state,
        expiry_state=expiry_state,
        expiry_value=new_expiry if expiry_state == "ok" else "",
        penalty_state=penalty_state,
        penalty_value=new_penalty if penalty_state == "ok" else "",
        error_detail=error_detail,
        manual_excluded=manual_excluded,
        today=today,
    )

    # 紹介者への更新依頼が完了したか確認（新しい有効期限が依頼時より延長されていれば完了）
    if login_state == "ok" and expiry_state == "ok":
        new_parsed = parse_expiry_date(new_expiry)
        if new_parsed is not None:
            for req in db.list_renewal_requests(user_id=uid):
                if req.get("status") != "requested":
                    continue
                old_parsed = parse_expiry_date(req.get("target_expiry_date"))
                if old_parsed is not None and new_parsed > old_parsed:
                    db.complete_renewal_request(uid, req["target_expiry_date"], new_expiry)

    db.upsert_account(
        uid,
        owner_name=acc.get("owner_name", ""),
        password=acc.get("password", ""),
        active=acc.get("active", 1),
        reserve_for_night=acc.get("reserve_for_night", 0),
        penalty_status=new_penalty,
        expiry_date=new_expiry,
        notes=acc.get("notes", ""),
        sort_order=acc.get("sort_order"),
        last_checked_at=now,
        referrer=acc.get("referrer", ""),
        in_roster=acc.get("in_roster", 1),
        manual_excluded=int(manual_excluded),
        last_expiry_state=expiry_state,
        last_penalty_state=penalty_state,
        last_login_state=login_state,
        last_check_error=error_detail,
    )

    plan_row = next((p for p in db.list_plans() if p.get("target_ym") == ym), None)
    if plan_row and str(plan_row.get("month_closed_at") or "").strip():
        mc = db.get_monthly_check(ym, uid)
    else:
        mc = db.upsert_monthly_check(
            ym,
            uid,
            check_state=check_state,
            reason=reason,
            expiry_date=new_expiry,
            expiry_state=expiry_state,
            penalty_status=new_penalty,
            penalty_state=penalty_state,
            login_state=login_state,
            error_detail=error_detail,
            manual_excluded=int(manual_excluded),
            checked_at=now,
        )
    return {
        "monthly_check": mc,
        "queued_writebacks": queued_items,
    }


def _values_match_for_field(field_name, current_cell, expected_val):
    cur = str(current_cell or "").strip()
    exp = str(expected_val or "").strip()
    if field_name == "expiry_date":
        if cur == exp:
            return True
        p_cur = parse_expiry_date(cur)
        p_exp = parse_expiry_date(exp)
        return p_cur is not None and p_exp is not None and p_cur == p_exp
    if field_name == "penalty_status":
        return normalize_penalty_value(cur) == normalize_penalty_value(exp)
    return cur == exp


def flush_writeback_queue(db, gateway, *, item_ids=None):
    """未反映項目だけを固定名簿へ安全に書き戻す。書き込み直前に行・見出し・式・変更前値を照合する。"""
    cfg = db.get_roster_sync_config()
    sid = extract_spreadsheet_id(cfg.get("spreadsheet_id"))
    tab_name = str(cfg.get("tab_name") or "").strip()

    target_statuses = ["pending", "permission_denied", "uncertain", "failed"]
    if item_ids is not None:
        id_set = {int(i) for i in item_ids}
        candidates = [
            item
            for item in db.list_writeback_items(include_superseded=False)
            if item["id"] in id_set and item["status"] not in {"synced", "superseded"}
        ]
    else:
        candidates = db.list_writeback_items(status=target_statuses)

    # 古い順に処理
    candidates = sorted(candidates, key=lambda x: x["id"])
    summary = {
        "ok": True,
        "processed": 0,
        "synced": 0,
        "conflict": 0,
        "permission_denied": 0,
        "uncertain": 0,
        "failed": 0,
        "message": "",
    }
    if not candidates:
        summary["message"] = "反映待ちの項目はありません。"
        return summary

    if not sid or not tab_name:
        for item in candidates:
            db.update_writeback_item(
                item["id"],
                status="failed",
                detail="固定名簿の参照先が未設定のため反映できません。",
                attempted_at=now_jst_iso(),
            )
            summary["processed"] += 1
            summary["failed"] += 1
        summary["ok"] = False
        summary["message"] = "固定名簿の参照先が未設定です。"
        return summary

    try:
        values, formulas = gateway.read_sheet_values_and_formulas(sid, tab_name)
    except Exception as exc:
        now = now_jst_iso()
        for item in candidates:
            db.update_writeback_item(
                item["id"],
                status="failed",
                detail=f"書き込み前の名簿再読込に失敗: {exc}",
                attempted_at=now,
            )
            summary["processed"] += 1
            summary["failed"] += 1
        summary["ok"] = False
        summary["message"] = f"名簿の再読込に失敗しました: {exc}"
        return summary

    if not values:
        now = now_jst_iso()
        for item in candidates:
            db.update_writeback_item(
                item["id"],
                status="conflict",
                detail="固定名簿が空のため書き込みを保留しました。",
                attempted_at=now,
            )
            summary["processed"] += 1
            summary["conflict"] += 1
        return summary

    try:
        col_map = match_fixed_roster_headers(values[0])
    except Exception as exc:
        now = now_jst_iso()
        for item in candidates:
            db.update_writeback_item(
                item["id"],
                status="conflict",
                detail=f"見出し照合エラー: {exc}",
                attempted_at=now,
            )
            summary["processed"] += 1
            summary["conflict"] += 1
        return summary

    uid_col = col_map["user_id"]
    rows_by_uid = {}
    for row_idx, row in enumerate(values[1:], start=2):
        uid_val = str(row[uid_col] if uid_col < len(row) else "").strip()
        if not uid_val:
            continue
        f_row = formulas[row_idx - 1] if (row_idx - 1) < len(formulas) else []
        rows_by_uid.setdefault(uid_val, []).append((row_idx, row, f_row))

    permission_blocked = False
    for item in candidates:
        summary["processed"] += 1
        now = now_jst_iso()
        uid = item["user_id"]
        field_name = item["field_name"]
        col_idx = col_map.get(field_name)

        if col_idx is None:
            db.update_writeback_item(
                item["id"],
                status="conflict",
                detail=f"名簿に「{field_name}」列の見出しがありません。",
                attempted_at=now,
            )
            summary["conflict"] += 1
            continue

        matches = rows_by_uid.get(uid, [])
        if not matches:
            db.update_writeback_item(
                item["id"],
                status="conflict",
                detail=f"会員番号 {uid} が固定名簿に見つからないため上書きを保留しました。",
                attempted_at=now,
            )
            summary["conflict"] += 1
            continue
        if len(matches) > 1:
            db.update_writeback_item(
                item["id"],
                status="conflict",
                detail=f"会員番号 {uid} が名簿内で重複しているため上書きを保留しました。",
                attempted_at=now,
            )
            summary["conflict"] += 1
            continue

        row_num, val_row, form_row = matches[0]
        a1_cell = f"{_col_index_to_letter(col_idx)}{row_num}"
        current_val = str(val_row[col_idx] if col_idx < len(val_row) else "").strip()
        raw_formula = str(form_row[col_idx] if col_idx < len(form_row) else "").strip()

        # すでに目標の値が入っている場合は再送せず反映済みにする（書込結果不明後の再試行もここで回収）
        if _values_match_for_field(field_name, current_val, item["new_value"]):
            db.update_writeback_item(
                item["id"],
                status="synced",
                detail="名簿の値が最新確認結果と一致（反映済み）",
                target_cell=a1_cell,
                attempted_at=now,
                synced_at=now,
            )
            _update_account_baseline_field(db, uid, field_name, current_val, item["new_value"])
            summary["synced"] += 1
            continue

        if raw_formula.startswith("="):
            db.update_writeback_item(
                item["id"],
                status="conflict",
                detail=f"{a1_cell} に数式が入力されているため上書きを保留しました。",
                target_cell=a1_cell,
                attempted_at=now,
            )
            summary["conflict"] += 1
            continue

        if not _values_match_for_field(field_name, current_val, item["old_sheet_value"]):
            db.update_writeback_item(
                item["id"],
                status="conflict",
                detail=(
                    f"{a1_cell} の値が読込時と異なるため上書きを保留しました"
                    f"（読込時: {item['old_sheet_value'] or '空欄'} / 現在: {current_val or '空欄'}）"
                ),
                target_cell=a1_cell,
                attempted_at=now,
            )
            summary["conflict"] += 1
            continue

        if permission_blocked:
            db.update_writeback_item(
                item["id"],
                status="permission_denied",
                detail="読み込み成功・反映待ち（編集権限不足）",
                target_cell=a1_cell,
                attempted_at=now,
            )
            summary["permission_denied"] += 1
            continue

        try:
            gateway.write_cell(sid, tab_name, a1_cell, item["new_value"])
            db.update_writeback_item(
                item["id"],
                status="synced",
                detail=f"{a1_cell} へ自動反映しました",
                target_cell=a1_cell,
                attempted_at=now,
                synced_at=now,
            )
            _update_account_baseline_field(db, uid, field_name, item["new_value"], item["new_value"])
            summary["synced"] += 1
        except RosterPermissionError:
            permission_blocked = True
            db.update_writeback_item(
                item["id"],
                status="permission_denied",
                detail="読み込み成功・反映待ち（編集権限不足）",
                target_cell=a1_cell,
                attempted_at=now,
            )
            summary["permission_denied"] += 1
        except RosterWriteUncertainError as exc:
            db.update_writeback_item(
                item["id"],
                status="uncertain",
                detail=f"書込結果不明のため次回再読込して照合します（{exc}）",
                target_cell=a1_cell,
                attempted_at=now,
            )
            summary["uncertain"] += 1
        except Exception as exc:
            db.update_writeback_item(
                item["id"],
                status="failed",
                detail=f"書き込み失敗: {exc}",
                target_cell=a1_cell,
                attempted_at=now,
            )
            summary["failed"] += 1

    return summary


def _update_account_baseline_field(db, user_id, field_name, raw_value, normalized_value):
    acc = db.get_account(user_id)
    if not acc:
        return
    baseline = _load_baseline(acc)
    if field_name == "expiry_date":
        baseline["raw_expiry"] = str(raw_value or "")
        baseline["expiry_date"] = str(normalized_value or "")
    elif field_name == "penalty_status":
        baseline["raw_penalty"] = str(raw_value or "")
        baseline["penalty_status"] = normalize_penalty_value(normalized_value)
    db.upsert_account(
        user_id,
        owner_name=acc.get("owner_name", ""),
        password=acc.get("password", ""),
        active=acc.get("active", 1),
        reserve_for_night=acc.get("reserve_for_night", 0),
        penalty_status=acc.get("penalty_status", ""),
        expiry_date=acc.get("expiry_date", ""),
        notes=acc.get("notes", ""),
        sort_order=acc.get("sort_order"),
        last_checked_at=acc.get("last_checked_at", ""),
        referrer=acc.get("referrer", ""),
        in_roster=acc.get("in_roster", 1),
        manual_excluded=acc.get("manual_excluded", 0),
        roster_baseline_json=json.dumps(baseline, ensure_ascii=False),
    )


def get_renewal_dashboard(db, *, today=None):
    ref_today = today or today_jst()
    accounts = db.list_accounts(in_roster_only=True)
    all_requests = db.list_renewal_requests()
    req_by_key = {(r["user_id"], r["target_expiry_date"]): r for r in all_requests}

    due_soon_items = []
    expired_items = []
    unknown_items = []
    referrer_groups_map = {}

    for acc in accounts:
        cls = classify_renewal_status(acc.get("expiry_date", ""), today=ref_today)
        cat = cls["category"]
        referrer = str(acc.get("referrer") or "").strip()
        group_name = referrer or "紹介者未登録"
        penalty = str(acc.get("penalty_status") or "").strip()
        suspended = is_penalty_blocking(penalty)

        if cat == "unknown":
            unknown_items.append(
                {
                    "user_id": acc["user_id"],
                    "owner_name": acc.get("owner_name", ""),
                    "referrer": referrer,
                    "group_name": group_name,
                    "expiry_date": acc.get("expiry_date", ""),
                    "days_remaining": None,
                    "category": "unknown",
                    "category_label": cls["label"],
                    "penalty_status": penalty,
                    "is_suspended": suspended,
                    "last_checked_at": acc.get("last_checked_at", ""),
                    "request_status": "none",
                }
            )
            continue

        if cat not in {"due_soon", "expired"}:
            continue

        norm_exp = cls["normalized_expiry"]
        req = req_by_key.get((acc["user_id"], norm_exp))
        req_status = req.get("status", "unrequested") if req else "unrequested"
        entry = {
            "user_id": acc["user_id"],
            "owner_name": acc.get("owner_name", ""),
            "referrer": referrer,
            "group_name": group_name,
            "expiry_date": norm_exp,
            "days_remaining": cls["days_remaining"],
            "category": cat,
            "category_label": cls["label"],
            "penalty_status": penalty,
            "is_suspended": suspended,
            "last_checked_at": acc.get("last_checked_at", ""),
            "request_status": req_status,
            "requested_at": req.get("requested_at", "") if req else "",
            "note": req.get("note", "") if req else "",
        }
        if cat == "due_soon":
            due_soon_items.append(entry)
        else:
            expired_items.append(entry)

        grp = referrer_groups_map.setdefault(
            group_name,
            {
                "referrer_name": group_name,
                "is_unregistered": not bool(referrer),
                "members": [],
            },
        )
        grp["members"].append(entry)

    # 同姓同名の紹介者や同姓同名の名義がいる場合に注意フラグを出す
    name_counts = {}
    for acc in accounts:
        nm = str(acc.get("owner_name") or "").strip()
        if nm:
            name_counts[nm] = name_counts.get(nm, 0) + 1

    groups = []
    for grp_name, grp in referrer_groups_map.items():
        grp["members"].sort(
            key=lambda m: (
                0 if m["request_status"] != "requested" else 1,
                m["days_remaining"] if m["days_remaining"] is not None else 9999,
                m["user_id"],
            )
        )
        for m in grp["members"]:
            m["duplicate_owner_name_caution"] = name_counts.get(m["owner_name"], 0) > 1
        grp["unrequested_count"] = sum(1 for m in grp["members"] if m["request_status"] != "requested")
        grp["requested_count"] = sum(1 for m in grp["members"] if m["request_status"] == "requested")
        groups.append(grp)

    groups.sort(
        key=lambda g: (
            1 if g["is_unregistered"] else 0,
            0 if g["unrequested_count"] > 0 else 1,
            g["referrer_name"],
        )
    )
    completed_recent = [r for r in all_requests if r.get("status") == "completed"][:20]

    return {
        "today": ref_today.isoformat(),
        "counts": {
            "due_soon": len(due_soon_items),
            "expired": len(expired_items),
            "unknown": len(unknown_items),
            "requested": sum(
                1
                for item in (due_soon_items + expired_items)
                if item["request_status"] == "requested"
            ),
            "unrequested": sum(
                1
                for item in (due_soon_items + expired_items)
                if item["request_status"] != "requested"
            ),
            "completed": len([r for r in all_requests if r.get("status") == "completed"]),
        },
        "groups": groups,
        "unknown_items": unknown_items,
        "completed_recent": completed_recent,
    }


def mark_renewal_requested(db, user_id, target_expiry_date, note=""):
    acc = db.get_account(user_id)
    if not acc:
        raise ValueError(f"アカウントが見つかりません: {user_id}")
    norm_exp = normalize_expiry_str(target_expiry_date or acc.get("expiry_date", ""))
    if not norm_exp:
        raise ValueError("有効期限が不明なアカウントは依頼対象期限を記録できません。")
    return db.upsert_renewal_request(
        user_id,
        norm_exp,
        referrer_snapshot=acc.get("referrer", ""),
        status="requested",
        note=note,
    )


def cancel_renewal_request(db, user_id, target_expiry_date):
    norm_exp = normalize_expiry_str(target_expiry_date)
    db.cancel_renewal_request(user_id, norm_exp)


def set_monthly_account_flags(
    db,
    target_ym,
    user_id,
    *,
    reserve_for_night=None,
    manual_excluded=None,
    today=None,
):
    ym = str(target_ym or "").strip() or default_target_ym()
    plan = db.get_or_create_plan(ym)
    if str(plan.get("month_closed_at") or "").strip():
        raise ValueError(f"{ym} は月次締め完了済みのため変更できません。")
    uid = str(user_id).strip()
    db.ensure_monthly_checks(ym)
    mc = db.get_monthly_check(ym, uid)
    acc = db.get_account(uid)
    if not acc or not mc:
        raise ValueError(f"アカウントが見つかりません: {uid}")

    new_reserve = int(bool(reserve_for_night)) if reserve_for_night is not None else int(mc["reserve_for_night"])
    new_manual_excl = int(bool(manual_excluded)) if manual_excluded is not None else int(mc["manual_excluded"])

    check_state, reason = evaluate_check_state(
        login_state=mc.get("login_state", "unverified"),
        expiry_state=mc.get("expiry_state", "unverified"),
        expiry_value=mc.get("expiry_date", ""),
        penalty_state=mc.get("penalty_state", "unverified"),
        penalty_value=mc.get("penalty_status", ""),
        error_detail=mc.get("error_detail", ""),
        manual_excluded=bool(new_manual_excl),
        today=today,
    )

    updated_mc = db.upsert_monthly_check(
        ym,
        uid,
        reserve_for_night=new_reserve,
        manual_excluded=new_manual_excl,
        check_state=check_state,
        reason=reason,
    )

    # ②/③ でも同じ温存対象を参照できるよう、アカウント台帳と計画温存枠を同期する。
    db.upsert_account(
        uid,
        owner_name=acc.get("owner_name", ""),
        password=acc.get("password", ""),
        active=0 if new_manual_excl else 1,
        reserve_for_night=new_reserve,
        penalty_status=acc.get("penalty_status", ""),
        expiry_date=acc.get("expiry_date", ""),
        notes=acc.get("notes", ""),
        sort_order=acc.get("sort_order"),
        last_checked_at=acc.get("last_checked_at", ""),
        manual_excluded=new_manual_excl,
    )

    state = get_monthly_step1_state(db, ym, today=today)
    db.update_plan(ym, night_reserve_accounts=state["counts"]["reserved_night_accounts"])
    return updated_mc


def get_writeback_summary(db):
    items = db.list_writeback_items(include_superseded=False)
    counts = {
        "total": len(items),
        "synced": 0,
        "pending": 0,
        "conflict": 0,
        "permission_denied": 0,
        "uncertain": 0,
        "failed": 0,
        "unresolved": 0,
    }
    for item in items:
        st = item.get("status", "")
        if st in counts:
            counts[st] += 1
        if st != "synced":
            counts["unresolved"] += 1
    return counts, items


def get_monthly_step1_state(db, target_ym=None, *, today=None):
    ym = str(target_ym or "").strip() or default_target_ym()
    plan = db.get_or_create_plan(ym)
    db.ensure_monthly_checks(ym)
    rows = db.list_monthly_checks(ym)
    ref_today = today or today_jst()

    enriched = []
    available_count = 0
    excluded_count = 0
    needs_review_count = 0
    unverified_count = 0
    reserved_night_accounts = 0

    for row in rows:
        manual_excl = bool(row.get("manual_excluded", 0))
        login_st = row.get("login_state", "unverified")
        exp_st = row.get("expiry_state", "unverified")
        pen_st = row.get("penalty_state", "unverified")
        exp_val = row.get("expiry_date") if login_st != "unverified" else ""
        pen_val = row.get("penalty_status") if login_st != "unverified" else ""

        computed_state, computed_reason = evaluate_check_state(
            login_state=login_st,
            expiry_state=exp_st,
            expiry_value=exp_val,
            penalty_state=pen_st,
            penalty_value=pen_val,
            error_detail=row.get("error_detail", ""),
            manual_excluded=manual_excl,
            today=ref_today,
        )

        # 未確認行の参照期限は前月の最新確認値を表示し、今回確認値と混同しないように区別する。
        is_reserved = bool(row.get("reserve_for_night", 0))
        if computed_state == "available":
            available_count += 1
            if is_reserved:
                reserved_night_accounts += 1
        elif computed_state == "excluded":
            excluded_count += 1
        elif computed_state == "needs_review":
            needs_review_count += 1
        else:
            unverified_count += 1

        exp_info = classify_renewal_status(
            exp_val or row.get("current_account_expiry", ""),
            today=ref_today,
        )
        enriched.append(
            {
                **row,
                "check_state": computed_state,
                "reason": computed_reason,
                "display_expiry": exp_val or row.get("current_account_expiry", ""),
                "expiry_is_previous": not bool(exp_val) and bool(row.get("current_account_expiry")),
                "display_penalty": pen_val if pen_st == "ok" else row.get("current_account_penalty", ""),
                "penalty_is_previous": pen_st != "ok" and bool(row.get("current_account_penalty")),
                "days_remaining": exp_info["days_remaining"],
                "renewal_category": exp_info["category"],
            }
        )

    priority = {"needs_review": 0, "unverified": 1, "excluded": 2, "available": 3}
    enriched.sort(
        key=lambda r: (
            priority.get(r["check_state"], 9),
            r.get("sort_order", 0),
            r.get("user_id", ""),
        )
    )

    total_roster = len(enriched)
    checked_count = available_count + excluded_count
    pending_recheck_count = unverified_count + needs_review_count
    is_provisional = pending_recheck_count > 0 or total_roster == 0

    total_votes = available_count * 2
    night_reserved_votes = reserved_night_accounts * 2
    evening_votes = max(0, (available_count - reserved_night_accounts) * 2)

    wb_counts, _ = get_writeback_summary(db)
    sync_cfg = db.get_roster_sync_config()

    if total_roster == 0:
        stage = "no_roster"
        stage_label = "名簿未読込"
        next_action = {
            "action": "open_accounts",
            "label": "アカウント管理で名簿を読み込む",
            "hint": "まず固定名簿スプレッドシートを読み込んでください。",
        }
    elif checked_count == 0 and needs_review_count == 0:
        stage = "not_started"
        stage_label = "今月は未着手"
        next_action = {
            "action": "verify_all",
            "label": f"全員の状況を確認（{total_roster}人）",
            "hint": f"0 / {total_roster}人を確認済み。サイトから最新の期限と停止状況を取得します。",
        }
    elif pending_recheck_count > 0:
        stage = "partial"
        stage_label = "中断・要確認あり"
        next_action = {
            "action": "verify_remaining",
            "label": f"残り {pending_recheck_count}人を再確認",
            "hint": f"{checked_count} / {total_roster}人を確認済み（残り {pending_recheck_count}人は未確認またはエラー）。",
        }
    elif available_count == 0:
        stage = "zero_available"
        stage_label = "利用可能0人"
        next_action = {
            "action": "open_accounts",
            "label": "アカウント管理で名簿を確認",
            "hint": "この月に利用できる名義がありません。更新依頼や停止解除状況を確認してください。",
        }
    else:
        stage = "ready_for_step2"
        stage_label = "①完了・②へ進行可能"
        reserve_note = (
            f"（うち指定夜温存 {reserved_night_accounts}人・{night_reserved_votes}票）"
            if night_reserved_votes > 0
            else ""
        )
        next_action = {
            "action": "go_step2",
            "label": "② コート・票数の決定へ進む",
            "hint": f"利用可能 {available_count}人・今月の持ち票 {total_votes}票が確定しました{reserve_note}。②で夜に残る票を見ながら夕方の票数を決めます。",
        }

    month_closed_at = str(plan.get("month_closed_at") or "").strip()
    return {
        "target_ym": ym,
        "plan": plan,
        "month_closed": bool(month_closed_at),
        "month_closed_at": month_closed_at,
        "roster_config": sync_cfg,
        "stage": stage,
        "stage_label": stage_label,
        "next_action": next_action,
        "is_provisional": is_provisional,
        "can_proceed_to_step2": pending_recheck_count == 0 and available_count > 0,
        "counts": {
            "total_roster": total_roster,
            "checked": checked_count,
            "available": available_count,
            "excluded": excluded_count,
            "needs_review": needs_review_count,
            "unverified": unverified_count,
            "pending_recheck": pending_recheck_count,
            "reserved_night_accounts": reserved_night_accounts,
            "total_votes": total_votes,
            "evening_votes": evening_votes,
            "night_reserved_votes": night_reserved_votes,
        },
        "writeback_counts": wb_counts,
        "rows": enriched,
    }


def list_roster_accounts_enriched(db, *, today=None):
    ref_today = today or today_jst()
    accounts = db.list_accounts()
    all_reqs = db.list_renewal_requests()
    req_by_key = {(r["user_id"], r["target_expiry_date"]): r for r in all_reqs}
    wb_counts, wb_items = get_writeback_summary(db)
    wb_by_uid = {}
    for item in wb_items:
        if item["status"] != "synced":
            wb_by_uid.setdefault(item["user_id"], []).append(item["status"])

    items = []
    for acc in accounts:
        cls = classify_renewal_status(acc.get("expiry_date", ""), today=ref_today)
        norm_exp = cls["normalized_expiry"]
        req = req_by_key.get((acc["user_id"], norm_exp)) if norm_exp else None
        req_status = req.get("status", "unrequested") if req else "unrequested"

        pen = str(acc.get("penalty_status") or "").strip()
        suspended = is_penalty_blocking(pen)
        needs_review_reasons = []
        if not int(acc.get("in_roster", 1) or 0):
            needs_review_reasons.append("今回の名簿外")
        if acc.get("last_login_state") == "login_failed":
            needs_review_reasons.append("ログイン不可")
        elif acc.get("last_login_state") == "error":
            needs_review_reasons.append(acc.get("last_check_error") or "確認エラー")
        if acc.get("last_expiry_state") == "failed":
            needs_review_reasons.append("期限取得失敗")
        if acc.get("last_penalty_state") == "failed":
            needs_review_reasons.append("ペナ状態要確認")
        if cls["category"] == "unknown":
            needs_review_reasons.append("期限不明")
        if acc["user_id"] in wb_by_uid:
            needs_review_reasons.append("名簿反映待ち")

        items.append(
            {
                **acc,
                "referrer": str(acc.get("referrer") or "").strip(),
                "days_remaining": cls["days_remaining"],
                "renewal_category": cls["category"],
                "renewal_label": cls["label"],
                "request_status": req_status,
                "is_suspended": suspended,
                "needs_review": bool(needs_review_reasons),
                "review_reasons": needs_review_reasons,
                "writeback_statuses": wb_by_uid.get(acc["user_id"], []),
            }
        )
    return items, wb_counts

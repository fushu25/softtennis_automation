"""アカウント台帳・結果データの CSV / Excel / Google Sheets インポート＆エクスポート。"""

import csv
import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

from core.lottery_sheets import build_sheets_service, execute_google_request

DEFAULT_ROSTER_SHEET_ID = "1GZSXCS6TYkfvarsYJoHVhCnqmgbffmKGxTWelqh4pFI"


def extract_spreadsheet_id(value):
    raw = str(value or "").strip()
    if not raw:
        return ""
    m = re.search(r"/spreadsheets/d/([a-zA-Z0-9-_]+)", raw)
    if m:
        return m.group(1)
    return raw


def select_latest_roster_tab(sheet_titles):
    candidates = []
    for title in sheet_titles or []:
        t = str(title or "").strip()
        m = re.fullmatch(r"(\d{4})\.(\d{1,2})", t)
        if m:
            candidates.append(((int(m.group(1)), int(m.group(2))), t))
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


def _read_text_with_fallback(path):
    raw = Path(path).read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "cp932", "shift_jis"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _parse_bool_flag(value, default=1):
    raw = str(value or "").strip().lower()
    if not raw:
        return default
    if raw in {"0", "false", "no", "off", "無効", "×", "n"}:
        return 0
    return 1


def _rows_to_account_items(rows):
    if not rows:
        return []
    first = [str(c or "").strip() for c in rows[0]]
    header_keywords = {"会員番号", "user_id", "userid", "id", "利用者番号"}
    has_header = bool(first and first[0].lower() in header_keywords)

    col_map = {}
    data_rows = rows
    if has_header:
        data_rows = rows[1:]
        for idx, col in enumerate(first):
            key = col.lower()
            if key in {"会員番号", "user_id", "userid", "id", "利用者番号"}:
                col_map["user_id"] = idx
            elif key in {"名前", "氏名", "名義人", "担当者", "owner_name", "name"}:
                col_map["owner_name"] = idx
            elif key in {"パスワード", "password", "pw"}:
                col_map["password"] = idx
            elif key in {"有効", "active", "状態"}:
                col_map["active"] = idx
            elif key in {"夜温存", "reserve_for_night", "夜用"}:
                col_map["reserve_for_night"] = idx
            elif key in {"ペナルティ", "penalty_status", "penalty"}:
                col_map["penalty_status"] = idx
            elif key in {"期限", "有効期限", "expiry_date", "limit"}:
                col_map["expiry_date"] = idx
            elif key in {"メモ", "notes", "memo"}:
                col_map["notes"] = idx
    else:
        col_map = {
            "user_id": 0,
            "owner_name": 1,
            "password": 2,
            "active": 3,
            "reserve_for_night": 4,
            "penalty_status": 5,
            "expiry_date": 6,
            "notes": 7,
        }

    def _cell(row, field, default=""):
        idx = col_map.get(field)
        if idx is None or idx >= len(row):
            return default
        return str(row[idx] if row[idx] is not None else "").strip()

    items = []
    for row in data_rows:
        if not row:
            continue
        uid = _cell(row, "user_id")
        if not uid or uid in {"会員番号", "user_id"}:
            continue
        items.append(
            {
                "user_id": uid,
                "owner_name": _cell(row, "owner_name"),
                "password": _cell(row, "password"),
                "active": _parse_bool_flag(_cell(row, "active"), default=1),
                "reserve_for_night": _parse_bool_flag(_cell(row, "reserve_for_night"), default=0),
                "penalty_status": _cell(row, "penalty_status"),
                "expiry_date": _cell(row, "expiry_date"),
                "notes": _cell(row, "notes"),
            }
        )
    return items


def import_accounts_from_csv(db, file_path):
    text = _read_text_with_fallback(file_path)
    reader = csv.reader(text.splitlines())
    rows = [row for row in reader if any(str(c).strip() for c in row)]
    items = _rows_to_account_items(rows)
    count = db.bulk_upsert_accounts(items)
    return {"imported": count, "source_rows": len(rows)}


def _col_letters_to_index(ref):
    letters = "".join(ch for ch in ref if ch.isalpha()).upper()
    idx = 0
    for ch in letters:
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return max(0, idx - 1)


def _read_xlsx_first_sheet_rows(file_path):
    ns_main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    ns_rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    ns = {"m": ns_main}

    with zipfile.ZipFile(file_path, "r") as zf:
        shared_strings = []
        if "xl/sharedStrings.xml" in zf.namelist():
            sr = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in sr.findall(f".//{{{ns_main}}}si"):
                shared_strings.append(
                    "".join(t.text or "" for t in si.findall(f".//{{{ns_main}}}t"))
                )

        target_sheet = "xl/worksheets/sheet1.xml"
        if "xl/workbook.xml" in zf.namelist() and "xl/_rels/workbook.xml.rels" in zf.namelist():
            wb = ET.fromstring(zf.read("xl/workbook.xml"))
            rels = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
            rel_map = {
                r.attrib.get("Id"): r.attrib.get("Target", "")
                for r in rels
            }
            first_sheet = wb.find(f".//{{{ns_main}}}sheet")
            if first_sheet is not None:
                rid = first_sheet.attrib.get(f"{{{ns_rel}}}id")
                target = rel_map.get(rid, "")
                if target:
                    target = target.lstrip("/")
                    if not target.startswith("xl/"):
                        target = f"xl/{target}"
                    if target in zf.namelist():
                        target_sheet = target

        sheet_xml = ET.fromstring(zf.read(target_sheet))
        rows = []
        for row_el in sheet_xml.findall(".//m:row", ns):
            row_values = {}
            max_col = -1
            for cell in row_el.findall("m:c", ns):
                ref = cell.attrib.get("r", "")
                col_idx = _col_letters_to_index(ref) if ref else (max_col + 1)
                cell_type = cell.attrib.get("t", "")
                val = ""
                if cell_type == "inlineStr":
                    val = "".join(t.text or "" for t in cell.findall(".//m:t", ns))
                else:
                    v_el = cell.find("m:v", ns)
                    if v_el is not None and v_el.text is not None:
                        if cell_type == "s":
                            idx = int(v_el.text)
                            val = shared_strings[idx] if 0 <= idx < len(shared_strings) else ""
                        else:
                            val = v_el.text
                row_values[col_idx] = val
                if col_idx > max_col:
                    max_col = col_idx
            if max_col >= 0:
                row = [row_values.get(i, "") for i in range(max_col + 1)]
                if any(str(c).strip() for c in row):
                    rows.append(row)
        return rows


def import_accounts_from_xlsx(db, file_path):
    rows = _read_xlsx_first_sheet_rows(file_path)
    items = _rows_to_account_items(rows)
    count = db.bulk_upsert_accounts(items)
    return {"imported": count, "source_rows": len(rows)}


def import_from_google_sheets(db, settings):
    cred_path = str(settings.get("sheets_credentials", "") or "").strip()
    input_id = str(settings.get("sheets_input_id", "") or "").strip()
    input_range = str(settings.get("sheets_input_range", "") or "").strip() or "出力一部!A:K"
    output_id = str(settings.get("sheets_output_id", "") or "").strip() or input_id

    if not cred_path or not Path(cred_path).exists():
        raise FileNotFoundError(f"サービスアカウントJSONが見つかりません: {cred_path}")
    if not input_id:
        raise ValueError("入力シートIDが未設定です。")

    service = build_sheets_service(
        cred_path,
        ["https://www.googleapis.com/auth/spreadsheets.readonly"],
    )
    input_rows = execute_google_request(
        service.spreadsheets().values().get(
            spreadsheetId=input_id,
            range=input_range,
        ),
        f"Google Sheets読取 {input_range}",
    ).get("values", [])

    limit_map = {}
    try:
        limit_rows = execute_google_request(
            service.spreadsheets().values().get(
                spreadsheetId=output_id,
                range="期限確認!A:C",
            ),
            "Google Sheets読取 期限確認!A:C",
        ).get("values", [])
        for row in limit_rows:
            if not row:
                continue
            uid = str(row[0]).strip()
            if not uid or uid == "会員番号":
                continue
            penalty = str(row[1]).strip() if len(row) > 1 else ""
            expiry = str(row[2]).strip() if len(row) > 2 else ""
            limit_map[uid] = (penalty, expiry)
    except Exception:
        pass

    seen = set()
    items = []
    for row in input_rows:
        if not row:
            continue
        uid = str(row[0]).strip()
        if not uid or uid == "会員番号" or uid in seen:
            continue
        seen.add(uid)
        penalty, expiry = limit_map.get(uid, ("", ""))
        items.append(
            {
                "user_id": uid,
                "penalty_status": penalty,
                "expiry_date": expiry,
            }
        )

    for uid, (penalty, expiry) in limit_map.items():
        if uid not in seen:
            seen.add(uid)
            items.append(
                {
                    "user_id": uid,
                    "penalty_status": penalty,
                    "expiry_date": expiry,
                }
            )

    count = db.bulk_upsert_accounts(items)
    return {"imported": count, "with_limit_info": len(limit_map)}


def import_from_roster_sheet(
    db,
    settings,
    *,
    sheet_id_or_url="",
    tab_name="",
    replace_existing=True,
):
    cred_path = str(settings.get("sheets_credentials", "") or "").strip()
    if not cred_path or not Path(cred_path).exists():
        raise FileNotFoundError(f"サービスアカウントJSONが見つかりません: {cred_path}")

    spreadsheet_id = (
        extract_spreadsheet_id(sheet_id_or_url)
        or extract_spreadsheet_id(settings.get("roster_sheet_id"))
        or DEFAULT_ROSTER_SHEET_ID
    )
    service = build_sheets_service(
        cred_path,
        ["https://www.googleapis.com/auth/spreadsheets.readonly"],
    )
    meta = execute_google_request(
        service.spreadsheets().get(
            spreadsheetId=spreadsheet_id,
            fields="properties(title),sheets(properties(title))",
        ),
        "Google Sheets名簿メタ取得",
    )
    title = meta.get("properties", {}).get("title", "")
    sheet_titles = [
        s.get("properties", {}).get("title", "")
        for s in meta.get("sheets", [])
        if s.get("properties", {}).get("title")
    ]
    selected_tab = str(tab_name or "").strip()
    if not selected_tab:
        selected_tab = select_latest_roster_tab(sheet_titles)
    if not selected_tab:
        raise ValueError("名簿シート内に「YYYY.M」形式（例: 2027.1）のタブが見つかりません。タブ名を指定してください。")

    escaped_tab = selected_tab.replace("'", "''")
    rows = execute_google_request(
        service.spreadsheets().values().get(
            spreadsheetId=spreadsheet_id,
            range=f"'{escaped_tab}'!A:F",
        ),
        f"Google Sheets名簿読取 {selected_tab}!A:F",
    ).get("values", [])

    if not rows:
        raise ValueError(f"タブ「{selected_tab}」にデータがありません。")

    header = [str(c or "").strip() for c in rows[0]]
    col_map = {}
    for idx, col in enumerate(header):
        if col in {"名前", "氏名", "名義", "名義人", "s"}:
            col_map.setdefault("owner_name", idx)
        elif col in {"ログイン番号", "会員番号", "利用者番号", "ID", "id"}:
            col_map.setdefault("user_id", idx)
        elif col == "ペナ" or col.startswith("更新"):
            col_map.setdefault("penalty_status", idx)
        elif col in {"有効期限", "期限"}:
            col_map.setdefault("expiry_date", idx)
        elif col == "紹介者":
            col_map.setdefault("intro", idx)
        elif col == "担当":
            col_map.setdefault("staff", idx)

    if "user_id" not in col_map:
        col_map = {
            "owner_name": 0,
            "user_id": 1,
            "penalty_status": 2,
            "expiry_date": 3,
            "intro": 4,
            "staff": 5,
        }
        data_rows = rows
    else:
        data_rows = rows[1:]

    def _cell(r, key):
        idx = col_map.get(key)
        if idx is None or idx >= len(r):
            return ""
        return str(r[idx] if r[idx] is not None else "").strip()

    items = []
    seen = set()
    for row in data_rows:
        if not row:
            continue
        uid = _cell(row, "user_id")
        if not uid or not uid[0].isdigit() or uid in seen:
            continue
        seen.add(uid)
        intro = _cell(row, "intro")
        staff = _cell(row, "staff")
        note_parts = []
        if intro:
            note_parts.append(f"紹介: {intro}")
        if staff:
            note_parts.append(f"担当: {staff}")
        items.append(
            {
                "user_id": uid,
                "owner_name": _cell(row, "owner_name"),
                "penalty_status": _cell(row, "penalty_status"),
                "expiry_date": _cell(row, "expiry_date"),
                "notes": " / ".join(note_parts),
                "sort_order": len(items) + 1,
            }
        )

    if not items:
        raise ValueError(f"タブ「{selected_tab}」から有効なログイン番号を読み取れませんでした。")

    if replace_existing:
        db.clear_accounts()
    count = db.bulk_upsert_accounts(items)
    return {
        "imported": count,
        "tab_name": selected_tab,
        "spreadsheet_title": title,
    }


def export_rows_to_csv(file_path, header, rows):
    dest = Path(file_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        if header:
            writer.writerow(header)
        for row in rows:
            writer.writerow(row)
    return dest

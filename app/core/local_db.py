"""ローカル完結運用のための SQLite データベース層。"""

import json
import os
import re
import sqlite3
import threading
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path


JST = timezone(timedelta(hours=9))
DEFAULT_DB_FILENAME = "court_reserve.db"

DEFAULT_PARKS = [
    ("sarue", "猿江", "1301040", "10400030", 8, 1),
    ("hikari", "光", "1301190", "11900050", 8, 1),
    ("toneri", "舎人", "1301140", "", 8, 0),
    ("shiba", "芝", "1301010", "", 3, 0),
]


def now_jst_iso():
    return datetime.now(JST).strftime("%Y/%m/%d %H:%M:%S")


def default_target_ym(today=None):
    if today is None:
        today = datetime.now(JST).date()
    if today.month == 12:
        return f"{today.year + 1:04d}-01"
    return f"{today.year:04d}-{today.month + 1:02d}"


def get_default_db_path():
    return Path.home() / "Documents/抽選申込ツール" / DEFAULT_DB_FILENAME


def get_db_path(explicit_path=None):
    if explicit_path:
        return Path(explicit_path)
    env_val = os.getenv("LOTTERY_DB_PATH", "").strip()
    if env_val:
        return Path(env_val)
    return get_default_db_path()


class LocalDatabase:
    """スレッドセーフな SQLite ラッパー。"""

    def __init__(self, db_path=None):
        self.db_path = get_db_path(db_path)
        self._lock = threading.RLock()
        self.init_schema()

    @contextmanager
    def _connect(self):
        with self._lock:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(
                str(self.db_path),
                timeout=30.0,
                check_same_thread=False,
            )
            conn.row_factory = sqlite3.Row
            try:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("PRAGMA foreign_keys=ON")
                conn.execute("PRAGMA busy_timeout=30000")
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def init_schema(self):
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS parks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    code TEXT NOT NULL UNIQUE,
                    name TEXT NOT NULL,
                    bname TEXT NOT NULL,
                    iname TEXT NOT NULL DEFAULT '',
                    total_courts INTEGER NOT NULL DEFAULT 8,
                    counts_enabled INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS accounts (
                    user_id TEXT PRIMARY KEY,
                    owner_name TEXT NOT NULL DEFAULT '',
                    password TEXT NOT NULL DEFAULT '',
                    active INTEGER NOT NULL DEFAULT 1,
                    reserve_for_night INTEGER NOT NULL DEFAULT 0,
                    penalty_status TEXT NOT NULL DEFAULT '',
                    expiry_date TEXT NOT NULL DEFAULT '',
                    last_checked_at TEXT NOT NULL DEFAULT '',
                    sort_order INTEGER NOT NULL DEFAULT 0,
                    notes TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS monthly_plans (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    target_ym TEXT NOT NULL UNIQUE,
                    target_vote_limit INTEGER NOT NULL DEFAULT 250,
                    night_reserve_accounts INTEGER NOT NULL DEFAULT 15,
                    extra_votes_buffer INTEGER NOT NULL DEFAULT 0,
                    counts_login_user_id TEXT NOT NULL DEFAULT '',
                    counts_login_password TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS plan_days (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    plan_id INTEGER NOT NULL REFERENCES monthly_plans(id) ON DELETE CASCADE,
                    play_date TEXT NOT NULL,
                    day_type TEXT NOT NULL DEFAULT '',
                    desired_courts_17 INTEGER NOT NULL DEFAULT 3,
                    desired_courts_19 INTEGER NOT NULL DEFAULT 1,
                    min_votes_17 INTEGER NOT NULL DEFAULT 0,
                    min_votes_19 INTEGER NOT NULL DEFAULT 0,
                    selected_park_code TEXT NOT NULL DEFAULT 'sarue',
                    evening_sarue_17 INTEGER,
                    evening_sarue_19 INTEGER,
                    evening_hikari_17 INTEGER,
                    evening_hikari_19 INTEGER,
                    night_sarue_17 INTEGER,
                    night_sarue_19 INTEGER,
                    night_hikari_17 INTEGER,
                    night_hikari_19 INTEGER,
                    evening_votes_17 INTEGER NOT NULL DEFAULT 0,
                    evening_votes_19 INTEGER NOT NULL DEFAULT 0,
                    night_extra_votes_17 INTEGER NOT NULL DEFAULT 0,
                    night_extra_votes_19 INTEGER NOT NULL DEFAULT 0,
                    memo TEXT NOT NULL DEFAULT '',
                    UNIQUE(plan_id, play_date)
                );

                CREATE TABLE IF NOT EXISTS allocations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    plan_id INTEGER NOT NULL REFERENCES monthly_plans(id) ON DELETE CASCADE,
                    user_id TEXT NOT NULL REFERENCES accounts(user_id) ON DELETE CASCADE,
                    pref_index INTEGER NOT NULL,
                    phase TEXT NOT NULL DEFAULT 'evening',
                    play_date TEXT NOT NULL,
                    slot_row INTEGER NOT NULL,
                    park_code TEXT NOT NULL,
                    bname TEXT NOT NULL,
                    iname TEXT NOT NULL,
                    week_offset INTEGER NOT NULL,
                    col_index INTEGER NOT NULL,
                    locked INTEGER NOT NULL DEFAULT 0,
                    UNIQUE(plan_id, user_id, pref_index)
                );

                CREATE TABLE IF NOT EXISTS tool_results (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    target_ym TEXT NOT NULL DEFAULT '',
                    tool_key TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    pref_index INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT '',
                    col1 TEXT NOT NULL DEFAULT '',
                    col2 TEXT NOT NULL DEFAULT '',
                    col3 TEXT NOT NULL DEFAULT '',
                    col4 TEXT NOT NULL DEFAULT '',
                    col5 TEXT NOT NULL DEFAULT '',
                    col6 TEXT NOT NULL DEFAULT '',
                    row_order INTEGER NOT NULL DEFAULT 0,
                    recorded_at TEXT NOT NULL DEFAULT ''
                );

                CREATE INDEX IF NOT EXISTS idx_tool_results_lookup
                    ON tool_results (tool_key, target_ym, user_id, pref_index);

                CREATE TABLE IF NOT EXISTS tool_progress (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    progress_key TEXT NOT NULL,
                    row_json TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_tool_progress_key
                    ON tool_progress (progress_key, id);

                CREATE TABLE IF NOT EXISTS roster_sync_config (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    spreadsheet_id TEXT NOT NULL DEFAULT '',
                    spreadsheet_title TEXT NOT NULL DEFAULT '',
                    tab_name TEXT NOT NULL DEFAULT '',
                    column_map_json TEXT NOT NULL DEFAULT '{}',
                    last_loaded_at TEXT NOT NULL DEFAULT '',
                    last_diff_json TEXT NOT NULL DEFAULT '{}',
                    last_error TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS roster_issues (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    issue_type TEXT NOT NULL,
                    row_number INTEGER NOT NULL DEFAULT 0,
                    user_id TEXT NOT NULL DEFAULT '',
                    owner_name TEXT NOT NULL DEFAULT '',
                    detail TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS renewal_requests (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    target_expiry_date TEXT NOT NULL,
                    referrer_snapshot TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'requested',
                    requested_at TEXT NOT NULL DEFAULT '',
                    completed_at TEXT NOT NULL DEFAULT '',
                    new_expiry_date TEXT NOT NULL DEFAULT '',
                    note TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT '',
                    UNIQUE(user_id, target_expiry_date)
                );

                CREATE TABLE IF NOT EXISTS monthly_account_checks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    target_ym TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    check_state TEXT NOT NULL DEFAULT 'unverified',
                    reason TEXT NOT NULL DEFAULT '',
                    expiry_date TEXT NOT NULL DEFAULT '',
                    expiry_state TEXT NOT NULL DEFAULT 'unverified',
                    penalty_status TEXT NOT NULL DEFAULT '',
                    penalty_state TEXT NOT NULL DEFAULT 'unverified',
                    login_state TEXT NOT NULL DEFAULT 'unverified',
                    error_detail TEXT NOT NULL DEFAULT '',
                    reserve_for_night INTEGER NOT NULL DEFAULT 0,
                    manual_excluded INTEGER NOT NULL DEFAULT 0,
                    checked_at TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT '',
                    UNIQUE(target_ym, user_id)
                );

                CREATE INDEX IF NOT EXISTS idx_monthly_checks_ym
                    ON monthly_account_checks (target_ym, check_state, user_id);

                CREATE TABLE IF NOT EXISTS roster_writeback_queue (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    field_name TEXT NOT NULL,
                    old_sheet_value TEXT NOT NULL DEFAULT '',
                    new_value TEXT NOT NULL DEFAULT '',
                    source_checked_at TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'pending',
                    detail TEXT NOT NULL DEFAULT '',
                    target_cell TEXT NOT NULL DEFAULT '',
                    attempted_at TEXT NOT NULL DEFAULT '',
                    synced_at TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT ''
                );

                CREATE INDEX IF NOT EXISTS idx_writeback_status
                    ON roster_writeback_queue (status, user_id, field_name);

                CREATE TABLE IF NOT EXISTS plan_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    plan_id INTEGER NOT NULL REFERENCES monthly_plans(id) ON DELETE CASCADE,
                    play_date TEXT NOT NULL,
                    event_type TEXT NOT NULL DEFAULT '通常練習',
                    selected_park_code TEXT NOT NULL DEFAULT '',
                    desired_courts_17 INTEGER NOT NULL DEFAULT 3,
                    desired_courts_19 INTEGER NOT NULL DEFAULT 1,
                    memo TEXT NOT NULL DEFAULT '',
                    legacy_plan_day_id INTEGER,
                    created_at TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT ''
                );

                CREATE INDEX IF NOT EXISTS idx_plan_events_plan_date
                    ON plan_events (plan_id, play_date, id);

                CREATE UNIQUE INDEX IF NOT EXISTS idx_plan_events_legacy_id
                    ON plan_events (plan_id, legacy_plan_day_id)
                    WHERE legacy_plan_day_id IS NOT NULL;

                CREATE TABLE IF NOT EXISTS plan_slot_votes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    plan_id INTEGER NOT NULL REFERENCES monthly_plans(id) ON DELETE CASCADE,
                    play_date TEXT NOT NULL,
                    park_code TEXT NOT NULL,
                    slot_row INTEGER NOT NULL,
                    planned_votes INTEGER,
                    source TEXT NOT NULL DEFAULT '',
                    votes_updated_at TEXT NOT NULL DEFAULT '',
                    saved_votes INTEGER,
                    needs_reconfirm INTEGER NOT NULL DEFAULT 0,
                    reconfirm_reason TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT '',
                    UNIQUE(plan_id, play_date, park_code, slot_row)
                );

                CREATE TABLE IF NOT EXISTS plan_park_counts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    plan_id INTEGER NOT NULL REFERENCES monthly_plans(id) ON DELETE CASCADE,
                    target_ym TEXT NOT NULL,
                    play_date TEXT NOT NULL,
                    park_code TEXT NOT NULL,
                    slot_row INTEGER NOT NULL,
                    phase TEXT NOT NULL DEFAULT 'evening',
                    total_count INTEGER,
                    fetch_status TEXT NOT NULL DEFAULT 'unfetched',
                    fetched_at TEXT NOT NULL DEFAULT '',
                    prev_total_count INTEGER,
                    prev_fetched_at TEXT NOT NULL DEFAULT '',
                    site_total_courts INTEGER,
                    error_detail TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT '',
                    UNIQUE(plan_id, play_date, park_code, slot_row, phase)
                );
                """
            )
            self._ensure_column(conn, "accounts", "referrer", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "accounts", "in_roster", "INTEGER NOT NULL DEFAULT 1")
            self._ensure_column(conn, "accounts", "manual_excluded", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column(conn, "accounts", "last_expiry_state", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "accounts", "last_penalty_state", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "accounts", "last_login_state", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "accounts", "last_check_error", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "accounts", "roster_baseline_json", "TEXT NOT NULL DEFAULT '{}'")
            self._ensure_column(conn, "monthly_plans", "step1_reserve_decided", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column(conn, "monthly_plans", "plan_version", "INTEGER NOT NULL DEFAULT 1")
            self._ensure_column(conn, "monthly_plans", "step2_handoff_json", "TEXT NOT NULL DEFAULT '{}'")
            self._backfill_referrers_from_notes(conn)

            count = conn.execute("SELECT COUNT(*) FROM parks").fetchone()[0]
            if count == 0:
                conn.executemany(
                    """
                    INSERT INTO parks (code, name, bname, iname, total_courts, counts_enabled)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    DEFAULT_PARKS,
                )

    @staticmethod
    def _ensure_column(conn, table, column, definition):
        cols = {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        if column not in cols:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    @staticmethod
    def _backfill_referrers_from_notes(conn):
        rows = conn.execute(
            "SELECT user_id, notes FROM accounts WHERE referrer = '' AND notes LIKE '%紹介:%'"
        ).fetchall()
        for row in rows:
            notes = str(row["notes"] or "")
            m = re.search(r"紹介:\s*([^/\r\n]+)", notes)
            if m:
                ref = m.group(1).strip()
                if ref:
                    conn.execute(
                        "UPDATE accounts SET referrer = ? WHERE user_id = ?",
                        (ref, row["user_id"]),
                    )

    def check_integrity(self):
        with self._connect() as conn:
            row = conn.execute("PRAGMA quick_check").fetchone()
            status = row[0] if row else "unknown"
            tables = {
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            required = {
                "parks",
                "accounts",
                "monthly_plans",
                "plan_days",
                "allocations",
                "tool_results",
                "tool_progress",
            }
            missing = sorted(required - tables)
            return {
                "ok": status == "ok" and not missing,
                "status": status,
                "missing_tables": missing,
                "account_count": conn.execute("SELECT COUNT(*) FROM accounts").fetchone()[0],
                "plan_count": conn.execute("SELECT COUNT(*) FROM monthly_plans").fetchone()[0],
            }

    def backup_to(self, dest_path):
        dest = Path(dest_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            with closing(sqlite3.connect(str(self.db_path), timeout=30.0)) as src_conn:
                with closing(sqlite3.connect(str(dest), timeout=30.0)) as dst_conn:
                    src_conn.backup(dst_conn)
        return dest

    def restore_from(self, src_path):
        src = Path(src_path)
        if not src.exists():
            raise FileNotFoundError(f"バックアップファイルが見つかりません: {src}")
        with closing(sqlite3.connect(str(src), timeout=30.0)) as check_conn:
            tables = {
                r[0]
                for r in check_conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            required = {"parks", "accounts", "monthly_plans", "plan_days", "allocations"}
            if not required.issubset(tables):
                raise ValueError("復元対象のファイルに必要なテーブルが含まれていません。")
        with self._lock:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(str(src), timeout=30.0)) as src_conn:
                with closing(sqlite3.connect(str(self.db_path), timeout=30.0)) as dst_conn:
                    src_conn.backup(dst_conn)
        self.init_schema()

    # === Parks ===
    def list_parks(self):
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM parks ORDER BY counts_enabled DESC, id ASC"
            ).fetchall()
            return [dict(r) for r in rows]

    def get_parks_by_code(self):
        return {park["code"]: park for park in self.list_parks()}

    def upsert_park(self, code, name, bname, iname="", total_courts=8, counts_enabled=0):
        code = str(code).strip()
        if not code:
            raise ValueError("公園コードは必須です。")
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO parks (code, name, bname, iname, total_courts, counts_enabled)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(code) DO UPDATE SET
                    name=excluded.name,
                    bname=excluded.bname,
                    iname=excluded.iname,
                    total_courts=excluded.total_courts,
                    counts_enabled=excluded.counts_enabled
                """,
                (
                    code,
                    str(name).strip(),
                    str(bname).strip(),
                    str(iname or "").strip(),
                    int(total_courts),
                    int(bool(counts_enabled)),
                ),
            )

    # === Accounts ===
    def list_accounts(self, active_only=False, in_roster_only=False):
        with self._connect() as conn:
            clauses = []
            if active_only:
                clauses.append("active = 1")
            if in_roster_only:
                clauses.append("in_roster = 1")
            sql = "SELECT * FROM accounts"
            if clauses:
                sql += " WHERE " + " AND ".join(clauses)
            sql += " ORDER BY sort_order ASC, user_id ASC"
            rows = conn.execute(sql).fetchall()
            return [dict(r) for r in rows]

    def get_account(self, user_id):
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM accounts WHERE user_id = ?",
                (str(user_id).strip(),),
            ).fetchone()
            return dict(row) if row else None

    def get_password_map(self):
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT user_id, password FROM accounts WHERE password != ''"
            ).fetchall()
            return {r["user_id"]: r["password"] for r in rows}

    def upsert_account(
        self,
        user_id,
        owner_name="",
        password="",
        active=1,
        reserve_for_night=0,
        penalty_status="",
        expiry_date="",
        notes="",
        sort_order=None,
        last_checked_at=None,
        referrer=None,
        in_roster=None,
        manual_excluded=None,
        last_expiry_state=None,
        last_penalty_state=None,
        last_login_state=None,
        last_check_error=None,
        roster_baseline_json=None,
    ):
        uid = str(user_id).strip()
        if not uid:
            raise ValueError("会員番号は必須です。")
        now = now_jst_iso()
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM accounts WHERE user_id = ?",
                (uid,),
            ).fetchone()
            if sort_order is None:
                if existing is not None:
                    resolved_order = existing["sort_order"]
                else:
                    max_order = conn.execute(
                        "SELECT COALESCE(MAX(sort_order), 0) FROM accounts"
                    ).fetchone()[0]
                    resolved_order = max_order + 1
            else:
                resolved_order = int(sort_order)

            def _opt_str(val, col, default=""):
                if val is not None:
                    return str(val).strip()
                return existing[col] if existing is not None else default

            def _opt_int(val, col, default=0):
                if val is not None:
                    return int(bool(val))
                return existing[col] if existing is not None else default

            resolved_checked = _opt_str(last_checked_at, "last_checked_at", "")
            resolved_referrer = _opt_str(referrer, "referrer", "")
            resolved_in_roster = _opt_int(in_roster, "in_roster", 1)
            resolved_manual_excluded = _opt_int(manual_excluded, "manual_excluded", 0)
            resolved_exp_state = _opt_str(last_expiry_state, "last_expiry_state", "")
            resolved_pen_state = _opt_str(last_penalty_state, "last_penalty_state", "")
            resolved_login_state = _opt_str(last_login_state, "last_login_state", "")
            resolved_err = _opt_str(last_check_error, "last_check_error", "")
            resolved_baseline = (
                str(roster_baseline_json)
                if roster_baseline_json is not None
                else (existing["roster_baseline_json"] if existing is not None else "{}")
            )
            conn.execute(
                """
                INSERT INTO accounts (
                    user_id, owner_name, password, active, reserve_for_night,
                    penalty_status, expiry_date, last_checked_at, sort_order, notes,
                    referrer, in_roster, manual_excluded,
                    last_expiry_state, last_penalty_state, last_login_state,
                    last_check_error, roster_baseline_json, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    owner_name=excluded.owner_name,
                    password=excluded.password,
                    active=excluded.active,
                    reserve_for_night=excluded.reserve_for_night,
                    penalty_status=excluded.penalty_status,
                    expiry_date=excluded.expiry_date,
                    last_checked_at=excluded.last_checked_at,
                    sort_order=excluded.sort_order,
                    notes=excluded.notes,
                    referrer=excluded.referrer,
                    in_roster=excluded.in_roster,
                    manual_excluded=excluded.manual_excluded,
                    last_expiry_state=excluded.last_expiry_state,
                    last_penalty_state=excluded.last_penalty_state,
                    last_login_state=excluded.last_login_state,
                    last_check_error=excluded.last_check_error,
                    roster_baseline_json=excluded.roster_baseline_json,
                    updated_at=excluded.updated_at
                """,
                (
                    uid,
                    str(owner_name or "").strip(),
                    str(password or "").strip(),
                    int(bool(active)),
                    int(bool(reserve_for_night)),
                    str(penalty_status or "").strip(),
                    str(expiry_date or "").strip(),
                    resolved_checked,
                    resolved_order,
                    str(notes or "").strip(),
                    resolved_referrer,
                    resolved_in_roster,
                    resolved_manual_excluded,
                    resolved_exp_state,
                    resolved_pen_state,
                    resolved_login_state,
                    resolved_err,
                    resolved_baseline,
                    now,
                ),
            )

    def bulk_upsert_accounts(self, items):
        imported = 0
        for item in items:
            uid = str(item.get("user_id", "")).strip()
            if not uid:
                continue
            existing = self.get_account(uid)
            if existing:
                self.upsert_account(
                    uid,
                    owner_name=item.get("owner_name", existing["owner_name"]),
                    password=item.get("password", existing["password"]),
                    active=item.get("active", existing["active"]),
                    reserve_for_night=item.get("reserve_for_night", existing["reserve_for_night"]),
                    penalty_status=item.get("penalty_status", existing["penalty_status"]),
                    expiry_date=item.get("expiry_date", existing["expiry_date"]),
                    notes=item.get("notes", existing["notes"]),
                    sort_order=item.get("sort_order", existing["sort_order"]),
                    last_checked_at=item.get("last_checked_at", existing["last_checked_at"]),
                    referrer=item.get("referrer", existing.get("referrer", "")),
                    in_roster=item.get("in_roster", existing.get("in_roster", 1)),
                    manual_excluded=item.get("manual_excluded", existing.get("manual_excluded", 0)),
                    last_expiry_state=item.get("last_expiry_state", existing.get("last_expiry_state", "")),
                    last_penalty_state=item.get("last_penalty_state", existing.get("last_penalty_state", "")),
                    last_login_state=item.get("last_login_state", existing.get("last_login_state", "")),
                    last_check_error=item.get("last_check_error", existing.get("last_check_error", "")),
                    roster_baseline_json=item.get("roster_baseline_json", existing.get("roster_baseline_json", "{}")),
                )
            else:
                self.upsert_account(
                    uid,
                    owner_name=item.get("owner_name", ""),
                    password=item.get("password", ""),
                    active=item.get("active", 1),
                    reserve_for_night=item.get("reserve_for_night", 0),
                    penalty_status=item.get("penalty_status", ""),
                    expiry_date=item.get("expiry_date", ""),
                    notes=item.get("notes", ""),
                    sort_order=item.get("sort_order"),
                    last_checked_at=item.get("last_checked_at", ""),
                    referrer=item.get("referrer", ""),
                    in_roster=item.get("in_roster", 1),
                    manual_excluded=item.get("manual_excluded", 0),
                    last_expiry_state=item.get("last_expiry_state", ""),
                    last_penalty_state=item.get("last_penalty_state", ""),
                    last_login_state=item.get("last_login_state", ""),
                    last_check_error=item.get("last_check_error", ""),
                    roster_baseline_json=item.get("roster_baseline_json", "{}"),
                )
            imported += 1
        return imported

    def delete_account(self, user_id):
        with self._connect() as conn:
            conn.execute("DELETE FROM accounts WHERE user_id = ?", (str(user_id).strip(),))

    def clear_accounts(self):
        with self._connect() as conn:
            conn.execute("DELETE FROM accounts")

    def update_account_limit(self, user_id, penalty_status, expiry_date, checked_at=None):
        uid = str(user_id).strip()
        if not uid:
            return
        checked = checked_at or now_jst_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO accounts (
                    user_id, penalty_status, expiry_date, last_checked_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    penalty_status=excluded.penalty_status,
                    expiry_date=excluded.expiry_date,
                    last_checked_at=excluded.last_checked_at,
                    updated_at=excluded.updated_at
                """,
                (
                    uid,
                    str(penalty_status or "").strip(),
                    str(expiry_date or "").strip(),
                    checked,
                    checked,
                ),
            )

    # === Plans & Days ===
    def list_plans(self):
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM monthly_plans ORDER BY target_ym DESC"
            ).fetchall()
            return [dict(r) for r in rows]

    def get_or_create_plan(self, target_ym=None):
        ym = str(target_ym or "").strip() or default_target_ym()
        now = now_jst_iso()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM monthly_plans WHERE target_ym = ?",
                (ym,),
            ).fetchone()
            if row:
                return dict(row)
            conn.execute(
                """
                INSERT INTO monthly_plans (target_ym, created_at, updated_at)
                VALUES (?, ?, ?)
                """,
                (ym, now, now),
            )
            row = conn.execute(
                "SELECT * FROM monthly_plans WHERE target_ym = ?",
                (ym,),
            ).fetchone()
            return dict(row)

    def update_plan(self, target_ym, **fields):
        plan = self.get_or_create_plan(target_ym)
        allowed = {
            "target_vote_limit": int,
            "night_reserve_accounts": int,
            "extra_votes_buffer": int,
            "counts_login_user_id": str,
            "counts_login_password": str,
            "step1_reserve_decided": int,
            "plan_version": int,
            "step2_handoff_json": str,
        }
        updates = {}
        for key, caster in allowed.items():
            if key in fields and fields[key] is not None:
                val = fields[key]
                updates[key] = caster(val).strip() if caster is str else int(val)
        if not updates:
            return plan
        updates["updated_at"] = now_jst_iso()
        assignments = ", ".join(f"{k} = ?" for k in updates)
        params = list(updates.values()) + [plan["id"]]
        with self._connect() as conn:
            conn.execute(f"UPDATE monthly_plans SET {assignments} WHERE id = ?", params)
            row = conn.execute(
                "SELECT * FROM monthly_plans WHERE id = ?",
                (plan["id"],),
            ).fetchone()
            return dict(row)

    def list_plan_days(self, plan_id):
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM plan_days WHERE plan_id = ? ORDER BY play_date ASC",
                (int(plan_id),),
            ).fetchall()
            return [dict(r) for r in rows]

    def upsert_plan_day(self, plan_id, play_date, **fields):
        date_str = str(play_date).strip()
        if not date_str:
            raise ValueError("日付は必須です。")
        allowed = {
            "day_type",
            "desired_courts_17",
            "desired_courts_19",
            "min_votes_17",
            "min_votes_19",
            "selected_park_code",
            "evening_sarue_17",
            "evening_sarue_19",
            "evening_hikari_17",
            "evening_hikari_19",
            "night_sarue_17",
            "night_sarue_19",
            "night_hikari_17",
            "night_hikari_19",
            "evening_votes_17",
            "evening_votes_19",
            "night_extra_votes_17",
            "night_extra_votes_19",
            "memo",
        }
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM plan_days WHERE plan_id = ? AND play_date = ?",
                (int(plan_id), date_str),
            ).fetchone()
            if existing is None:
                cols = ["plan_id", "play_date"]
                vals = [int(plan_id), date_str]
                for key in allowed:
                    if key in fields:
                        cols.append(key)
                        vals.append(fields[key])
                placeholders = ", ".join("?" for _ in cols)
                col_names = ", ".join(cols)
                conn.execute(
                    f"INSERT INTO plan_days ({col_names}) VALUES ({placeholders})",
                    vals,
                )
            else:
                updates = {k: v for k, v in fields.items() if k in allowed}
                if updates:
                    assignments = ", ".join(f"{k} = ?" for k in updates)
                    params = list(updates.values()) + [existing["id"]]
                    conn.execute(
                        f"UPDATE plan_days SET {assignments} WHERE id = ?",
                        params,
                    )
            row = conn.execute(
                "SELECT * FROM plan_days WHERE plan_id = ? AND play_date = ?",
                (int(plan_id), date_str),
            ).fetchone()
            return dict(row)

    def delete_plan_day(self, plan_id, play_date):
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM plan_days WHERE plan_id = ? AND play_date = ?",
                (int(plan_id), str(play_date).strip()),
            )

    def save_day_counts(self, plan_id, play_date, phase, counts):
        prefix = "night" if phase == "night" else "evening"
        mapping = {
            f"{prefix}_sarue_17": counts.get("sarue_17"),
            f"{prefix}_sarue_19": counts.get("sarue_19"),
            f"{prefix}_hikari_17": counts.get("hikari_17"),
            f"{prefix}_hikari_19": counts.get("hikari_19"),
        }
        filtered = {k: v for k, v in mapping.items() if v is not None}
        if filtered:
            return self.upsert_plan_day(plan_id, play_date, **filtered)
        return None

    # === Allocations ===
    def list_allocations(self, plan_id, phase=None):
        with self._connect() as conn:
            sql = (
                "SELECT a.*, acc.owner_name "
                "FROM allocations a "
                "LEFT JOIN accounts acc ON acc.user_id = a.user_id "
                "WHERE a.plan_id = ?"
            )
            params = [int(plan_id)]
            if phase and phase != "all":
                sql += " AND a.phase = ?"
                params.append(phase)
            sql += " ORDER BY acc.sort_order ASC, a.user_id ASC, a.pref_index ASC"
            rows = conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]

    def replace_allocations(self, plan_id, rows, *, preserve_locked=True, phase=None):
        with self._connect() as conn:
            if preserve_locked:
                if phase and phase != "all":
                    conn.execute(
                        "DELETE FROM allocations WHERE plan_id = ? AND phase = ? AND locked = 0",
                        (int(plan_id), phase),
                    )
                else:
                    conn.execute(
                        "DELETE FROM allocations WHERE plan_id = ? AND locked = 0",
                        (int(plan_id),),
                    )
            else:
                if phase and phase != "all":
                    conn.execute(
                        "DELETE FROM allocations WHERE plan_id = ? AND phase = ?",
                        (int(plan_id), phase),
                    )
                else:
                    conn.execute(
                        "DELETE FROM allocations WHERE plan_id = ?",
                        (int(plan_id),),
                    )

            for item in rows:
                conn.execute(
                    """
                    INSERT INTO allocations (
                        plan_id, user_id, pref_index, phase, play_date,
                        slot_row, park_code, bname, iname, week_offset, col_index, locked
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(plan_id, user_id, pref_index) DO UPDATE SET
                        phase=excluded.phase,
                        play_date=excluded.play_date,
                        slot_row=excluded.slot_row,
                        park_code=excluded.park_code,
                        bname=excluded.bname,
                        iname=excluded.iname,
                        week_offset=excluded.week_offset,
                        col_index=excluded.col_index,
                        locked=excluded.locked
                    """,
                    (
                        int(plan_id),
                        str(item["user_id"]).strip(),
                        int(item["pref_index"]),
                        str(item.get("phase", "evening")),
                        str(item["play_date"]),
                        int(item["slot_row"]),
                        str(item["park_code"]),
                        str(item["bname"]),
                        str(item["iname"]),
                        int(item["week_offset"]),
                        int(item["col_index"]),
                        int(bool(item.get("locked", 0))),
                    ),
                )

    def update_allocation(self, alloc_id, **fields):
        allowed = {
            "phase",
            "play_date",
            "slot_row",
            "park_code",
            "bname",
            "iname",
            "week_offset",
            "col_index",
            "locked",
        }
        updates = {k: v for k, v in fields.items() if k in allowed}
        if not updates:
            return
        assignments = ", ".join(f"{k} = ?" for k in updates)
        params = list(updates.values()) + [int(alloc_id)]
        with self._connect() as conn:
            conn.execute(f"UPDATE allocations SET {assignments} WHERE id = ?", params)

    def clear_allocations(self, plan_id, phase=None, preserve_locked=False):
        with self._connect() as conn:
            clauses = ["plan_id = ?"]
            params = [int(plan_id)]
            if phase and phase != "all":
                clauses.append("phase = ?")
                params.append(phase)
            if preserve_locked:
                clauses.append("locked = 0")
            conn.execute(
                f"DELETE FROM allocations WHERE {' AND '.join(clauses)}",
                params,
            )

    # === Tool Results & Progress ===
    def list_tool_results(self, tool_key, target_ym=None):
        with self._connect() as conn:
            if target_ym:
                rows = conn.execute(
                    """
                    SELECT * FROM tool_results
                    WHERE tool_key = ? AND target_ym = ?
                    ORDER BY row_order ASC, id ASC
                    """,
                    (str(tool_key), str(target_ym)),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM tool_results
                    WHERE tool_key = ?
                    ORDER BY row_order ASC, id ASC
                    """,
                    (str(tool_key),),
                ).fetchall()
            return [dict(r) for r in rows]

    def append_tool_results(self, tool_key, target_ym, items):
        if not items:
            return
        with self._connect() as conn:
            for item in items:
                conn.execute(
                    """
                    INSERT INTO tool_results (
                        target_ym, tool_key, user_id, pref_index, status,
                        col1, col2, col3, col4, col5, col6, row_order, recorded_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(target_ym or ""),
                        str(tool_key),
                        str(item.get("user_id", "")),
                        int(item.get("pref_index", 0) or 0),
                        str(item.get("status", "")),
                        str(item.get("col1", "")),
                        str(item.get("col2", "")),
                        str(item.get("col3", "")),
                        str(item.get("col4", "")),
                        str(item.get("col5", "")),
                        str(item.get("col6", "")),
                        int(item.get("row_order", 0) or 0),
                        str(item.get("recorded_at", "")),
                    ),
                )

    def replace_tool_results(self, tool_key, target_ym, items):
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM tool_results WHERE tool_key = ? AND target_ym = ?",
                (str(tool_key), str(target_ym or "")),
            )
            for idx, item in enumerate(items, start=1):
                conn.execute(
                    """
                    INSERT INTO tool_results (
                        target_ym, tool_key, user_id, pref_index, status,
                        col1, col2, col3, col4, col5, col6, row_order, recorded_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(target_ym or ""),
                        str(tool_key),
                        str(item.get("user_id", "")),
                        int(item.get("pref_index", 0) or 0),
                        str(item.get("status", "")),
                        str(item.get("col1", "")),
                        str(item.get("col2", "")),
                        str(item.get("col3", "")),
                        str(item.get("col4", "")),
                        str(item.get("col5", "")),
                        str(item.get("col6", "")),
                        int(item.get("row_order", idx) or idx),
                        str(item.get("recorded_at", "")),
                    ),
                )

    def clear_tool_results(self, tool_key, target_ym=None):
        with self._connect() as conn:
            if target_ym is not None:
                conn.execute(
                    "DELETE FROM tool_results WHERE tool_key = ? AND target_ym = ?",
                    (str(tool_key), str(target_ym)),
                )
            else:
                conn.execute(
                    "DELETE FROM tool_results WHERE tool_key = ?",
                    (str(tool_key),),
                )

    def clear_tool_results_for_users(self, tool_key, target_ym, user_ids):
        uids = [str(u).strip() for u in (user_ids or []) if str(u).strip()]
        if not uids:
            return
        placeholders = ", ".join("?" for _ in uids)
        with self._connect() as conn:
            conn.execute(
                f"DELETE FROM tool_results WHERE tool_key = ? AND target_ym = ? AND user_id IN ({placeholders})",
                [str(tool_key), str(target_ym or ""), *uids],
            )

    def load_progress_rows(self, progress_key):
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT row_json FROM tool_progress WHERE progress_key = ? ORDER BY id ASC",
                (str(progress_key),),
            ).fetchall()
            return [json.loads(r["row_json"]) for r in rows]

    def append_progress_rows(self, progress_key, rows):
        if not rows:
            return
        with self._connect() as conn:
            conn.executemany(
                "INSERT INTO tool_progress (progress_key, row_json) VALUES (?, ?)",
                [(str(progress_key), json.dumps(list(row), ensure_ascii=False)) for row in rows],
            )

    def clear_progress_rows(self, progress_key):
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM tool_progress WHERE progress_key = ?",
                (str(progress_key),),
            )

    # === Fixed Roster Sync Config & Issues ===
    def get_roster_sync_config(self):
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM roster_sync_config WHERE id = 1").fetchone()
            if row:
                return dict(row)
            return {
                "id": 1,
                "spreadsheet_id": "",
                "spreadsheet_title": "",
                "tab_name": "",
                "column_map_json": "{}",
                "last_loaded_at": "",
                "last_diff_json": "{}",
                "last_error": "",
                "updated_at": "",
            }

    def save_roster_sync_config(self, **fields):
        current = self.get_roster_sync_config()
        allowed = {
            "spreadsheet_id",
            "spreadsheet_title",
            "tab_name",
            "column_map_json",
            "last_loaded_at",
            "last_diff_json",
            "last_error",
        }
        for key in allowed:
            if key in fields and fields[key] is not None:
                current[key] = str(fields[key])
        now = now_jst_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO roster_sync_config (
                    id, spreadsheet_id, spreadsheet_title, tab_name,
                    column_map_json, last_loaded_at, last_diff_json, last_error, updated_at
                )
                VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    spreadsheet_id=excluded.spreadsheet_id,
                    spreadsheet_title=excluded.spreadsheet_title,
                    tab_name=excluded.tab_name,
                    column_map_json=excluded.column_map_json,
                    last_loaded_at=excluded.last_loaded_at,
                    last_diff_json=excluded.last_diff_json,
                    last_error=excluded.last_error,
                    updated_at=excluded.updated_at
                """,
                (
                    current["spreadsheet_id"],
                    current["spreadsheet_title"],
                    current["tab_name"],
                    current["column_map_json"],
                    current["last_loaded_at"],
                    current["last_diff_json"],
                    current["last_error"],
                    now,
                ),
            )
            return dict(conn.execute("SELECT * FROM roster_sync_config WHERE id = 1").fetchone())

    def replace_roster_issues(self, issues):
        now = now_jst_iso()
        with self._connect() as conn:
            conn.execute("DELETE FROM roster_issues")
            for issue in issues or []:
                conn.execute(
                    """
                    INSERT INTO roster_issues (
                        issue_type, row_number, user_id, owner_name, detail, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(issue.get("issue_type", "")),
                        int(issue.get("row_number", 0) or 0),
                        str(issue.get("user_id", "")),
                        str(issue.get("owner_name", "")),
                        str(issue.get("detail", "")),
                        str(issue.get("created_at") or now),
                    ),
                )

    def list_roster_issues(self):
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM roster_issues ORDER BY row_number ASC, id ASC"
            ).fetchall()
            return [dict(r) for r in rows]

    def count_pending_allocations_for_users(self, user_ids, target_ym=None):
        uids = [str(u).strip() for u in (user_ids or []) if str(u).strip()]
        if not uids:
            return []
        placeholders = ", ".join("?" for _ in uids)
        with self._connect() as conn:
            sql = (
                "SELECT mp.target_ym, a.user_id, COUNT(*) AS alloc_count "
                "FROM allocations a "
                "JOIN monthly_plans mp ON mp.id = a.plan_id "
                f"WHERE a.user_id IN ({placeholders})"
            )
            params = list(uids)
            if target_ym:
                sql += " AND mp.target_ym = ?"
                params.append(str(target_ym).strip())
            sql += " GROUP BY mp.target_ym, a.user_id ORDER BY mp.target_ym DESC, a.user_id ASC"
            rows = conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]

    # === Renewal Requests ===
    def upsert_renewal_request(
        self,
        user_id,
        target_expiry_date,
        *,
        referrer_snapshot="",
        status="requested",
        note="",
        requested_at=None,
        completed_at="",
        new_expiry_date="",
    ):
        uid = str(user_id).strip()
        exp = str(target_expiry_date).strip()
        if not uid or not exp:
            raise ValueError("会員番号と対象有効期限は必須です。")
        now = now_jst_iso()
        req_at = requested_at if requested_at is not None else now
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM renewal_requests WHERE user_id = ? AND target_expiry_date = ?",
                (uid, exp),
            ).fetchone()
            if existing and existing["requested_at"]:
                req_at = existing["requested_at"]
            conn.execute(
                """
                INSERT INTO renewal_requests (
                    user_id, target_expiry_date, referrer_snapshot, status,
                    requested_at, completed_at, new_expiry_date, note, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id, target_expiry_date) DO UPDATE SET
                    referrer_snapshot=excluded.referrer_snapshot,
                    status=excluded.status,
                    completed_at=excluded.completed_at,
                    new_expiry_date=excluded.new_expiry_date,
                    note=excluded.note,
                    updated_at=excluded.updated_at
                """,
                (
                    uid,
                    exp,
                    str(referrer_snapshot or ""),
                    str(status or "requested"),
                    req_at,
                    str(completed_at or ""),
                    str(new_expiry_date or ""),
                    str(note or ""),
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM renewal_requests WHERE user_id = ? AND target_expiry_date = ?",
                (uid, exp),
            ).fetchone()
            return dict(row)

    def list_renewal_requests(self, user_id=None):
        with self._connect() as conn:
            if user_id is not None:
                rows = conn.execute(
                    "SELECT * FROM renewal_requests WHERE user_id = ? ORDER BY updated_at DESC, id DESC",
                    (str(user_id).strip(),),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM renewal_requests ORDER BY updated_at DESC, id DESC"
                ).fetchall()
            return [dict(r) for r in rows]

    def cancel_renewal_request(self, user_id, target_expiry_date):
        uid = str(user_id).strip()
        exp = str(target_expiry_date).strip()
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM renewal_requests WHERE user_id = ? AND target_expiry_date = ?",
                (uid, exp),
            )

    def complete_renewal_request(self, user_id, target_expiry_date, new_expiry_date):
        now = now_jst_iso()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE renewal_requests
                SET status = 'completed',
                    completed_at = ?,
                    new_expiry_date = ?,
                    updated_at = ?
                WHERE user_id = ? AND target_expiry_date = ?
                """,
                (
                    now,
                    str(new_expiry_date or ""),
                    now,
                    str(user_id).strip(),
                    str(target_expiry_date).strip(),
                ),
            )

    # === Monthly Step 1 Account Checks ===
    def ensure_monthly_checks(self, target_ym):
        ym = str(target_ym or "").strip() or default_target_ym()
        now = now_jst_iso()
        with self._connect() as conn:
            roster_accounts = conn.execute(
                "SELECT user_id, reserve_for_night, manual_excluded FROM accounts WHERE in_roster = 1"
            ).fetchall()
            for acc in roster_accounts:
                conn.execute(
                    """
                    INSERT INTO monthly_account_checks (
                        target_ym, user_id, check_state, reason,
                        expiry_date, expiry_state, penalty_status, penalty_state,
                        login_state, error_detail, reserve_for_night, manual_excluded,
                        checked_at, updated_at
                    )
                    VALUES (?, ?, 'unverified', '今月は未確認', '', 'unverified', '', 'unverified', 'unverified', '', ?, ?, '', ?)
                    ON CONFLICT(target_ym, user_id) DO NOTHING
                    """,
                    (
                        ym,
                        acc["user_id"],
                        int(bool(acc["reserve_for_night"])),
                        int(bool(acc["manual_excluded"])),
                        now,
                    ),
                )

    def list_monthly_checks(self, target_ym):
        ym = str(target_ym or "").strip() or default_target_ym()
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT mc.*, a.owner_name, a.referrer, a.in_roster, a.active,
                       a.expiry_date AS current_account_expiry,
                       a.penalty_status AS current_account_penalty,
                       a.last_checked_at AS account_last_checked_at,
                       a.sort_order
                FROM monthly_account_checks mc
                JOIN accounts a ON a.user_id = mc.user_id
                WHERE mc.target_ym = ? AND a.in_roster = 1
                ORDER BY a.sort_order ASC, a.user_id ASC
                """,
                (ym,),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_monthly_check(self, target_ym, user_id):
        ym = str(target_ym or "").strip() or default_target_ym()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM monthly_account_checks WHERE target_ym = ? AND user_id = ?",
                (ym, str(user_id).strip()),
            ).fetchone()
            return dict(row) if row else None

    def upsert_monthly_check(self, target_ym, user_id, **fields):
        ym = str(target_ym or "").strip() or default_target_ym()
        uid = str(user_id).strip()
        if not uid:
            raise ValueError("会員番号は必須です。")
        now = now_jst_iso()
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM monthly_account_checks WHERE target_ym = ? AND user_id = ?",
                (ym, uid),
            ).fetchone()
            if existing is None:
                acc = conn.execute(
                    "SELECT reserve_for_night, manual_excluded FROM accounts WHERE user_id = ?",
                    (uid,),
                ).fetchone()
                base = {
                    "check_state": "unverified",
                    "reason": "今月は未確認",
                    "expiry_date": "",
                    "expiry_state": "unverified",
                    "penalty_status": "",
                    "penalty_state": "unverified",
                    "login_state": "unverified",
                    "error_detail": "",
                    "reserve_for_night": int(bool(acc["reserve_for_night"])) if acc else 0,
                    "manual_excluded": int(bool(acc["manual_excluded"])) if acc else 0,
                    "checked_at": "",
                }
            else:
                base = dict(existing)

            for key in (
                "check_state",
                "reason",
                "expiry_date",
                "expiry_state",
                "penalty_status",
                "penalty_state",
                "login_state",
                "error_detail",
                "checked_at",
            ):
                if key in fields and fields[key] is not None:
                    base[key] = str(fields[key])
            for key in ("reserve_for_night", "manual_excluded"):
                if key in fields and fields[key] is not None:
                    base[key] = int(bool(fields[key]))

            conn.execute(
                """
                INSERT INTO monthly_account_checks (
                    target_ym, user_id, check_state, reason,
                    expiry_date, expiry_state, penalty_status, penalty_state,
                    login_state, error_detail, reserve_for_night, manual_excluded,
                    checked_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(target_ym, user_id) DO UPDATE SET
                    check_state=excluded.check_state,
                    reason=excluded.reason,
                    expiry_date=excluded.expiry_date,
                    expiry_state=excluded.expiry_state,
                    penalty_status=excluded.penalty_status,
                    penalty_state=excluded.penalty_state,
                    login_state=excluded.login_state,
                    error_detail=excluded.error_detail,
                    reserve_for_night=excluded.reserve_for_night,
                    manual_excluded=excluded.manual_excluded,
                    checked_at=excluded.checked_at,
                    updated_at=excluded.updated_at
                """,
                (
                    ym,
                    uid,
                    base["check_state"],
                    base["reason"],
                    base["expiry_date"],
                    base["expiry_state"],
                    base["penalty_status"],
                    base["penalty_state"],
                    base["login_state"],
                    base["error_detail"],
                    int(bool(base["reserve_for_night"])),
                    int(bool(base["manual_excluded"])),
                    base["checked_at"],
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM monthly_account_checks WHERE target_ym = ? AND user_id = ?",
                (ym, uid),
            ).fetchone()
            return dict(row)

    # === Roster Write-Back Queue ===
    def enqueue_writeback(self, user_id, field_name, old_sheet_value, new_value, source_checked_at=""):
        uid = str(user_id).strip()
        fname = str(field_name).strip()
        if fname not in {"expiry_date", "penalty_status"}:
            raise ValueError(f"不正な書き戻し項目です: {fname}")
        now = now_jst_iso()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE roster_writeback_queue
                SET status = 'superseded', updated_at = ?
                WHERE user_id = ? AND field_name = ?
                  AND status IN ('pending', 'conflict', 'permission_denied', 'uncertain', 'failed')
                """,
                (now, uid, fname),
            )
            cur = conn.execute(
                """
                INSERT INTO roster_writeback_queue (
                    user_id, field_name, old_sheet_value, new_value,
                    source_checked_at, status, detail, target_cell,
                    attempted_at, synced_at, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, 'pending', '名簿への反映待ち', '', '', '', ?, ?)
                """,
                (
                    uid,
                    fname,
                    str(old_sheet_value or ""),
                    str(new_value or ""),
                    str(source_checked_at or now),
                    now,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM roster_writeback_queue WHERE id = ?",
                (cur.lastrowid,),
            ).fetchone()
            return dict(row)

    def list_writeback_items(self, status=None, include_superseded=False):
        with self._connect() as conn:
            sql = (
                "SELECT w.*, COALESCE(a.owner_name, '') AS owner_name "
                "FROM roster_writeback_queue w "
                "LEFT JOIN accounts a ON a.user_id = w.user_id"
            )
            clauses = []
            params = []
            if status is not None:
                if isinstance(status, (list, tuple, set)):
                    sts = [str(s) for s in status]
                    placeholders = ", ".join("?" for _ in sts)
                    clauses.append(f"w.status IN ({placeholders})")
                    params.extend(sts)
                else:
                    clauses.append("w.status = ?")
                    params.append(str(status))
            elif not include_superseded:
                clauses.append("w.status != 'superseded'")
            if clauses:
                sql += " WHERE " + " AND ".join(clauses)
            sql += " ORDER BY w.id DESC"
            rows = conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]

    def update_writeback_item(self, item_id, **fields):
        allowed = {
            "old_sheet_value",
            "new_value",
            "status",
            "detail",
            "target_cell",
            "attempted_at",
            "synced_at",
        }
        updates = {k: str(v or "") for k, v in fields.items() if k in allowed and v is not None}
        if not updates:
            return None
        updates["updated_at"] = now_jst_iso()
        assignments = ", ".join(f"{k} = ?" for k in updates)
        params = list(updates.values()) + [int(item_id)]
        with self._connect() as conn:
            conn.execute(f"UPDATE roster_writeback_queue SET {assignments} WHERE id = ?", params)
            row = conn.execute(
                "SELECT * FROM roster_writeback_queue WHERE id = ?",
                (int(item_id),),
            ).fetchone()
            return dict(row) if row else None

    # === Step 2 Multi-Event Planning Tables ===
    def list_plan_events(self, plan_id):
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM plan_events WHERE plan_id = ? ORDER BY play_date ASC, id ASC",
                (int(plan_id),),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_plan_event(self, event_id):
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM plan_events WHERE id = ?",
                (int(event_id),),
            ).fetchone()
            return dict(row) if row else None

    def create_plan_event(
        self,
        plan_id,
        play_date,
        *,
        event_type="通常練習",
        selected_park_code="",
        desired_courts_17=3,
        desired_courts_19=1,
        memo="",
        legacy_plan_day_id=None,
    ):
        now = now_jst_iso()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO plan_events (
                    plan_id, play_date, event_type, selected_park_code,
                    desired_courts_17, desired_courts_19, memo,
                    legacy_plan_day_id, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(plan_id),
                    str(play_date).strip(),
                    str(event_type or "通常練習").strip() or "通常練習",
                    str(selected_park_code or "").strip(),
                    int(desired_courts_17 if desired_courts_17 is not None else 3),
                    int(desired_courts_19 if desired_courts_19 is not None else 1),
                    str(memo or "").strip(),
                    int(legacy_plan_day_id) if legacy_plan_day_id is not None else None,
                    now,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM plan_events WHERE id = ?",
                (cur.lastrowid,),
            ).fetchone()
            return dict(row)

    def update_plan_event(self, event_id, **fields):
        allowed = {
            "play_date": str,
            "event_type": str,
            "selected_park_code": str,
            "desired_courts_17": int,
            "desired_courts_19": int,
            "memo": str,
        }
        updates = {}
        for k, caster in allowed.items():
            if k in fields and fields[k] is not None:
                val = fields[k]
                updates[k] = caster(val).strip() if caster is str else int(val)
        if not updates:
            return self.get_plan_event(event_id)
        updates["updated_at"] = now_jst_iso()
        assignments = ", ".join(f"{k} = ?" for k in updates)
        params = list(updates.values()) + [int(event_id)]
        with self._connect() as conn:
            conn.execute(f"UPDATE plan_events SET {assignments} WHERE id = ?", params)
            row = conn.execute(
                "SELECT * FROM plan_events WHERE id = ?",
                (int(event_id),),
            ).fetchone()
            return dict(row) if row else None

    def delete_plan_event(self, event_id):
        with self._connect() as conn:
            conn.execute("DELETE FROM plan_events WHERE id = ?", (int(event_id),))

    def list_plan_slot_votes(self, plan_id):
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM plan_slot_votes WHERE plan_id = ? ORDER BY play_date ASC, slot_row ASC, park_code ASC",
                (int(plan_id),),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_plan_slot_vote(self, plan_id, play_date, park_code, slot_row):
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM plan_slot_votes
                WHERE plan_id = ? AND play_date = ? AND park_code = ? AND slot_row = ?
                """,
                (int(plan_id), str(play_date).strip(), str(park_code or "").strip(), int(slot_row)),
            ).fetchone()
            return dict(row) if row else None

    def upsert_plan_slot_vote(
        self,
        plan_id,
        play_date,
        park_code,
        slot_row,
        *,
        planned_votes=...,
        source=None,
        votes_updated_at=None,
        saved_votes=...,
        needs_reconfirm=None,
        reconfirm_reason=None,
    ):
        now = now_jst_iso()
        pd = str(play_date).strip()
        pk = str(park_code or "").strip()
        sr = int(slot_row)
        with self._connect() as conn:
            existing = conn.execute(
                """
                SELECT * FROM plan_slot_votes
                WHERE plan_id = ? AND play_date = ? AND park_code = ? AND slot_row = ?
                """,
                (int(plan_id), pd, pk, sr),
            ).fetchone()
            cur = dict(existing) if existing else {}
            resolved_votes = cur.get("planned_votes") if planned_votes is ... else planned_votes
            resolved_saved = cur.get("saved_votes") if saved_votes is ... else saved_votes
            resolved_source = str(source if source is not None else cur.get("source", "")).strip()
            resolved_v_ts = str(
                votes_updated_at if votes_updated_at is not None else cur.get("votes_updated_at", "")
            ).strip()
            resolved_reconfirm = int(
                bool(needs_reconfirm) if needs_reconfirm is not None else cur.get("needs_reconfirm", 0)
            )
            resolved_reason = str(
                reconfirm_reason if reconfirm_reason is not None else cur.get("reconfirm_reason", "")
            ).strip()
            conn.execute(
                """
                INSERT INTO plan_slot_votes (
                    plan_id, play_date, park_code, slot_row,
                    planned_votes, source, votes_updated_at, saved_votes,
                    needs_reconfirm, reconfirm_reason, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(plan_id, play_date, park_code, slot_row) DO UPDATE SET
                    planned_votes=excluded.planned_votes,
                    source=excluded.source,
                    votes_updated_at=excluded.votes_updated_at,
                    saved_votes=excluded.saved_votes,
                    needs_reconfirm=excluded.needs_reconfirm,
                    reconfirm_reason=excluded.reconfirm_reason,
                    updated_at=excluded.updated_at
                """,
                (
                    int(plan_id),
                    pd,
                    pk,
                    sr,
                    None if resolved_votes is None else int(resolved_votes),
                    resolved_source,
                    resolved_v_ts,
                    None if resolved_saved is None else int(resolved_saved),
                    resolved_reconfirm,
                    resolved_reason,
                    now,
                ),
            )
            row = conn.execute(
                """
                SELECT * FROM plan_slot_votes
                WHERE plan_id = ? AND play_date = ? AND park_code = ? AND slot_row = ?
                """,
                (int(plan_id), pd, pk, sr),
            ).fetchone()
            return dict(row)

    def delete_plan_slot_vote(self, plan_id, play_date, park_code, slot_row=None):
        with self._connect() as conn:
            if slot_row is None:
                conn.execute(
                    "DELETE FROM plan_slot_votes WHERE plan_id = ? AND play_date = ? AND park_code = ?",
                    (int(plan_id), str(play_date).strip(), str(park_code or "").strip()),
                )
            else:
                conn.execute(
                    "DELETE FROM plan_slot_votes WHERE plan_id = ? AND play_date = ? AND park_code = ? AND slot_row = ?",
                    (int(plan_id), str(play_date).strip(), str(park_code or "").strip(), int(slot_row)),
                )

    def list_plan_park_counts(self, plan_id, phase="evening"):
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM plan_park_counts
                WHERE plan_id = ? AND phase = ?
                ORDER BY play_date ASC, park_code ASC, slot_row ASC
                """,
                (int(plan_id), str(phase or "evening")),
            ).fetchall()
            return [dict(r) for r in rows]

    def upsert_plan_park_count(
        self,
        plan_id,
        target_ym,
        play_date,
        park_code,
        slot_row,
        phase="evening",
        *,
        total_count=...,
        fetch_status="unfetched",
        fetched_at="",
        site_total_courts=None,
        error_detail="",
    ):
        now = now_jst_iso()
        pd = str(play_date).strip()
        pk = str(park_code or "").strip()
        sr = int(slot_row)
        ph = str(phase or "evening").strip()
        with self._connect() as conn:
            existing = conn.execute(
                """
                SELECT * FROM plan_park_counts
                WHERE plan_id = ? AND play_date = ? AND park_code = ? AND slot_row = ? AND phase = ?
                """,
                (int(plan_id), pd, pk, sr, ph),
            ).fetchone()
            cur = dict(existing) if existing else {}
            prev_count = cur.get("prev_total_count")
            prev_at = cur.get("prev_fetched_at", "")
            if cur.get("fetch_status") == "ok" and cur.get("total_count") is not None:
                if fetch_status != "ok" or (total_count is not ... and total_count != cur.get("total_count")):
                    prev_count = cur.get("total_count")
                    prev_at = cur.get("fetched_at", "")
            resolved_count = cur.get("total_count") if total_count is ... else total_count
            conn.execute(
                """
                INSERT INTO plan_park_counts (
                    plan_id, target_ym, play_date, park_code, slot_row, phase,
                    total_count, fetch_status, fetched_at,
                    prev_total_count, prev_fetched_at, site_total_courts,
                    error_detail, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(plan_id, play_date, park_code, slot_row, phase) DO UPDATE SET
                    total_count=excluded.total_count,
                    fetch_status=excluded.fetch_status,
                    fetched_at=excluded.fetched_at,
                    prev_total_count=excluded.prev_total_count,
                    prev_fetched_at=excluded.prev_fetched_at,
                    site_total_courts=excluded.site_total_courts,
                    error_detail=excluded.error_detail,
                    updated_at=excluded.updated_at
                """,
                (
                    int(plan_id),
                    str(target_ym).strip(),
                    pd,
                    pk,
                    sr,
                    ph,
                    None if resolved_count is None else int(resolved_count),
                    str(fetch_status or "unfetched"),
                    str(fetched_at or ""),
                    None if prev_count is None else int(prev_count),
                    str(prev_at or ""),
                    None if site_total_courts is None else int(site_total_courts),
                    str(error_detail or ""),
                    now,
                ),
            )
            row = conn.execute(
                """
                SELECT * FROM plan_park_counts
                WHERE plan_id = ? AND play_date = ? AND park_code = ? AND slot_row = ? AND phase = ?
                """,
                (int(plan_id), pd, pk, sr, ph),
            ).fetchone()
            return dict(row)

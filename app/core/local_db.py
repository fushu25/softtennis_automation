"""ローカル完結運用のための SQLite データベース層。"""

import json
import os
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
                """
            )
            count = conn.execute("SELECT COUNT(*) FROM parks").fetchone()[0]
            if count == 0:
                conn.executemany(
                    """
                    INSERT INTO parks (code, name, bname, iname, total_courts, counts_enabled)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    DEFAULT_PARKS,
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
    def list_accounts(self, active_only=False):
        with self._connect() as conn:
            sql = "SELECT * FROM accounts"
            if active_only:
                sql += " WHERE active = 1"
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
    ):
        uid = str(user_id).strip()
        if not uid:
            raise ValueError("会員番号は必須です。")
        now = now_jst_iso()
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT sort_order, last_checked_at FROM accounts WHERE user_id = ?",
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
            resolved_checked = (
                last_checked_at
                if last_checked_at is not None
                else (existing["last_checked_at"] if existing is not None else "")
            )
            conn.execute(
                """
                INSERT INTO accounts (
                    user_id, owner_name, password, active, reserve_for_night,
                    penalty_status, expiry_date, last_checked_at, sort_order, notes, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    str(resolved_checked or "").strip(),
                    resolved_order,
                    str(notes or "").strip(),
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
                    sort_order=existing["sort_order"],
                    last_checked_at=item.get("last_checked_at", existing["last_checked_at"]),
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

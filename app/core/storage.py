"""ローカル SQLite と既存 Google Sheets を共通インターフェースで扱うストレージ層。"""

import os
from datetime import datetime

from core.account_management import parse_expiry_date, record_site_verification
from core.court_planning import save_park_counts_for_month
from core.local_db import LocalDatabase, default_target_ym, now_jst_iso


def get_storage_mode(config=None):
    if config is not None:
        mode = str(getattr(config, "storage_mode", "") or "").strip().lower()
        if mode in {"sqlite", "sheets"}:
            return mode
    env_mode = os.getenv("LOTTERY_STORAGE", "").strip().lower()
    if env_mode in {"sqlite", "sheets"}:
        return env_mode
    return "sqlite"


def _row_to_result_dict(tool_key, row, row_order):
    cells = [str(c).strip() if c is not None else "" for c in row]
    user_id = cells[0] if len(cells) > 0 else ""

    if tool_key == "apply":
        pref_raw = cells[1] if len(cells) > 1 else "0"
        try:
            pref_index = int(pref_raw)
        except ValueError:
            pref_index = 0
        return {
            "user_id": user_id,
            "pref_index": pref_index,
            "status": cells[2] if len(cells) > 2 else "",
            "col1": cells[3] if len(cells) > 3 else "",
            "col2": cells[4] if len(cells) > 4 else "",
            "col3": "",
            "col4": "",
            "col5": "",
            "col6": "",
            "row_order": row_order,
            "recorded_at": cells[5] if len(cells) > 5 else "",
        }

    if tool_key == "confirm_win":
        return {
            "user_id": user_id,
            "pref_index": 0,
            "status": cells[4] if len(cells) > 4 else "",
            "col1": cells[1] if len(cells) > 1 else "",
            "col2": cells[2] if len(cells) > 2 else "",
            "col3": cells[3] if len(cells) > 3 else "",
            "col4": cells[5] if len(cells) > 5 else "",
            "col5": "",
            "col6": "",
            "row_order": row_order,
            "recorded_at": now_jst_iso(),
        }

    status = ""
    if tool_key == "elect":
        col1 = cells[1] if len(cells) > 1 else ""
        if col1 in {"ログイン不可", "一時停止期間中", "取得失敗", "読取失敗"}:
            status = "SKIP"
        elif col1:
            status = "WIN"
        else:
            status = "UNCONFIRMED"

    return {
        "user_id": user_id,
        "pref_index": 0,
        "status": status,
        "col1": cells[1] if len(cells) > 1 else "",
        "col2": cells[2] if len(cells) > 2 else "",
        "col3": cells[3] if len(cells) > 3 else "",
        "col4": cells[4] if len(cells) > 4 else "",
        "col5": cells[5] if len(cells) > 5 else "",
        "col6": cells[6] if len(cells) > 6 else "",
        "row_order": row_order,
        "recorded_at": now_jst_iso(),
    }


def _result_dict_to_row(tool_key, item, width):
    if tool_key == "apply":
        row = [
            item.get("user_id", ""),
            str(item.get("pref_index", "")),
            item.get("status", ""),
            item.get("col1", ""),
            item.get("col2", ""),
            item.get("recorded_at", ""),
        ]
    elif tool_key == "confirm_win":
        row = [
            item.get("user_id", ""),
            item.get("col1", ""),
            item.get("col2", ""),
            item.get("col3", ""),
            item.get("status", ""),
            item.get("col4", ""),
        ]
    else:
        row = [
            item.get("user_id", ""),
            item.get("col1", ""),
            item.get("col2", ""),
            item.get("col3", ""),
            item.get("col4", ""),
            item.get("col5", ""),
            item.get("col6", ""),
        ]
    if width:
        row = row[:width] + [""] * max(0, width - len(row))
    return row


class LocalDBStorageClient:
    """SheetsClient 互換インターフェースで SQLite へ読み書きするクライアント。"""

    def __init__(self, config, output_header=None, *, tool_key="", db=None):
        self.config = config
        self.output_header = list(output_header) if output_header else []
        self.tool_key = tool_key or getattr(config, "tool_key", "") or ""
        self.target_ym = getattr(config, "target_ym", "") or default_target_ym()
        self.alloc_phase = getattr(config, "alloc_phase", "all") or "all"
        db_path = getattr(config, "db_path", None)
        self.db = db or LocalDatabase(db_path)
        self._limit_synced_uids = set()

    def _progress_key(self):
        return f"{self.tool_key}:{self.target_ym}"

    def _sync_account_limit_from_rows(self, rows, *, target_ym=None, from_progress=False):
        if self.tool_key != "limit":
            return
        ym = target_ym or self.target_ym
        for row in rows:
            if not row:
                continue
            user_id = str(row[0]).strip()
            if not user_id:
                continue
            raw_penalty = str(row[1]).strip() if len(row) > 1 else ""
            raw_expiry = str(row[2]).strip() if len(row) > 2 else ""

            if not from_progress:
                if user_id in self._limit_synced_uids:
                    continue
                existing_mc = self.db.get_monthly_check(ym, user_id)
                if existing_mc and existing_mc.get("checked_at"):
                    # append_progress_rows で既に今回の確認結果を記録済みの場合は二重キューを防ぐ。
                    same_pen = str(existing_mc.get("penalty_status", "") or "").strip() == raw_penalty
                    same_exp = str(existing_mc.get("expiry_date", "") or "").strip() == raw_expiry
                    if same_pen and same_exp and existing_mc.get("login_state") == "ok":
                        continue
            else:
                self._limit_synced_uids.add(user_id)

            if raw_penalty == "ERROR":
                record_site_verification(
                    self.db,
                    user_id,
                    target_ym=ym,
                    login_state="error",
                    expiry_state="failed",
                    penalty_state="failed",
                    error_detail="確認中にエラーが発生しました",
                )
                continue

            if not raw_expiry and (
                raw_penalty == "ログイン不可"
                or "誤っています" in raw_penalty
                or "利用者番号は無効" in raw_penalty
            ):
                record_site_verification(
                    self.db,
                    user_id,
                    target_ym=ym,
                    login_state="login_failed",
                    expiry_state="unverified",
                    penalty_state="unverified",
                    error_detail=raw_penalty,
                )
                continue

            parsed_exp = parse_expiry_date(raw_expiry)
            expiry_state = "ok" if parsed_exp is not None else "failed"
            # LimitBrowser がページ到達して返した "" は「停止なし」だが、表読取失敗時は両方空になり得る。
            penalty_state = "ok"
            error_detail = ""
            if expiry_state != "ok":
                error_detail = "有効期限を読み取れませんでした（要確認）"
                if not raw_penalty:
                    penalty_state = "failed"
                    error_detail = "期限・ペナルティ画面の読み取りに失敗しました"

            record_site_verification(
                self.db,
                user_id,
                target_ym=ym,
                login_state="ok",
                expiry_state=expiry_state,
                expiry_value=raw_expiry,
                penalty_state=penalty_state,
                penalty_value=raw_penalty,
                error_detail=error_detail,
            )

    def read_input_rows(self):
        if self.tool_key == "limit":
            explicit_raw = os.getenv("LOTTERY_TARGET_USER_IDS", "").strip()
            if explicit_raw:
                uids = [u.strip() for u in explicit_raw.split(",") if u.strip()]
                return [[uid] for uid in uids]
            scope = os.getenv("LOTTERY_LIMIT_SCOPE", "").strip().lower()
            if scope == "monthly_step1":
                self.db.ensure_monthly_checks(self.target_ym)
                checks = self.db.list_monthly_checks(self.target_ym)
                return [
                    [c["user_id"]]
                    for c in checks
                    if c.get("check_state") in {"unverified", "needs_review"}
                    and not int(c.get("manual_excluded", 0) or 0)
                ]
            accounts = self.db.list_accounts(in_roster_only=True)
            return [[acc["user_id"]] for acc in accounts]
        if self.tool_key == "apply":
            plan = self.db.get_or_create_plan(self.target_ym)
            strict_mode = os.getenv("LOTTERY_WORKFLOW_STRICT", "").strip() == "1" or bool(
                os.getenv("LOTTERY_ALLOC_VERSION", "").strip()
            )
            if strict_mode:
                from core.court_allocation import get_step3_state
                from core.court_execution import _check_step3_staleness, _safe_json_loads
                from core.planner import date_to_grid_position

                ver_raw = os.getenv("LOTTERY_ALLOC_VERSION", "").strip()
                ver_num = int(ver_raw) if ver_raw.isdigit() else None
                ver_rec = self.db.get_latest_allocation_version(plan["id"], ver_num)
                if not ver_rec:
                    return []
                parks = self.db.get_parks_by_code()
                reserved_night = set(
                    ver_rec.get("reserved_night_user_ids")
                    or _safe_json_loads(ver_rec.get("reserved_night_user_ids_json"), [])
                )
                sendable_phases = {"evening", "night"} if self.alloc_phase == "all" else {self.alloc_phase}
                if "evening" in sendable_phases:
                    step3_state = get_step3_state(self.db, self.target_ym, auto_init=False)
                    committed, _, _, stale_reasons = _check_step3_staleness(plan, step3_state)
                    if not committed or stale_reasons:
                        sendable_phases.discard("evening")
                if not sendable_phases:
                    return []

                ops = self.db.list_workflow_ops(plan["id"], include_superseded=False)
                sending_ops = [
                    op
                    for op in ops
                    if op.get("phase") in sendable_phases
                    and op.get("status") == "sending"
                    and not (op.get("phase") == "evening" and op.get("user_id") in reserved_night)
                ]
                exec_env = os.getenv("LOTTERY_EXECUTION_ID", "").strip()
                if exec_env:
                    sendable_ops = [
                        op for op in sending_ops
                        if str(op.get("active_execution_id") or "").strip() == exec_env
                    ]
                else:
                    exec_ids = {
                        str(op.get("active_execution_id") or "").strip()
                        for op in sending_ops
                        if str(op.get("active_execution_id") or "").strip()
                    }
                    if len(exec_ids) == 1:
                        only_exec = next(iter(exec_ids))
                        sendable_ops = [
                            op for op in sending_ops
                            if str(op.get("active_execution_id") or "").strip() == only_exec
                        ]
                    else:
                        sendable_ops = []
                if not sendable_ops:
                    return []

                grouped = {}
                order = []
                for op in sendable_ops:
                    uid = str(op["user_id"]).strip()
                    if uid not in grouped:
                        grouped[uid] = {}
                        order.append(uid)
                    pref = int(op.get("pref_index", 1) or 1)
                    if pref not in (1, 2):
                        pref = 2 if 1 in grouped[uid] else 1
                    pk = str(op.get("park_code", "")).strip()
                    park = parks.get(pk, {})
                    if op.get("play_date"):
                        wo, ci = date_to_grid_position(op["play_date"])
                    else:
                        wo, ci = 0, 0
                    grouped[uid][pref] = {
                        "week_offset": wo,
                        "col_index": ci,
                        "slot_row": int(op.get("slot_row", 5) or 5),
                        "bname": str(park.get("bname") or ""),
                        "iname": str(park.get("iname") or ""),
                    }
                rows = []
                for uid in order:
                    row = [uid] + [""] * 10
                    for pref_index, alloc in grouped[uid].items():
                        if pref_index not in (1, 2):
                            continue
                        offset = 0 if pref_index == 1 else 5
                        row[1 + offset] = str(alloc["week_offset"])
                        row[2 + offset] = str(alloc["col_index"])
                        row[3 + offset] = str(alloc["slot_row"])
                        row[4 + offset] = str(alloc["bname"])
                        row[5 + offset] = str(alloc["iname"])
                    rows.append(row)
                return rows

            allocs = self.db.list_allocations(plan["id"], phase=self.alloc_phase)
            grouped = {}
            order = []
            for alloc in allocs:
                uid = str(alloc["user_id"]).strip()
                if uid not in grouped:
                    grouped[uid] = {}
                    order.append(uid)
                grouped[uid][int(alloc["pref_index"])] = alloc

            rows = []
            for uid in order:
                row = [uid] + [""] * 10
                for pref_index, alloc in grouped[uid].items():
                    if pref_index not in (1, 2):
                        continue
                    offset = 0 if pref_index == 1 else 5
                    row[1 + offset] = str(alloc["week_offset"])
                    row[2 + offset] = str(alloc["col_index"])
                    row[3 + offset] = str(alloc["slot_row"])
                    row[4 + offset] = str(alloc["bname"])
                    row[5 + offset] = str(alloc["iname"])
                rows.append(row)
            return rows

        if self.tool_key == "confirm_win":
            if os.getenv("LOTTERY_WORKFLOW_STRICT", "").strip() == "1":
                plan = self.db.get_or_create_plan(self.target_ym)
                outcomes = self.db.list_lottery_outcomes(plan["id"])
                win_users = []
                seen = set()
                for o in outcomes:
                    uid = str(o.get("user_id", "")).strip()
                    if o.get("result_status") == "won" and int(o.get("selected", 0) or 0) == 1 and uid and uid not in seen:
                        seen.add(uid)
                        win_users.append([uid])
                return win_users
            elect_rows = self.db.list_tool_results("elect", self.target_ym)
            if elect_rows:
                win_users = []
                seen = set()
                for item in elect_rows:
                    uid = str(item.get("user_id", "")).strip()
                    col1 = str(item.get("col1", "")).strip()
                    if not uid or uid in seen:
                        continue
                    if col1 and col1 not in {"ログイン不可", "一時停止期間中"}:
                        seen.add(uid)
                        win_users.append([uid])
                return win_users

        accounts = self.db.list_accounts(active_only=True)
        return [[acc["user_id"]] for acc in accounts]

    def load_output_rows(self):
        width = len(self.output_header)
        rows = self.db.list_tool_results(self.tool_key, self.target_ym)
        return [_result_dict_to_row(self.tool_key, item, width) for item in rows]

    def ensure_output_header(self, header=None):
        if header and not self.output_header:
            self.output_header = list(header)

    def append_output_rows(self, rows):
        if not rows:
            return
        existing = self.db.list_tool_results(self.tool_key, self.target_ym)
        start_order = len(existing) + 1
        items = [
            _row_to_result_dict(self.tool_key, row, start_order + idx)
            for idx, row in enumerate(rows)
        ]
        self.db.append_tool_results(self.tool_key, self.target_ym, items)
        self._sync_account_limit_from_rows(rows)
        self._sync_apply_outcomes(rows, with_row_index=False)
        self._sync_workflow_observations()

    def _sync_apply_outcomes(self, rows, *, with_row_index=False):
        if self.tool_key != "apply" or not rows:
            return
        strict_mode = os.getenv("LOTTERY_WORKFLOW_STRICT", "").strip() == "1" or bool(
            os.getenv("LOTTERY_ALLOC_VERSION", "").strip()
        )
        if not strict_mode:
            return
        plan = self.db.get_or_create_plan(self.target_ym)
        if plan.get("month_closed_at"):
            return
        from core.court_execution import record_evening_op_outcome
        from core.court_readjustment import record_night_op_outcome

        status_map = {
            "DONE": "completed_screen",
            "SKIP": "skipped",
            "ERROR": "retryable",
            "UNKNOWN": "unknown",
        }
        exec_env = os.getenv("LOTTERY_EXECUTION_ID", "").strip()
        target_phases = {"evening", "night"} if self.alloc_phase == "all" else {self.alloc_phase}
        ops = self.db.list_workflow_ops(plan["id"], include_superseded=False)
        sending_by_key = {}
        for op in ops:
            if op.get("phase") not in target_phases or op.get("status") != "sending":
                continue
            active_exec = str(op.get("active_execution_id") or "").strip()
            if exec_env and active_exec != exec_env:
                continue
            key = (str(op.get("user_id", "")).strip(), int(op.get("pref_index", 0) or 0))
            sending_by_key[key] = op

        for raw in rows:
            cells = list(raw[1:]) if with_row_index else list(raw)
            if len(cells) < 3:
                continue
            uid = str(cells[0]).strip()
            try:
                pref_idx = int(str(cells[1]).strip())
            except Exception:
                continue
            raw_status = str(cells[2]).strip()
            outcome = status_map.get(raw_status)
            if not uid or not outcome:
                continue
            op = sending_by_key.get((uid, pref_idx))
            if not op:
                continue
            memo = str(cells[4]).strip() if len(cells) > 4 else ""
            exec_ref = exec_env or str(op.get("active_execution_id") or "").strip()
            if op.get("phase") == "evening":
                record_evening_op_outcome(
                    self.db,
                    self.target_ym,
                    op["op_uid"],
                    outcome=outcome,
                    execution_id=exec_ref,
                    error=memo,
                )
            elif op.get("phase") == "night":
                record_night_op_outcome(
                    self.db,
                    self.target_ym,
                    op["op_uid"],
                    outcome=outcome,
                    execution_id=exec_ref,
                    error=memo,
                )

    def mark_apply_submitting(self, user_id, pref_index, note="送信実行開始"):
        if self.tool_key != "apply":
            return
        if os.getenv("LOTTERY_WORKFLOW_STRICT", "").strip() != "1":
            return
        plan = self.db.get_or_create_plan(self.target_ym)
        if plan.get("month_closed_at"):
            return
        exec_env = os.getenv("LOTTERY_EXECUTION_ID", "").strip()
        target_phases = {"evening", "night"} if self.alloc_phase == "all" else {self.alloc_phase}
        uid = str(user_id).strip()
        pref = int(pref_index)
        for op in self.db.list_workflow_ops(plan["id"], include_superseded=False):
            if op.get("phase") not in target_phases or op.get("status") != "sending":
                continue
            if str(op.get("user_id", "")).strip() != uid or int(op.get("pref_index", 0) or 0) != pref:
                continue
            active_exec = str(op.get("active_execution_id") or "").strip()
            if exec_env and active_exec != exec_env:
                continue
            self.db.mark_op_attempt_submitting(op["op_uid"], exec_env or active_exec, detail=note)

    def mark_apply_stopped_before_submit(self, user_id=None, pref_index=None, note="ユーザー操作により停止"):
        if self.tool_key != "apply":
            return
        if os.getenv("LOTTERY_WORKFLOW_STRICT", "").strip() != "1":
            return
        plan = self.db.get_or_create_plan(self.target_ym)
        if plan.get("month_closed_at"):
            return
        exec_env = os.getenv("LOTTERY_EXECUTION_ID", "").strip()
        target_phases = {"evening", "night"} if self.alloc_phase == "all" else {self.alloc_phase}
        uid_filter = str(user_id).strip() if user_id is not None else None
        pref_filter = int(pref_index) if pref_index is not None else None
        for op in self.db.list_workflow_ops(plan["id"], include_superseded=False):
            if op.get("phase") not in target_phases or op.get("status") != "sending":
                continue
            if uid_filter is not None and str(op.get("user_id", "")).strip() != uid_filter:
                continue
            if pref_filter is not None and int(op.get("pref_index", 0) or 0) != pref_filter:
                continue
            active_exec = str(op.get("active_execution_id") or "").strip()
            if exec_env and active_exec != exec_env:
                continue
            latest = self.db.get_latest_op_attempt(op["op_uid"], exec_env or active_exec)
            if latest and str(latest.get("status") or "").strip() == "submitting":
                continue
            ok_cas, _ = self.db.transition_workflow_op_status(
                op["op_uid"],
                ["sending"],
                "stopped",
                execution_id=exec_env or active_exec,
                expected_execution_id=exec_env or None,
                last_error=note,
            )
            if ok_cas:
                self.db.finish_op_attempt(op["op_uid"], exec_env or active_exec, status="stopped", detail=note)

    def _sync_workflow_observations(self):
        if self.tool_key not in {"applied_list", "elect", "reserve"}:
            return
        from core.court_execution import sync_tool_results_to_observations

        sync_tool_results_to_observations(self.db, self.target_ym, self.tool_key, force=True)

    def replace_output_rows(self, rows, header=None):
        if header and not self.output_header:
            self.output_header = list(header)
        items = [
            _row_to_result_dict(self.tool_key, row, idx + 1)
            for idx, row in enumerate(rows)
        ]
        self.db.replace_tool_results(self.tool_key, self.target_ym, items)
        self._sync_account_limit_from_rows(rows)
        self._sync_apply_outcomes(rows, with_row_index=False)
        self._sync_workflow_observations()

    def ensure_progress_header(self, header=None):
        return None

    def load_progress_rows(self):
        return self.db.load_progress_rows(self._progress_key())

    def append_progress_rows(self, rows, header=None):
        self.db.append_progress_rows(self._progress_key(), rows)
        if self.tool_key == "limit" and rows:
            # 行番号付き [row_index, user_id, penalty, expiry] から本体を取り出して即時保存する。
            stripped = [list(r[1:]) if len(r) > 1 else list(r) for r in rows]
            self._sync_account_limit_from_rows(stripped, from_progress=True)
        elif self.tool_key == "apply" and rows:
            self._sync_apply_outcomes(rows, with_row_index=True)

    def delete_progress_sheet(self):
        self.db.clear_progress_rows(self._progress_key())


class LocalCountsStorageClient:
    """申込数取得.py が SQLite の monthly_plans / plan_days を読み書きするアダプター。"""

    def __init__(self, config, *, db=None):
        self.config = config
        self.target_ym = getattr(config, "target_ym", "") or default_target_ym()
        self.db = db or LocalDatabase(getattr(config, "db_path", None))

    def get_login_info(self):
        plan = self.db.get_or_create_plan(self.target_ym)
        uid = str(plan.get("counts_login_user_id", "") or "").strip()
        pw = str(plan.get("counts_login_password", "") or "").strip()
        if not uid:
            accounts = self.db.list_accounts(active_only=True)
            if accounts:
                uid = str(accounts[0]["user_id"]).strip()
        if uid and not pw:
            acc = self.db.get_account(uid)
            if acc:
                pw = str(acc.get("password", "") or "").strip()
        if not pw:
            pw = str(getattr(self.config, "password", "") or os.getenv("LOTTERY_PASSWORD", "")).strip()
        return uid, pw

    def get_target_dates(self, mode):
        plan = self.db.get_or_create_plan(self.target_ym)
        day_dates = {d["play_date"] for d in self.db.list_plan_days(plan["id"]) if d.get("play_date")}
        ev_dates_tbl = {e["play_date"] for e in self.db.list_plan_events(plan["id"]) if e.get("play_date")}
        dates = sorted(day_dates | ev_dates_tbl)
        evening_dates = dates if mode in {"evening", "both"} else []
        night_dates = dates if mode in {"night", "both"} else []
        return evening_dates, night_dates

    def save_counts(self, mode, evening_dates, night_dates, sarue_counts, hikari_counts, missing_label):
        from tools.counts_support import md_key, parse_md

        plan = self.db.get_or_create_plan(self.target_ym)
        try:
            ym_year, ym_month = (int(x) for x in str(self.target_ym).split("-", 1))
        except Exception:
            ym_year, ym_month = None, None

        def _to_int_or_none(value):
            if value is None or value == missing_label or value == "":
                return None
            try:
                return int(value)
            except (TypeError, ValueError):
                return None

        def _save_phase(phase, date_values):
            existing_day_dates = {
                str(d.get("play_date") or "").strip()
                for d in self.db.list_plan_days(plan["id"])
                if d.get("play_date")
            }
            park_records = []
            for raw_date in date_values:
                md = parse_md(raw_date)
                if not md:
                    continue
                if ym_month is not None and md[0] != ym_month:
                    continue
                key = md_key(*md)
                s17 = _to_int_or_none(sarue_counts.get(f"{key}_1700"))
                s19 = _to_int_or_none(sarue_counts.get(f"{key}_1900"))
                h17 = _to_int_or_none(hikari_counts.get(f"{key}_1700"))
                h19 = _to_int_or_none(hikari_counts.get(f"{key}_1900"))
                counts = {
                    "sarue_17": s17,
                    "sarue_19": s19,
                    "hikari_17": h17,
                    "hikari_19": h19,
                }
                if ym_year is not None and len(str(raw_date)) >= 10 and str(raw_date).strip() in existing_day_dates:
                    self.db.save_day_counts(plan["id"], raw_date, phase, counts)
                for pk, sr, val in (
                    ("sarue", 5, s17),
                    ("sarue", 6, s19),
                    ("hikari", 5, h17),
                    ("hikari", 6, h19),
                ):
                    park_records.append(
                        {
                            "play_date": raw_date,
                            "park_code": pk,
                            "slot_row": sr,
                            "total_count": val,
                            "fetch_status": "ok" if val is not None else "failed",
                        }
                    )
            if park_records:
                save_park_counts_for_month(self.db, self.target_ym, phase, park_records)

        if mode in {"evening", "both"}:
            _save_phase("evening", evening_dates)
        if mode in {"night", "both"}:
            _save_phase("night", night_dates)


def create_storage_client(config, output_header=None, *, tool_key=""):
    if get_storage_mode(config) == "sheets":
        from core.lottery_sheets import SheetsClient

        return SheetsClient(config, output_header)
    return LocalDBStorageClient(config, output_header, tool_key=tool_key)

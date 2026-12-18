"""本番環境・実スプレッドシート・実サイトから完全に隔離された仮データ検証モード。"""

import calendar
import datetime
import json
import os
import queue
import shutil
import threading
import time
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import core.account_management as account_management
from core.account_management import parse_expiry_date, record_site_verification
from core.court_execution import (
    get_step4_state as build_step4_state,
    record_evening_op_outcome,
    save_site_observations,
    start_evening_submission,
)
from core.court_planning import save_park_counts_for_month
from core.court_readjustment import (
    get_step7_state as build_step7_state,
    record_night_op_outcome,
    start_night_submission,
)
from core.court_results import (
    get_step10_state as build_step10_state,
    record_win_confirmation,
)
from core.local_db import LocalDatabase, default_target_ym, now_jst_iso
from core.planner import TIME_SLOT_LABELS
from launcher_core.constants import DEFAULT_DB_PATH, SETTINGS_DEFAULTS
from launcher_core.settings_store import coerce_settings
from launcher_core.web_api import WebLauncherAPI
from tool_registry import TOOL_REGISTRY
from version import APP_VERSION


DEMO_ROOT = DEFAULT_DB_PATH.parent / "demo_sandbox"
DEMO_SPREADSHEET_ID = "demo-mock-roster"
DEMO_SPREADSHEET_TITLE = "【仮データ】ソフトテニス部 抽選名簿（デモ）"
DEMO_TAB_NAME = "固定名簿（デモ）"

_DEMO_MEMBERS = [
    ("8001", "佐藤 翔太", "高橋 紹介", 195, ""),
    ("8002", "鈴木 陽菜", "高橋 紹介", 200, ""),
    ("8003", "高橋 蓮", "伊藤 紹介", 205, ""),
    ("8004", "田中 美咲", "伊藤 紹介", 210, ""),
    ("8005", "渡辺 健太", "中村 紹介", 185, ""),
    ("8006", "伊藤 結衣", "中村 紹介", 220, ""),
    ("8007", "山本 大輝", "高橋 紹介", 190, ""),
    ("8008", "中村 さくら", "伊藤 紹介", 215, ""),
    ("8009", "小林 悠真", "斎藤 紹介", 180, ""),
    ("8010", "加藤 凛", "斎藤 紹介", 225, ""),
    ("8011", "吉田 颯太", "高橋 紹介", 200, ""),
    ("8012", "山田 葵", "中村 紹介", 230, ""),
    ("8013", "佐々木 陸", "斎藤 紹介", 195, ""),
    ("8014", "山口 七海", "伊藤 紹介", 240, ""),
    ("8015", "木村 優斗", "高橋 紹介", 9, ""),
    ("8016", "林 拓海", "中村 紹介", -12, ""),
    ("8017", "清水 健太", "斎藤 紹介", 180, "一時停止中"),
    ("8018", "山崎 美羽", "伊藤 紹介", 210, ""),
]


def demo_today_for_ym(target_ym=None):
    """対象利用月に対する申込期間内（前月5日 JST）の日付を返す。"""
    ym = str(target_ym or default_target_ym()).strip()
    try:
        year_s, month_s = ym.split("-", 1)
        year, month = int(year_s), int(month_s)
        if month == 1:
            return datetime.date(year - 1, 12, 5)
        return datetime.date(year, month - 1, 5)
    except Exception:
        return datetime.date(2026, 12, 5)


def _fmt_slash(d):
    return f"{d.year:04d}/{d.month:02d}/{d.day:02d}"


def _build_initial_demo_site_state(demo_today):
    roster_rows = [["会員番号", "名前", "有効期限", "ペナルティ", "紹介者"]]
    site_accounts = {}
    for uid, name, ref, offset_days, pen in _DEMO_MEMBERS:
        exp_date = demo_today + datetime.timedelta(days=offset_days)
        exp_str = _fmt_slash(exp_date)
        site_accounts[uid] = {
            "owner_name": name,
            "expiry_value": exp_str,
            "penalty_value": pen,
            "login_state": "ok",
        }
        # 8018 は名簿上の有効期限を空欄にしておき、①確認後に書き戻し発生を再現する
        sheet_exp = "" if uid == "8018" else exp_str
        roster_rows.append([uid, name, sheet_exp, pen, ref])

    return {
        "demo_today": demo_today.isoformat(),
        "roster_title": DEMO_SPREADSHEET_TITLE,
        "roster_tab": DEMO_TAB_NAME,
        "roster_rows": roster_rows,
        "site_accounts": site_accounts,
        "applications": {},
    }


def _parse_a1_coord(a1_cell):
    cell = str(a1_cell or "").strip().upper()
    letters = "".join(ch for ch in cell if ch.isalpha())
    digits = "".join(ch for ch in cell if ch.isdigit())
    col_idx = 0
    for ch in letters:
        col_idx = col_idx * 26 + (ord(ch) - ord("A") + 1)
    col_idx = max(0, col_idx - 1)
    row_idx = max(0, int(digits) - 1) if digits else 0
    return row_idx, col_idx


class MockRosterGateway:
    """実 Google Sheets の代わりにローカル JSON の仮名簿を読み書きするゲートウェイ。"""

    def __init__(self, state_loader, state_saver):
        self._load = state_loader
        self._save = state_saver

    def get_spreadsheet_meta(self, spreadsheet_id):
        st = self._load()
        return {
            "title": st.get("roster_title") or DEMO_SPREADSHEET_TITLE,
            "tabs": [st.get("roster_tab") or DEMO_TAB_NAME],
        }

    def read_sheet_values_and_formulas(self, spreadsheet_id, tab_name):
        st = self._load()
        rows = [list(r) for r in (st.get("roster_rows") or [])]
        formulas = [list(r) for r in rows]
        return rows, formulas

    def write_cell(self, spreadsheet_id, tab_name, a1_cell, value):
        st = self._load()
        rows = [list(r) for r in (st.get("roster_rows") or [])]
        r_idx, c_idx = _parse_a1_coord(a1_cell)
        while len(rows) <= r_idx:
            rows.append([])
        while len(rows[r_idx]) <= c_idx:
            rows[r_idx].append("")
        rows[r_idx][c_idx] = str(value)
        st["roster_rows"] = rows
        self._save(st)


class DemoWebLauncherAPI(WebLauncherAPI):
    """本番 DB や実ブラウザ・スプレッドシートに触れない仮データ検証用 API。"""

    def __init__(self, *, reset=False, web_event_mode=False, demo_root=None):
        self.demo_root = Path(demo_root) if demo_root else DEMO_ROOT
        self.demo_root.mkdir(parents=True, exist_ok=True)
        self.demo_db_path = self.demo_root / "demo_court_reserve.db"
        self.demo_settings_path = self.demo_root / "demo_settings.json"
        self.demo_state_path = self.demo_root / "demo_site_state.json"
        self.web_event_mode = bool(web_event_mode)
        self._event_queue = queue.Queue()
        self._state_lock = threading.RLock()
        self._demo_cancel_event = threading.Event()
        self._demo_worker_thread = None

        self._ensure_demo_settings()
        super().__init__()
        self.settings = self._load_demo_settings()
        self.target_ym = "2027-01" if "2027-01" else default_target_ym()
        self.recovery_notice = None

        # DemoWebLauncherAPI 稼働中は判定基準日も仮日付へ揃える
        account_management.today_jst = self._demo_today

        if reset or not self.demo_db_path.exists() or not self.demo_state_path.exists():
            self.reset_demo_data()

    def _demo_today(self):
        return demo_today_for_ym(self.target_ym)

    def _default_demo_settings(self):
        coerced, _ = coerce_settings(
            {
                **SETTINGS_DEFAULTS,
                "storage_mode": "sqlite",
                "db_path": str(self.demo_db_path),
                "password": "DemoPass123!",
                "default_target_ym": "2027-01",
                "roster_sheet_id": DEMO_SPREADSHEET_ID,
                "roster_tab_name": DEMO_TAB_NAME,
            }
        )
        return coerced

    def _load_demo_settings(self):
        if self.demo_settings_path.exists():
            try:
                raw = json.loads(self.demo_settings_path.read_text(encoding="utf-8"))
                merged, err = coerce_settings({**self._default_demo_settings(), **(raw if isinstance(raw, dict) else {})})
                if not err and merged:
                    merged["storage_mode"] = "sqlite"
                    merged["db_path"] = str(self.demo_db_path)
                    return merged
            except Exception:
                pass
        defaults = self._default_demo_settings()
        self.demo_settings_path.write_text(
            json.dumps(defaults, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return defaults

    def _ensure_demo_settings(self):
        self._load_demo_settings()

    def _load_site_state(self):
        with self._state_lock:
            if not self.demo_state_path.exists():
                st = _build_initial_demo_site_state(self._demo_today())
                self.demo_state_path.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")
                return st
            try:
                return json.loads(self.demo_state_path.read_text(encoding="utf-8"))
            except Exception:
                st = _build_initial_demo_site_state(self._demo_today())
                self.demo_state_path.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")
                return st

    def _save_site_state(self, data):
        with self._state_lock:
            self.demo_state_path.write_text(
                json.dumps(data, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

    def _db(self):
        return LocalDatabase(self.demo_db_path)

    def _dispatch_js(self, script):
        if self.web_event_mode:
            self._event_queue.put(script)
            return
        super()._dispatch_js(script)

    def drain_js_events(self):
        events = []
        while True:
            try:
                events.append(self._event_queue.get_nowait())
            except queue.Empty:
                break
        return events

    def reset_demo_data(self):
        """仮 DB と仮サイト状態を初期状態（名簿未同期・0アカウント）へリセットする。"""
        with self._state_lock:
            if self.demo_db_path.exists():
                self.demo_db_path.unlink()
            for suffix in ("-wal", "-shm"):
                sidecar = Path(f"{self.demo_db_path}{suffix}")
                if sidecar.exists():
                    sidecar.unlink()
            self.target_ym = "2027-01"
            self.settings = self._default_demo_settings()
            self.demo_settings_path.write_text(
                json.dumps(self.settings, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            init_state = _build_initial_demo_site_state(self._demo_today())
            self._save_site_state(init_state)

            db = self._db()
            db.save_roster_sync_config(
                spreadsheet_id=DEMO_SPREADSHEET_ID,
                spreadsheet_title=DEMO_SPREADSHEET_TITLE,
                tab_name=DEMO_TAB_NAME,
                column_map_json="{}",
                last_loaded_at="",
                last_error="",
            )
            self.clear_log()
            self.set_progress("完了件数: 0 / 0", 0)
            self.set_status("待機中", "idle")
            return {
                "ok": True,
                "targetYm": self.target_ym,
                "demoToday": self._demo_today().isoformat(),
            }

    def get_initial_state(self):
        base = super().get_initial_state()
        base.update(
            {
                "demoMode": True,
                "demoToday": self._demo_today().isoformat(),
                "demoDbPath": str(self.demo_db_path),
                "needsSetup": False,
            }
        )
        return base

    def _roster_gateway(self):
        return MockRosterGateway(self._load_site_state, self._save_site_state)

    def save_settings(self, settings):
        merged, err = coerce_settings({**self.settings, **(settings if isinstance(settings, dict) else {})})
        if err:
            return {"ok": False, "message": err}
        merged["storage_mode"] = "sqlite"
        merged["db_path"] = str(self.demo_db_path)
        self.demo_settings_path.write_text(
            json.dumps(merged, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        self.settings = merged
        return {"ok": True, "settings": self.settings}

    def check_for_updates(self):
        return {
            "ok": True,
            "has_update": False,
            "latest_version": APP_VERSION,
            "current_version": APP_VERSION,
            "message": "仮データ検証モードでは更新確認を行いません。",
        }

    def install_update(self):
        return {
            "ok": False,
            "message": "仮データ検証モードではアプリ更新を実行できません。",
        }

    def open_fixed_roster_in_browser(self):
        return {
            "ok": False,
            "message": f"仮データ検証モードでは実スプレッドシートを開きません（仮名簿「{DEMO_TAB_NAME}」を使用中です）。",
        }

    def import_from_google_sheets(self):
        return self.sync_fixed_roster(self.target_ym, DEMO_SPREADSHEET_ID, DEMO_TAB_NAME)

    def import_from_roster_sheet(self, sheet_url="", tab_name="", replace_existing=True):
        return self.sync_fixed_roster(self.target_ym, DEMO_SPREADSHEET_ID, DEMO_TAB_NAME)

    def backup_db_dialog(self):
        return {"ok": False, "cancelled": True, "message": "仮データ検証モードではバックアップダイアログを開きません。"}

    def restore_db_dialog(self):
        return {"ok": False, "cancelled": True, "message": "仮データ検証モードでは上書きメニューからリセットできます。"}

    def _sync_site_apps_to_observations_and_results(self, db, ym, include_other_sport=True):
        st = self._load_site_state()
        apps = list((st.get("applications") or {}).get(ym) or [])
        parks_by_code = db.get_parks_by_code()
        accounts = db.list_accounts()
        active_uids = [str(a["user_id"]).strip() for a in accounts if int(a.get("active", 1) or 0)]

        by_user_obs = {}
        apps_by_uid = {}
        for rec in apps:
            uid = str(rec.get("user_id", "")).strip()
            if not uid:
                continue
            apps_by_uid.setdefault(uid, []).append(rec)

        result_rows = []
        ordered_uids = list(dict.fromkeys(active_uids + list(apps_by_uid.keys())))
        for idx, uid in enumerate(ordered_uids, start=1):
            urecs = apps_by_uid.get(uid, [])
            obs_list = [
                {
                    "play_date": r["play_date"],
                    "slot_row": int(r["slot_row"]),
                    "park_code": r["park_code"],
                    "sport": "テニス",
                }
                for r in urecs
            ]
            if include_other_sport and idx == 1 and urecs:
                obs_list.append(
                    {
                        "play_date": urecs[0]["play_date"],
                        "slot_row": 5,
                        "park_code": "sarue",
                        "sport": "野球",
                    }
                )
            by_user_obs[uid] = {"fetch_status": "ok", "records": obs_list}

            flat = []
            for r in urecs[:2]:
                p_name = (parks_by_code.get(r["park_code"]) or {}).get("name") or r["park_code"]
                flat.extend([p_name, r["play_date"], TIME_SLOT_LABELS.get(int(r["slot_row"]), "")])
            while len(flat) < 6:
                flat.append("")
            result_rows.append(
                {
                    "user_id": uid,
                    "pref_index": 0,
                    "status": "OK" if urecs else "NONE",
                    "col1": flat[0],
                    "col2": flat[1],
                    "col3": flat[2],
                    "col4": flat[3],
                    "col5": flat[4],
                    "col6": flat[5],
                    "row_order": idx,
                    "recorded_at": now_jst_iso(),
                }
            )

        obs_stamp = (
            datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))) + datetime.timedelta(seconds=2)
        ).isoformat(timespec="seconds")
        db.replace_tool_results("applied_list", ym, result_rows)
        save_site_observations(db, ym, "applied_list", by_user_obs, observed_at=obs_stamp)

    def mark_night_manual_done(self, target_ym=None, op_uid="", note="サイト上で手動取消・確認済み"):
        res = super().mark_night_manual_done(target_ym, op_uid=op_uid, note=note)
        if res and res.get("ok"):
            ym = str(target_ym or self.target_ym or default_target_ym()).strip()
            db = self._db()
            plan = db.get_or_create_plan(ym)
            ops = [o for o in db.list_workflow_ops(plan["id"], include_superseded=False) if o["op_uid"] == op_uid]
            if ops:
                target_op = ops[0]
                st = self._load_site_state()
                cur_apps = list((st.get("applications") or {}).get(ym) or [])
                kept = [
                    r
                    for r in cur_apps
                    if not (
                        str(r.get("user_id", "")).strip() == str(target_op.get("user_id", "")).strip()
                        and str(r.get("play_date", "")) == str(target_op.get("play_date", ""))
                        and int(r.get("slot_row", 0) or 0) == int(target_op.get("slot_row", 0) or 0)
                        and str(r.get("park_code", "")) == str(target_op.get("park_code", ""))
                    )
                ]
                st.setdefault("applications", {})[ym] = kept
                self._save_site_state(st)
        return res

    def run_tool(self, filename, counts_mode=None, options=None):
        name = self._get_tool_name(filename)
        if not name:
            return {"ok": False, "title": "エラー", "message": "ツールが見つかりません。"}
        if self.running:
            return {"ok": False, "title": "実行中", "message": "既に実行中です。完了までお待ちください。"}

        context = None
        if self._prepared:
            if (
                self._prepared.get("filename") == filename
                and self._prepared.get("counts_mode") == counts_mode
                and self._prepared.get("options") == options
            ):
                context = dict(self._prepared.get("context") or {})
        self._prepared = None
        if not context:
            context = self._resolve_run_context(filename, counts_mode, options=options)
            if not context.get("ok"):
                return context

        tool_key = next((t.get("tool_key", "") for t in TOOL_REGISTRY if t["filename"] == filename), "")
        started_phases = []
        ym = context.get("target_ym") or self.target_ym
        db = self._db()
        if filename == "tools/アカウント期限確認.py":
            t_ids = context.get("target_user_ids") or []
            if t_ids:
                db.clear_tool_results_for_users("limit", ym, t_ids)
        if context.get("fresh_fetch") and tool_key:
            db.clear_progress_rows(f"{tool_key}:{ym}")
        if filename == "tools/抽選申し込み.py" and context.get("workflow_strict"):
            db.clear_progress_rows(f"apply:{ym}")
            phase = context.get("alloc_phase", "evening")
            exec_id = str(context.get("execution_id") or "").strip()
            if phase == "evening":
                st4 = build_step4_state(db, ym, today=self._demo_today())
                if st4.get("blockers"):
                    return {
                        "ok": False,
                        "title": "送信前チェック",
                        "message": st4["blockers"][0],
                    }
                sending_ops = [o for o in (st4.get("ops") or []) if o.get("status") == "sending"]
                if sending_ops:
                    active_execs = {str(o.get("active_execution_id") or "").strip() for o in sending_ops}
                    if exec_id and len(active_execs) == 1 and exec_id in active_execs and not st4.get("has_manual_sending"):
                        pass
                    else:
                        return {
                            "ok": False,
                            "title": "手動記録中または送信中",
                            "message": "送信中（手動記録中を含む）の枠があるため自動実行できません。手動完了後に⑤で照合するか、「途中停止を記録」で停止してください。",
                        }
                else:
                    start_res = start_evening_submission(db, ym, resume_only=bool(st4.get("is_partial_stopped")), mode="site", today=self._demo_today())
                    if not start_res.get("ok"):
                        return {
                            "ok": False,
                            "title": "送信開始できません",
                            "message": start_res.get("message") or "対象枠がありません。",
                        }
                    exec_id = str(start_res.get("execution_id") or "").strip()
                    started_phases.append("evening")
            elif phase == "night":
                st7 = build_step7_state(db, ym, today=self._demo_today())
                if st7.get("blockers"):
                    return {
                        "ok": False,
                        "title": "送信前チェック",
                        "message": st7["blockers"][0],
                    }
                sending_night_ops = [
                    o for o in (st7.get("ops") or [])
                    if o.get("op_type") != "manual_cancel" and o.get("status") == "sending"
                ]
                if sending_night_ops:
                    active_execs = {str(o.get("active_execution_id") or "").strip() for o in sending_night_ops}
                    if exec_id and len(active_execs) == 1 and exec_id in active_execs and not st7.get("has_manual_sending"):
                        pass
                    else:
                        return {
                            "ok": False,
                            "title": "手動記録中または送信中",
                            "message": "送信中（手動記録中を含む）の夜追加枠があるため自動実行できません。完了後に⑦で照合するか、「途中停止を記録」で停止してください。",
                        }
                else:
                    start_res = start_night_submission(db, ym, mode="site", today=self._demo_today())
                    if not start_res.get("ok"):
                        return {
                            "ok": False,
                            "title": "送信開始できません",
                            "message": start_res.get("message") or "送信可能な夜追加枠がありません。",
                        }
                    exec_id = str(start_res.get("execution_id") or "").strip()
                    started_phases.append("night")
            context["execution_id"] = exec_id

        self._stop_kind = None
        self._demo_cancel_event.clear()
        self._active_run_meta = {
            "filename": filename,
            "target_ym": ym,
            "alloc_phase": context.get("alloc_phase", "all"),
            "workflow_strict": bool(context.get("workflow_strict")),
            "execution_id": context.get("execution_id", ""),
            "workflow_step": context.get("workflow_step", ""),
        }
        self._controller_set_running(True, name)

        worker = threading.Thread(
            target=self._run_simulated_tool,
            args=(name, filename, counts_mode, context),
            daemon=True,
        )
        self._demo_worker_thread = worker
        worker.start()
        return {"ok": True}

    def stop_current_run(self):
        if self.running:
            self._stop_kind = "stop"
            self._demo_cancel_event.set()
            return {"ok": True}
        return super().stop_current_run()

    def force_stop_current_run(self):
        if self.running:
            self._stop_kind = "force"
            self._demo_cancel_event.set()
            return {"ok": True}
        return super().force_stop_current_run()

    def _run_simulated_tool(self, name, filename, counts_mode, context):
        rc = 0
        try:
            ym = context.get("target_ym") or self.target_ym
            self.set_status(f"仮実行中: {name}", "running")
            self.set_progress("完了件数: 0 / 1", 0)
            self.append_log(f"[DEMO] {name} ({filename}) を仮データで開始します（対象月: {ym}）")
            time.sleep(0.18)

            if filename == "tools/アカウント期限確認.py":
                self._sim_limit_check(ym, context)
            elif filename == "tools/申込数取得.py":
                self._sim_fetch_counts(ym, counts_mode or "evening")
            elif filename == "tools/抽選申し込み.py":
                self._sim_apply(ym, context)
            elif filename == "tools/申し込み内容確認.py":
                self._sim_applied_list(ym)
            elif filename == "tools/抽選当落.py":
                self._sim_elect(ym)
            elif filename == "tools/当選確定.py":
                self._sim_confirm_win(ym, context)
            elif filename == "tools/予約確認.py":
                self._sim_reserve(ym)

            if self._demo_cancel_event.is_set():
                rc = 130
                self.append_log(f"[DEMO] {name} を停止しました。")
                self.set_status("停止", "idle")
            else:
                self.append_log(f"[DEMO] {name} が正常完了しました。")
                self.set_status("完了", "success")
        except Exception as exc:
            rc = 1
            self.append_log(f"[DEMO ERROR] {exc}\n{traceback.format_exc()}")
            self.set_status("待機中", "idle")
        finally:
            self._controller_set_running(False, None)
            self._on_tool_finished(name, filename, rc)

    def _sim_limit_check(self, ym, context):
        db = self._db()
        st = self._load_site_state()
        site_accounts = st.get("site_accounts") or {}
        t_ids = [str(u).strip() for u in (context.get("target_user_ids") or []) if str(u).strip()]
        l_scope = str(context.get("limit_scope") or "").strip().lower()
        roster_accounts = [a for a in db.list_accounts(in_roster_only=True) if int(a.get("active", 1) or 0)]
        if t_ids:
            t_set = set(t_ids)
            accounts = [a for a in db.list_accounts() if str(a["user_id"]).strip() in t_set]
        elif l_scope == "monthly_step1":
            db.ensure_monthly_checks(ym)
            pending_uids = {
                str(c["user_id"]).strip()
                for c in db.list_monthly_checks(ym)
                if c.get("check_state") in {"unverified", "needs_review"}
                and not int(c.get("manual_excluded", 0) or 0)
            }
            accounts = [a for a in roster_accounts if str(a["user_id"]).strip() in pending_uids]
        else:
            accounts = roster_accounts
        total = max(1, len(accounts))
        today = self._demo_today()
        checked_iso = now_jst_iso()
        limit_rows = []
        for idx, acc in enumerate(accounts, start=1):
            if self._demo_cancel_event.is_set():
                return
            uid = str(acc["user_id"]).strip()
            site = site_accounts.get(uid) or {}
            exp_val = str(site.get("expiry_value") or acc.get("expiry_date") or "").strip()
            pen_val = str(site.get("penalty_value") or "").strip()
            record_site_verification(
                db,
                uid,
                target_ym=ym,
                login_state=site.get("login_state") or "ok",
                expiry_state="ok" if exp_val else "missing",
                expiry_value=exp_val,
                penalty_state="ok",
                penalty_value=pen_val,
                checked_at=checked_iso,
                today=today,
            )
            limit_rows.append(
                {
                    "user_id": uid,
                    "pref_index": 0,
                    "status": "OK",
                    "col1": pen_val or "なし",
                    "col2": exp_val,
                    "col3": "",
                    "col4": "",
                    "col5": "",
                    "col6": "",
                    "row_order": idx,
                    "recorded_at": checked_iso,
                }
            )
            if idx % 5 == 0 or idx == total:
                self.set_progress(f"完了件数: {idx} / {total}", int(idx * 100 / total))
                time.sleep(0.06)
        if t_ids:
            db.append_tool_results("limit", ym, limit_rows)
        else:
            db.replace_tool_results("limit", ym, limit_rows)
        self.append_log(f"[DEMO] 口座期限・停止状態を {len(accounts)} 名義分確認しました（1件期限切れ・1件停止・1件名簿書き戻し対象）。")

    def _sim_fetch_counts(self, ym, counts_mode):
        db = self._db()
        plan = db.get_or_create_plan(ym)
        events = db.list_plan_events(plan["id"])
        parks_all = db.list_parks()
        enabled_parks = [p["code"] for p in parks_all if int(p.get("counts_enabled") or 0)] or ["sarue", "hikari"]

        dates = []
        seen_dates = set()
        if events:
            for ev in events:
                pd = ev["play_date"]
                if pd not in seen_dates:
                    seen_dates.add(pd)
                    dates.append(pd)
        else:
            for day in db.list_plan_days(plan["id"]):
                pd = day["play_date"]
                if pd not in seen_dates:
                    seen_dates.add(pd)
                    dates.append(pd)

        slots = [
            (pd, pk, sr)
            for pd in dates
            for pk in enabled_parks
            for sr in (5, 6)
        ]

        if not slots:
            self.set_progress("完了件数: 0 / 0", 100)
            self.append_log("[DEMO] 対象月に練習日が登録されていないため申込数は 0 件です。")
            return

        step5_counts = {}
        for op in db.list_workflow_ops(plan["id"], phase="evening", include_superseded=False):
            if op.get("status") == "matched":
                k = (op["play_date"], op["park_code"], int(op["slot_row"]))
                step5_counts[k] = step5_counts.get(k, 0) + 1

        modes = ["evening", "night"] if counts_mode == "both" else [counts_mode if counts_mode in ("evening", "night") else "evening"]
        total_ops = len(slots) * len(modes)
        done = 0
        for phase in modes:
            records = []
            for idx, (pd, pk, sr) in enumerate(slots):
                if self._demo_cancel_event.is_set():
                    return
                ev_base = step5_counts.get((pd, pk, sr), 0)
                if pk == "sarue":
                    other_base = 3 if sr == 5 else 2
                else:
                    # 光が丘では 0 票枠と少なめ枠を混ぜ、未取得「—」との違いと比較しやすくする
                    other_base = 0 if (idx % 4 == 2 and sr == 5) else (1 if sr == 6 else 2)
                if phase == "night":
                    other_total = other_base + (5 if pk == "sarue" and sr == 5 else 3)
                else:
                    other_total = other_base
                total_cnt = max(ev_base, ev_base + other_total)
                records.append(
                    {
                        "play_date": pd,
                        "park_code": pk,
                        "slot_row": sr,
                        "total_count": total_cnt,
                        "fetch_status": "ok",
                    }
                )
                done += 1
                self.set_progress(f"完了件数: {done} / {total_ops}", int(done * 100 / total_ops))
            save_park_counts_for_month(db, ym, phase, records)
            time.sleep(0.1)
        self.append_log(f"[DEMO] {len(dates)} 日分（{', '.join(enabled_parks)}）の申込数（{', '.join(modes)}）を取り込みました。")

    def _sim_apply(self, ym, context):
        db = self._db()
        plan = db.get_or_create_plan(ym)
        phase = context.get("alloc_phase") or "evening"
        exec_id = str(context.get("execution_id") or "").strip()
        target_phases = ["evening", "night"] if phase == "all" else [phase]

        sending_ops = []
        for ph in target_phases:
            for op in db.list_workflow_ops(plan["id"], phase=ph, include_superseded=False):
                if op.get("status") != "sending":
                    continue
                if exec_id and str(op.get("active_execution_id") or "").strip() != exec_id:
                    continue
                sending_ops.append((ph, op))

        total = max(1, len(sending_ops))
        st = self._load_site_state()
        cur_apps = list((st.get("applications") or {}).get(ym) or [])
        existing_keys = {
            (str(r["user_id"]), str(r["play_date"]), int(r["slot_row"]), str(r["park_code"]))
            for r in cur_apps
        }
        parks_by_code = db.get_parks_by_code()
        apply_rows = []
        stamp = now_jst_iso()

        for idx, (ph, op) in enumerate(sending_ops, start=1):
            if self._demo_cancel_event.is_set():
                return
            op_exec = exec_id or str(op.get("active_execution_id") or "").strip()
            app_no = f"A-{ym.replace('-', '')}-{idx:03d}"
            if ph == "evening":
                record_evening_op_outcome(db, ym, op["op_uid"], outcome="completed_screen", execution_id=op_exec, application_no=app_no)
            else:
                record_night_op_outcome(db, ym, op["op_uid"], outcome="completed_screen", execution_id=op_exec, application_no=app_no)
            key = (str(op["user_id"]), str(op["play_date"]), int(op["slot_row"]), str(op["park_code"]))
            if key not in existing_keys:
                existing_keys.add(key)
                cur_apps.append(
                    {
                        "user_id": str(op["user_id"]),
                        "play_date": str(op["play_date"]),
                        "slot_row": int(op["slot_row"]),
                        "park_code": str(op["park_code"]),
                        "application_no": app_no,
                    }
                )
            p_name = (parks_by_code.get(op["park_code"]) or {}).get("name") or op["park_code"]
            apply_rows.append(
                {
                    "user_id": op["user_id"],
                    "pref_index": op["pref_index"],
                    "status": "DONE",
                    "col1": f"{op['play_date']} {p_name}",
                    "col2": "仮実行完了",
                    "col3": "",
                    "col4": "",
                    "col5": "",
                    "col6": "",
                    "row_order": idx,
                    "recorded_at": stamp,
                }
            )
            self.set_progress(f"完了件数: {idx} / {total}", int(idx * 100 / total))
            time.sleep(0.05)

        st.setdefault("applications", {})[ym] = cur_apps
        self._save_site_state(st)
        db.append_tool_results("apply", ym, apply_rows)
        self.append_log(f"[DEMO] {len(sending_ops)} 票の仮申込みを実行しました。")

    def _sim_applied_list(self, ym):
        db = self._db()
        self.set_progress("完了件数: 1 / 2", 50)
        self._sync_site_apps_to_observations_and_results(db, ym, include_other_sport=True)
        time.sleep(0.15)
        self.set_progress("完了件数: 2 / 2", 100)
        self.append_log("[DEMO] 仮サイト上の申込み内容一覧を取得しました（他種目「野球」1件の分離確認含む）。")

    def _sim_elect(self, ym):
        db = self._db()
        st = self._load_site_state()
        apps = list((st.get("applications") or {}).get(ym) or [])
        parks_by_code = db.get_parks_by_code()
        accounts = db.list_accounts()
        active_uids = [str(a["user_id"]).strip() for a in accounts if int(a.get("active", 1) or 0)]

        # 決定論的に約半数（同一名義で複数当選・落選の両方を含む）を当選させる
        apps_by_uid = {}
        for rec in apps:
            apps_by_uid.setdefault(str(rec["user_id"]).strip(), []).append(rec)

        elect_obs = {}
        elect_rows = []
        won_count = 0
        ordered_uids = list(dict.fromkeys(active_uids + list(apps_by_uid.keys())))
        for idx, uid in enumerate(ordered_uids, start=1):
            if self._demo_cancel_event.is_set():
                return
            urecs = apps_by_uid.get(uid, [])
            user_wins = []
            user_losses = []
            # 先頭の名義が2件出していれば2件とも当選させ、他は交互に当選させる
            for r_i, rec in enumerate(urecs):
                if (idx == 1) or ((idx + r_i) % 2 == 1):
                    user_wins.append(
                        {
                            "play_date": rec["play_date"],
                            "slot_row": int(rec["slot_row"]),
                            "park_code": rec["park_code"],
                            "sport": "テニス",
                        }
                    )
                else:
                    user_losses.append(
                        {
                            "play_date": rec["play_date"],
                            "slot_row": int(rec["slot_row"]),
                            "park_code": rec["park_code"],
                            "sport": "テニス",
                            "outcome": "lose",
                            "status_label": "落選",
                        }
                    )
            won_count += len(user_wins)
            elect_obs[uid] = {
                "fetch_status": "ok",
                "records": user_wins + user_losses,
                "loss_confirmed": len(urecs) == 0,
            }
            flat = []
            for r in user_wins[:2]:
                p_name = (parks_by_code.get(r["park_code"]) or {}).get("name") or r["park_code"]
                flat.extend([r["play_date"], TIME_SLOT_LABELS.get(int(r["slot_row"]), ""), p_name])
            while len(flat) < 6:
                flat.append("")
            elect_rows.append(
                {
                    "user_id": uid,
                    "pref_index": 0,
                    "status": "WIN" if user_wins else "LOSE",
                    "col1": flat[0],
                    "col2": flat[1],
                    "col3": flat[2],
                    "col4": flat[3],
                    "col5": flat[4],
                    "col6": flat[5],
                    "row_order": idx,
                    "recorded_at": now_jst_iso(),
                }
            )
            self.set_progress(f"完了件数: {idx} / {max(1, len(ordered_uids))}", int(idx * 100 / max(1, len(ordered_uids))))
            time.sleep(0.03)

        db.replace_tool_results("elect", ym, elect_rows)
        save_site_observations(db, ym, "elect", elect_obs)
        self.append_log(f"[DEMO] 当落結果を取得しました（当選 {won_count} 件）。")

    def _sim_confirm_win(self, ym, context):
        db = self._db()
        mode = str(context.get("confirm_win_mode") or "capture").strip()
        st10 = build_step10_state(db, ym)
        items = list(st10.get("items") or [])
        total = max(1, len(items))
        confirm_rows = []
        stamp = now_jst_iso()

        for idx, item in enumerate(items, start=1):
            if self._demo_cancel_event.is_set():
                return
            if mode == "execute":
                purpose = item.get("purpose") or "軟式テニス練習"
                headcount = item.get("headcount") or 8
                res_no = item.get("reservation_no") or f"D-{ym.replace('-', '')}-{idx:03d}"
                record_win_confirmation(
                    db,
                    ym,
                    item["outcome_uid"],
                    status="confirmed",
                    purpose=purpose,
                    people_count=headcount,
                    reservation_no=res_no,
                )
                row_status = "DONE"
                detail_msg = "仮確定完了"
            else:
                if item.get("confirm_status") not in {"confirmed", "submitted_waiting_reserve"}:
                    record_win_confirmation(
                        db,
                        ym,
                        item["outcome_uid"],
                        status="captured",
                    )
                row_status = "CAPTURE"
                detail_msg = "画面確認のみ（確定ボタン未押下）"
            confirm_rows.append(
                {
                    "user_id": item["user_id"],
                    "pref_index": 0,
                    "status": row_status,
                    "col1": item["play_date"],
                    "col2": item["slot_label"],
                    "col3": item["park_name"],
                    "col4": detail_msg,
                    "col5": "",
                    "col6": "",
                    "row_order": idx,
                    "recorded_at": stamp,
                }
            )
            self.set_progress(f"完了件数: {idx} / {total}", int(idx * 100 / total))
            time.sleep(0.05)

        db.replace_tool_results("confirm_win", ym, confirm_rows)
        self.append_log(f"[DEMO] 当選枠 {len(items)} 件をモード「{mode}」で処理しました。")

    def _sim_reserve(self, ym):
        db = self._db()
        st10 = build_step10_state(db, ym)
        items = [
            it
            for it in (st10.get("items") or [])
            if it.get("confirm_status") in {"confirmed", "submitted_waiting_reserve"}
        ]
        parks_by_code = db.get_parks_by_code()
        accounts = db.list_accounts()
        active_uids = [str(a["user_id"]).strip() for a in accounts if int(a.get("active", 1) or 0)]
        by_uid = {}
        for idx, it in enumerate(items, start=1):
            by_uid.setdefault(it["user_id"], []).append(
                {
                    "play_date": it["play_date"],
                    "slot_row": int(it["slot_row"]),
                    "park_code": it["park_code"],
                    "sport": "テニス",
                    "application_no": it.get("reservation_no") or f"R-{idx:04d}",
                }
            )
        reserve_obs = {}
        reserve_rows = []
        ordered_uids = list(dict.fromkeys(active_uids + list(by_uid.keys())))
        for idx, uid in enumerate(ordered_uids, start=1):
            urecs = by_uid.get(uid, [])
            reserve_obs[uid] = {"fetch_status": "ok", "records": urecs}
            for r in urecs:
                p_name = (parks_by_code.get(r["park_code"]) or {}).get("name") or r["park_code"]
                reserve_rows.append(
                    {
                        "user_id": uid,
                        "pref_index": 0,
                        "status": "OK",
                        "col1": r["play_date"],
                        "col2": TIME_SLOT_LABELS.get(int(r["slot_row"]), ""),
                        "col3": p_name,
                        "col4": "",
                        "col5": "",
                        "col6": "",
                        "row_order": len(reserve_rows) + 1,
                        "recorded_at": now_jst_iso(),
                    }
                )
            self.set_progress(f"完了件数: {idx} / {max(1, len(ordered_uids))}", int(idx * 100 / max(1, len(ordered_uids))))
            time.sleep(0.03)

        db.replace_tool_results("reserve", ym, reserve_rows)
        save_site_observations(db, ym, "reserve", reserve_obs)
        self.append_log(f"[DEMO] 確定済み予約 {len(items)} 件を予約確認一覧として取り込みました。")


_WEB_SHIM = """
<script>
(function() {
  window.pywebview = {
    api: new Proxy({}, {
      get(_, prop) {
        return async (...args) => {
          const res = await fetch("/api/" + encodeURIComponent(String(prop)), {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({args}),
          });
          return await res.json();
        };
      }
    })
  };
  async function pollEvents() {
    try {
      const res = await fetch("/api/_events");
      if (res.ok) {
        const data = await res.json();
        for (const code of (data.events || [])) {
          try { (0, eval)(code); } catch (e) { console.error("Demo event eval error:", e); }
        }
      }
    } catch (_) {}
    setTimeout(pollEvents, 150);
  }
  setTimeout(() => {
    window.dispatchEvent(new Event("pywebviewready"));
    pollEvents();
  }, 20);
})();
</script>
"""


def run_demo_web_server(api, *, host="127.0.0.1", port=8765, open_browser=True):
    """ブラウザ版デモランチャー（仮データ専用）をローカル HTTP で配信する。"""
    web_dir = (Path(__file__).resolve().parents[1] / "launcher_web").resolve()

    class DemoHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path == "/api/_events":
                body = json.dumps({"events": api.drain_js_events()}, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.end_headers()
                self.wfile.write(body)
                return
            if path in ("/", "/index.html"):
                html = (web_dir / "index.html").read_text(encoding="utf-8")
                html = html.replace(
                    '<script src="app.js"></script>',
                    f"{_WEB_SHIM}\n  <script src=\"app.js\"></script>",
                )
                body = html.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(body)
                return
            fp = (web_dir / path.lstrip("/")).resolve()
            if fp.exists() and str(fp).startswith(str(web_dir)):
                ctype = (
                    "text/css; charset=utf-8"
                    if fp.suffix == ".css"
                    else ("application/javascript; charset=utf-8" if fp.suffix == ".js" else "application/octet-stream")
                )
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.end_headers()
                self.wfile.write(fp.read_bytes())
                return
            self.send_response(404)
            self.end_headers()

        def do_POST(self):
            if self.path.startswith("/api/"):
                method = self.path[5:]
                length = int(self.headers.get("Content-Length", "0") or 0)
                raw = self.rfile.read(length).decode("utf-8") if length else "{}"
                args = json.loads(raw).get("args", [])
                fn = getattr(api, method, None)
                if not callable(fn):
                    out = {"ok": False, "message": f"Unknown API method: {method}"}
                else:
                    try:
                        out = fn(*args)
                    except Exception as exc:
                        out = {"ok": False, "message": f"{exc}", "trace": traceback.format_exc()}
                body = json.dumps(out, ensure_ascii=False, default=str).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(404)
            self.end_headers()

    server = ThreadingHTTPServer((host, int(port)), DemoHandler)
    url = f"http://{host}:{int(port)}"
    print(f"DEMO_WEB_READY {url}", flush=True)
    if open_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()

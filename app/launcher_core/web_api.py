import calendar
import datetime
import json
import os
import threading
import webbrowser

try:
    import webview
except Exception:
    webview = None

from core.account_management import (
    DEFAULT_ROSTER_SHEET_ID,
    GoogleSheetsRosterGateway,
    RosterNotConfiguredError,
    cancel_renewal_request as cancel_renewal_req,
    extract_spreadsheet_id,
    flush_writeback_queue,
    get_monthly_step1_state,
    get_renewal_dashboard,
    get_writeback_summary,
    inspect_fixed_roster_sheet,
    list_roster_accounts_enriched,
    mark_renewal_requested as mark_renewal_req,
    set_monthly_account_flags,
    sync_fixed_roster as sync_fixed_roster_sheet,
)
from core.court_allocation import (
    apply_step3_recalculation,
    commit_step3_handoff,
    get_step3_state as build_step3_state,
    get_ticket_edit_options,
    mutate_step3_allocation,
    preview_step3_recalculation,
)
from core.court_planning import (
    add_plan_event,
    build_allocation_demand_days,
    bulk_add_wed_fri_events,
    commit_step2_handoff,
    delete_plan_event,
    fill_empty_recommended_votes,
    get_step2_state as build_step2_state,
    park_display_name,
    set_slot_planned_votes,
    update_plan_event,
)
from core.court_execution import (
    adopt_observed_application,
    get_step4_state as build_step4_state,
    get_step5_state as build_step5_state,
    mark_evening_ops_stopped,
    reconcile_evening_applications,
    record_evening_op_outcome,
    record_unapplied_skip,
    save_site_observations,
    start_evening_submission,
)
from core.court_readjustment import (
    approve_night_changes,
    create_or_toggle_night_proposal,
    delete_night_proposal,
    get_step6_state as build_step6_state,
    get_step7_state as build_step7_state,
    keep_evening_without_changes,
    mark_night_manual_done,
    mark_night_ops_stopped,
    reconcile_night_changes,
    record_night_op_outcome,
    start_night_submission,
)
from core.court_results import (
    close_monthly_workflow,
    confirm_lottery_loss,
    get_monthly_resume_summary,
    get_step8_state as build_step8_state,
    get_step9_state as build_step9_state,
    get_step10_state as build_step10_state,
    get_step11_state as build_step11_state,
    reconcile_lottery_outcomes,
    reconcile_reservations,
    record_win_confirmation,
    skip_all_wins,
    toggle_win_selection,
    update_win_confirm_form,
)
from core.import_export import (
    export_rows_to_csv,
    import_accounts_from_csv,
    import_accounts_from_xlsx,
    import_from_google_sheets,
    import_from_roster_sheet,
)
from core.local_db import LocalDatabase, default_target_ym
from core.planner import (
    TIME_SLOT_LABELS,
    auto_allocate_plan,
    date_to_grid_position,
    evaluate_plan,
)
from tool_registry import TOOL_REGISTRY, get_output_header
from version import APP_VERSION, GITHUB_REPO

from .constants import CONFIG_PATH, DEFAULT_DB_PATH, DEFAULT_WORKERS
from .diagnostics import create_diagnostic_report
from .logging_utils import append_log_file
from .run_context import (
    apply_run_context_env,
    build_run_confirmation,
    build_run_summary,
    get_tool_name,
    parse_worker_count,
    resolve_run_context,
)
from .run_controller import ToolRunController
from .settings_store import (
    apply_settings_env,
    coerce_settings,
    get_settings_recovery_notice,
    load_settings,
    merge_settings,
    save_settings,
    stringify_default_settings,
    stringify_settings,
    validate_settings,
)
from .tool_catalog import build_help_topics
from .tool_process import resource_path
from .updater import (
    apply_update_and_restart,
    check_for_updates as fetch_latest_release,
    download_and_prepare_update,
)


class WebLauncherAPI:
    def __init__(self):
        self.window = None
        self._window_ready = False
        self._pending_js = []

        self.running = False
        self.active_tool = None

        self.settings = load_settings()
        apply_settings_env(self.settings)
        self.recovery_notice = get_settings_recovery_notice()

        workers_env = os.environ.get("LOTTERY_WORKERS", "").strip()
        try:
            workers = int(workers_env) if workers_env else DEFAULT_WORKERS
        except ValueError:
            workers = DEFAULT_WORKERS
        self.worker_count = max(1, min(10, workers))
        self.target_ym = (
            str(self.settings.get("default_target_ym", "") or "").strip()
            or default_target_ym()
        )

        self.status_text = "待機中"
        self.status_state = "idle"
        self.progress_text = "完了件数: 0 / 0"
        self.progress_percent = 0
        self._prepared = None
        self._active_run_meta = None
        self._stop_kind = None
        self.run_controller = ToolRunController(
            append_log=self.append_log,
            set_status=self.set_status,
            set_progress=self.set_progress,
            set_running=self._controller_set_running,
            on_finished=self._on_tool_finished,
        )

    def _db(self):
        db_path = str(self.settings.get("db_path", "") or "").strip() or str(DEFAULT_DB_PATH)
        return LocalDatabase(db_path)

    def set_window(self, window):
        self.window = window
        try:
            self.window.events.loaded += self._on_loaded
        except Exception:
            pass

    def _on_loaded(self):
        self._window_ready = True
        pending = list(self._pending_js)
        self._pending_js.clear()
        for script in pending:
            self._dispatch_js(script)

    def _dispatch_js(self, script):
        if not self.window or not self._window_ready:
            self._pending_js.append(script)
            return
        try:
            self.window.evaluate_js(script)
        except Exception:
            self._pending_js.append(script)

    def _emit_status(self, text, state):
        self.status_text = text
        self.status_state = state
        payload = {"text": text, "state": state}
        self._dispatch_js(f"window.launcher.setStatus({json.dumps(payload)});")

    def _emit_progress(self, counts_text, percent):
        self.progress_text = counts_text
        self.progress_percent = percent
        payload = {"countsText": counts_text, "percent": percent}
        self._dispatch_js(f"window.launcher.setProgress({json.dumps(payload)});")

    def _emit_running(self):
        payload = {"running": self.running, "activeTool": self.active_tool}
        self._dispatch_js(f"window.launcher.setRunning({json.dumps(payload)});")

    def _controller_set_running(self, running, active_tool):
        self.running = running
        self.active_tool = active_tool
        self._emit_running()

    def _on_tool_finished(self, name, filename, return_code):
        meta = dict(self._active_run_meta or {})
        stop_kind = self._stop_kind
        self._active_run_meta = None
        self._stop_kind = None
        if filename == "tools/抽選申し込み.py" and meta.get("workflow_strict") and meta.get("execution_id"):
            ym = meta.get("target_ym") or self.target_ym
            phase = meta.get("alloc_phase") or "evening"
            exec_id = meta.get("execution_id")
            unresolved_as = "unknown"
            reason = (
                "ユーザー操作停止時の未確定枠を保護"
                if stop_kind == "stop"
                else f"ツール終了(code={return_code})時の未確定枠を保護"
            )
            db = self._db()
            if phase in {"evening", "all"}:
                mark_evening_ops_stopped(
                    db,
                    ym,
                    reason=reason,
                    execution_id=exec_id,
                    unresolved_as=unresolved_as,
                )
            if phase in {"night", "all"}:
                mark_night_ops_stopped(
                    db,
                    ym,
                    reason=reason,
                    execution_id=exec_id,
                    unresolved_as=unresolved_as,
                )
        payload = {
            "name": name,
            "filename": filename,
            "returnCode": return_code,
            "targetYm": meta.get("target_ym") or self.target_ym,
            "allocPhase": meta.get("alloc_phase") or "all",
            "workflowStrict": bool(meta.get("workflow_strict")),
            "executionId": meta.get("execution_id") or "",
            "workflowStep": meta.get("workflow_step") or "",
        }
        self._dispatch_js(
            f"if (window.launcher.onToolFinished) window.launcher.onToolFinished({json.dumps(payload)});"
        )

    def append_log(self, text):
        if not text:
            return
        append_log_file(text)
        self._dispatch_js(f"window.launcher.appendLog({json.dumps(text)});")

    def clear_log(self):
        self._dispatch_js("window.launcher.clearLog();")

    def set_status(self, text, state="idle"):
        if state not in ("idle", "running", "success"):
            state = "idle"
        self._emit_status(text, state)

    def set_progress(self, counts_text=None, percent=None):
        if counts_text is None:
            counts_text = self.progress_text
        if percent is None:
            percent = self.progress_percent
        percent = max(0.0, min(100.0, float(percent)))
        self._emit_progress(counts_text, percent)

    def _get_tool_name(self, filename):
        return get_tool_name(filename)

    def _resolve_run_context(self, filename, counts_mode=None, options=None):
        opts = options if isinstance(options, dict) else {}
        ym = str(opts.get("target_ym") or self.target_ym or default_target_ym()).strip()
        alloc_phase = str(opts.get("alloc_phase") or "all").strip()
        confirm_win_mode = str(opts.get("confirm_win_mode") or "capture").strip()
        target_user_ids = opts.get("target_user_ids") or []
        limit_scope = str(opts.get("limit_scope") or "").strip()
        return resolve_run_context(
            self.settings,
            filename,
            self.worker_count,
            counts_mode=counts_mode,
            running=self.run_controller.is_running,
            target_ym=ym,
            alloc_phase=alloc_phase,
            confirm_win_mode=confirm_win_mode,
            target_user_ids=target_user_ids,
            limit_scope=limit_scope,
            workflow_strict=bool(opts.get("workflow_strict", False)),
            alloc_version=str(opts.get("alloc_version") or "").strip(),
            execution_id=str(opts.get("execution_id") or "").strip(),
            fresh_fetch=bool(opts.get("fresh_fetch", False)),
            workflow_step=str(opts.get("workflow_step") or "").strip(),
        )

    def get_tools(self):
        return [
            {
                "name": tool["name"],
                "filename": tool["filename"],
                "toolKey": tool.get("tool_key", ""),
                "description": tool.get("description", ""),
                "requiresCountsMode": bool(tool.get("requires_counts_mode")),
            }
            for tool in TOOL_REGISTRY
        ]

    def get_initial_state(self):
        return {
            "version": APP_VERSION,
            "githubRepo": self.settings.get("github_repo", GITHUB_REPO),
            "storageMode": self.settings.get("storage_mode", "sqlite"),
            "targetYm": self.target_ym,
            "workers": self.worker_count,
            "running": self.running,
            "statusText": self.status_text,
            "statusState": self.status_state,
            "progressText": self.progress_text,
            "progressPercent": self.progress_percent,
            "activeTool": self.active_tool,
            "needsSetup": not CONFIG_PATH.exists() and self.settings.get("storage_mode") == "sheets",
            "recoveryNotice": self.recovery_notice,
        }

    def set_target_ym(self, target_ym):
        ym = str(target_ym or "").strip() or default_target_ym()
        self.target_ym = ym
        return {"ok": True, "targetYm": self.target_ym}

    def set_workers(self, value):
        workers, error = parse_worker_count(value)
        if error:
            return {"ok": False, "value": self.worker_count, "message": error}
        self.worker_count = workers
        os.environ["LOTTERY_WORKERS"] = str(self.worker_count)
        return {"ok": True, "value": self.worker_count}

    def prepare_run(self, filename, counts_mode=None, options=None):
        name = self._get_tool_name(filename)
        if not name:
            return {"ok": False, "title": "エラー", "message": "ツールが見つかりません。"}
        context = self._resolve_run_context(filename, counts_mode, options=options)
        if not context.get("ok"):
            return context
        self._prepared = {
            "filename": filename,
            "counts_mode": counts_mode,
            "options": options,
            "context": context,
        }
        db_for_conf = self._db() if context.get("storage_mode", "sqlite") == "sqlite" else None
        conf = build_run_confirmation(name, self.settings, context, db=db_for_conf)
        return {
            "ok": True,
            "summary": conf["summary"],
            "details": conf["details"],
            "details_label": conf["details_label"],
            "confirm_label": conf["confirm_label"],
        }

    def run_tool(self, filename, counts_mode=None, options=None):
        name = self._get_tool_name(filename)
        if not name:
            return {"ok": False, "title": "エラー", "message": "ツールが見つかりません。"}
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

        script_path = resource_path(filename)
        if not script_path.exists():
            return {
                "ok": False,
                "title": "エラー",
                "message": f"ファイルが見つかりません: {script_path}",
            }

        tool_key = next((t.get("tool_key", "") for t in TOOL_REGISTRY if t["filename"] == filename), "")
        started_phases = []
        ym = context.get("target_ym") or self.target_ym
        if context.get("storage_mode", "sqlite") == "sqlite":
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
                    st4 = build_step4_state(db, ym)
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
                        start_res = start_evening_submission(db, ym, resume_only=bool(st4.get("is_partial_stopped")), mode="site")
                        if not start_res.get("ok"):
                            return {
                                "ok": False,
                                "title": "送信開始できません",
                                "message": start_res.get("message") or "対象枠がありません。",
                            }
                        exec_id = str(start_res.get("execution_id") or "").strip()
                        started_phases.append("evening")
                elif phase == "night":
                    st7 = build_step7_state(db, ym)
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
                        start_res = start_night_submission(db, ym, mode="site")
                        if not start_res.get("ok"):
                            return {
                                "ok": False,
                                "title": "送信開始できません",
                                "message": start_res.get("message") or "送信可能な夜追加枠がありません。",
                            }
                        exec_id = str(start_res.get("execution_id") or "").strip()
                        started_phases.append("night")
                context["execution_id"] = exec_id

        apply_run_context_env(filename, context)
        self._stop_kind = None
        self._active_run_meta = {
            "filename": filename,
            "target_ym": ym,
            "alloc_phase": context.get("alloc_phase", "all"),
            "workflow_strict": bool(context.get("workflow_strict")),
            "execution_id": context.get("execution_id", ""),
            "workflow_step": context.get("workflow_step", ""),
        }

        if not self.run_controller.start(name, filename):
            self._active_run_meta = None
            if context.get("storage_mode", "sqlite") == "sqlite" and started_phases:
                db = self._db()
                exec_id = context.get("execution_id", "")
                if "evening" in started_phases:
                    mark_evening_ops_stopped(db, ym, reason="ツール起動競合のため中断", execution_id=exec_id, unresolved_as="stopped")
                if "night" in started_phases:
                    mark_night_ops_stopped(db, ym, reason="ツール起動競合のため中断", execution_id=exec_id, unresolved_as="stopped")
            return {"ok": False, "title": "実行中", "message": "既に実行中です。完了までお待ちください。"}
        return {"ok": True}

    def stop_current_run(self):
        if not self.run_controller.is_running:
            return {"ok": False, "message": "実行中ではありません。"}
        self._stop_kind = "stop"
        return {"ok": self.run_controller.request_stop()}

    def force_stop_current_run(self):
        if not self.run_controller.is_running:
            return {"ok": False, "message": "実行中ではありません。"}
        self._stop_kind = "force"
        return {"ok": self.run_controller.request_force_stop()}

    # === Plans & Calculation ===
    def list_plans(self):
        db = self._db()
        plans = db.list_plans()
        return {"ok": True, "plans": plans, "targetYm": self.target_ym}

    def get_plan_detail(self, target_ym=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        self.target_ym = ym
        db = self._db()
        plan = db.get_or_create_plan(ym)
        days = db.list_plan_days(plan["id"])
        parks = db.list_parks()
        parks_by_code = {p["code"]: p for p in parks}
        accounts = db.list_accounts()
        evaluation = evaluate_plan(plan, days, parks_by_code, accounts)
        return {
            "ok": True,
            "plan": plan,
            "parks": parks,
            "evaluation": evaluation,
        }

    def update_plan_settings(self, target_ym, payload):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        db = self._db()
        plan = db.get_or_create_plan(ym)
        if str(plan.get("month_closed_at") or "").strip():
            return {"ok": False, "month_closed": True, "message": f"{ym} は月次締め完了済みのため変更できません。"}
        data = payload if isinstance(payload, dict) else {}
        try:
            updated = db.update_plan(ym, **data)
            return {"ok": True, "plan": updated}
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def upsert_plan_day(self, target_ym, payload):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        db = self._db()
        plan = db.get_or_create_plan(ym)
        if str(plan.get("month_closed_at") or "").strip():
            return {"ok": False, "month_closed": True, "message": f"{ym} は月次締め完了済みのため変更できません。"}
        data = dict(payload or {})
        play_date = str(data.pop("play_date", "") or "").strip()
        if not play_date:
            return {"ok": False, "message": "日付を入力してください（例: 2026-12-16）。"}
        try:
            date_to_grid_position(play_date)
        except ValueError as exc:
            return {"ok": False, "message": str(exc)}
        try:
            day = db.upsert_plan_day(plan["id"], play_date, **data)
            return {"ok": True, "day": day}
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def delete_plan_day(self, target_ym, play_date):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        db = self._db()
        plan = db.get_or_create_plan(ym)
        if str(plan.get("month_closed_at") or "").strip():
            return {"ok": False, "month_closed": True, "message": f"{ym} は月次締め完了済みのため変更できません。"}
        db.delete_plan_day(plan["id"], play_date)
        return {"ok": True}

    def add_plan_days_by_weekdays(self, target_ym, weekdays, payload=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        db_check = self._db()
        if str(db_check.get_or_create_plan(ym).get("month_closed_at") or "").strip():
            return {"ok": False, "month_closed": True, "message": f"{ym} は月次締め完了済みのため変更できません。"}
        try:
            year_str, month_str = ym.split("-", 1)
            year = int(year_str)
            month = int(month_str)
            month_days = calendar.monthrange(year, month)[1]
        except Exception as exc:
            return {"ok": False, "message": f"対象月の形式が不正です: {ym} ({exc})"}

        target_weekdays = {int(w) for w in (weekdays or [])}
        data = dict(payload or {})
        desired_17 = int(data.get("desired_courts_17", 3) or 0)
        desired_19 = int(data.get("desired_courts_19", 1) or 0)
        park_code = str(data.get("selected_park_code", "sarue") or "sarue").strip()

        db = self._db()
        plan = db.get_or_create_plan(ym)
        existing_dates = {d["play_date"] for d in db.list_plan_days(plan["id"])}
        added = 0
        for day_num in range(1, month_days + 1):
            d = datetime.date(year, month, day_num)
            if d.weekday() not in target_weekdays:
                continue
            date_str = d.isoformat()
            if date_str in existing_dates:
                continue
            db.upsert_plan_day(
                plan["id"],
                date_str,
                desired_courts_17=desired_17,
                desired_courts_19=desired_19,
                selected_park_code=park_code,
            )
            added += 1
        return {"ok": True, "added": added}

    def apply_recommended_votes(self, target_ym=None, phase="evening"):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        db = self._db()
        plan = db.get_or_create_plan(ym)
        days = db.list_plan_days(plan["id"])
        parks_by_code = db.get_parks_by_code()
        accounts = db.list_accounts()
        evaluation = evaluate_plan(plan, days, parks_by_code, accounts)

        updated_count = 0
        for d in evaluation["days"]:
            if phase == "night":
                nt17 = d["night_calc"]["selected_17"]["recommended_extra"]
                nt19 = d["night_calc"]["selected_19"]["recommended_extra"]
                db.upsert_plan_day(
                    plan["id"],
                    d["play_date"],
                    night_extra_votes_17=nt17,
                    night_extra_votes_19=nt19,
                )
            else:
                ev17 = d["evening_calc"]["selected_17"]["recommended_votes"]
                ev19 = d["evening_calc"]["selected_19"]["recommended_votes"]
                db.upsert_plan_day(
                    plan["id"],
                    d["play_date"],
                    evening_votes_17=ev17,
                    evening_votes_19=ev19,
                )
            updated_count += 1
        return {"ok": True, "updated": updated_count}

    def list_parks(self):
        return {"ok": True, "parks": self._db().list_parks()}

    def upsert_park(self, payload):
        data = payload if isinstance(payload, dict) else {}
        try:
            self._db().upsert_park(
                code=data.get("code", ""),
                name=data.get("name", ""),
                bname=data.get("bname", ""),
                iname=data.get("iname", ""),
                total_courts=int(data.get("total_courts", 8) or 8),
                counts_enabled=bool(data.get("counts_enabled", False)),
            )
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    # === Allocations ===
    def _build_allocation_summary(self, plan, days, allocations, parks_by_code):
        actual = {}
        for alloc in allocations:
            key = (alloc["play_date"], int(alloc["slot_row"]), alloc["park_code"])
            actual[key] = actual.get(key, 0) + 1

        summary = []
        for day in days:
            park_code = day.get("selected_park_code", "sarue")
            park_obj = parks_by_code.get(park_code, {})
            park_name = park_display_name(park_obj) if park_obj else park_code
            for slot_row, ev_col, nt_col in (
                (5, "evening_votes_17", "night_extra_votes_17"),
                (6, "evening_votes_19", "night_extra_votes_19"),
            ):
                target = int(day.get(ev_col, 0) or 0) + int(day.get(nt_col, 0) or 0)
                assigned = actual.get((day["play_date"], slot_row, park_code), 0)
                if target == 0 and assigned == 0:
                    continue
                summary.append(
                    {
                        "play_date": day["play_date"],
                        "slot_row": slot_row,
                        "slot_label": TIME_SLOT_LABELS.get(slot_row, str(slot_row)),
                        "park_code": park_code,
                        "park_name": park_name,
                        "target": target,
                        "assigned": assigned,
                        "diff": assigned - target,
                    }
                )
        return summary

    def _effective_accounts_for_allocation(self, db, ym):
        step1 = get_monthly_step1_state(db, ym)
        rows = step1.get("rows") or []
        accounts = db.list_accounts()
        has_any_verified = any(r.get("login_state", "unverified") != "unverified" for r in rows)
        if not rows or not has_any_verified:
            return accounts
        by_uid = {r["user_id"]: r for r in rows}
        effective = []
        for acc in accounts:
            mc = by_uid.get(acc["user_id"])
            if not mc:
                continue
            item = dict(acc)
            item["active"] = 1 if mc.get("check_state") == "available" else 0
            item["reserve_for_night"] = int(mc.get("reserve_for_night", 0) or 0)
            effective.append(item)
        return effective

    def list_allocations(self, target_ym=None):
        return self.get_allocations(target_ym=target_ym)

    def get_allocations(self, target_ym=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        db = self._db()
        plan = db.get_or_create_plan(ym)
        days = build_allocation_demand_days(db, ym)
        parks_by_code = db.get_parks_by_code()
        allocations = db.list_allocations(plan["id"])
        for a in allocations:
            p_obj = parks_by_code.get(a["park_code"], {})
            a["park_name"] = park_display_name(p_obj) if p_obj else a["park_code"]
            a["slot_label"] = TIME_SLOT_LABELS.get(int(a["slot_row"]), str(a["slot_row"]))
        summary = self._build_allocation_summary(plan, days, allocations, parks_by_code)
        return {
            "ok": True,
            "targetYm": ym,
            "allocations": allocations,
            "summary": summary,
            "days": days,
            "parks": list(parks_by_code.values()),
        }

    def run_auto_allocate(self, target_ym=None, phase="evening"):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        db = self._db()
        plan = db.get_or_create_plan(ym)
        days = build_allocation_demand_days(db, ym)
        if not days:
            return {"ok": False, "message": "練習日が登録されていません。先に「② コート・票数の決定」で予定と公園を設定してください。"}
        parks_by_code = db.get_parks_by_code()
        accounts = self._effective_accounts_for_allocation(db, ym)
        existing = db.list_allocations(plan["id"])
        try:
            result = auto_allocate_plan(
                plan,
                days,
                parks_by_code,
                accounts,
                existing,
                phase=phase,
            )
            db.replace_allocations(
                plan["id"],
                result["allocations"],
                preserve_locked=True,
                phase=phase,
            )
        except Exception as exc:
            return {"ok": False, "message": str(exc)}
        refreshed = self.get_allocations(ym)
        refreshed["warnings"] = result["warnings"]
        refreshed["createdCount"] = result["created_count"]
        refreshed["preservedCount"] = result["preserved_count"]
        return refreshed

    def update_allocation(self, alloc_id, payload):
        data = payload if isinstance(payload, dict) else {}
        db = self._db()
        parks_by_code = db.get_parks_by_code()
        plan = db.get_or_create_plan(self.target_ym)
        all_allocs = db.list_allocations(plan["id"])
        target = next((a for a in all_allocs if a["id"] == int(alloc_id)), None)
        if not target:
            return {"ok": False, "message": "対象の割り振りが見つかりません。"}

        play_date = str(data.get("play_date") or target["play_date"]).strip()
        slot_row = int(data.get("slot_row") or target["slot_row"])
        park_code = str(data.get("park_code") or target["park_code"]).strip()
        park = parks_by_code.get(park_code)
        if not park or not str(park.get("iname", "")).strip():
            return {"ok": False, "message": "指定した公園は施設コード(iname)が未設定です。"}

        for other in all_allocs:
            if (
                other["id"] != target["id"]
                and other["user_id"] == target["user_id"]
                and other["play_date"] == play_date
                and int(other["slot_row"]) == slot_row
            ):
                return {
                    "ok": False,
                    "message": f"同一名義({target['user_id']})に同じ日時・時間帯の重複割り振りはできません。",
                }

        try:
            week_offset, col_index = date_to_grid_position(play_date)
        except ValueError as exc:
            return {"ok": False, "message": str(exc)}

        update_fields = {
            "play_date": play_date,
            "slot_row": slot_row,
            "park_code": park_code,
            "bname": park["bname"],
            "iname": park["iname"],
            "week_offset": week_offset,
            "col_index": col_index,
        }
        if "locked" in data:
            update_fields["locked"] = int(bool(data.get("locked")))
        db.update_allocation(alloc_id, **update_fields)
        return {"ok": True}

    def get_step3_state(self, target_ym=None, auto_init=True):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        self.target_ym = ym
        return {"ok": True, **build_step3_state(self._db(), ym, auto_init=bool(auto_init))}

    def get_step3_ticket_options(self, target_ym=None, payload=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        data = payload if isinstance(payload, dict) else {}
        return get_ticket_edit_options(
            self._db(),
            ym,
            user_id=data.get("user_id"),
            pref_index=data.get("pref_index"),
            play_date=data.get("play_date"),
            slot_row=data.get("slot_row"),
            park_code=data.get("park_code"),
        )

    def mutate_step3_allocation(self, target_ym=None, payload=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        try:
            return mutate_step3_allocation(self._db(), ym, payload)
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def preview_step3_recalculation(self, target_ym=None, unlock_keys=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        parsed_unlock = {tuple(x) for x in (unlock_keys or []) if isinstance(x, (list, tuple)) and len(x) == 2}
        return preview_step3_recalculation(self._db(), ym, unlock_keys=parsed_unlock)

    def apply_step3_recalculation(self, target_ym=None, unlock_keys=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        parsed_unlock = {(str(x[0]), int(x[1])) for x in (unlock_keys or []) if isinstance(x, (list, tuple)) and len(x) == 2}
        return apply_step3_recalculation(self._db(), ym, unlock_keys=parsed_unlock)

    def commit_step3_handoff(self, target_ym=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        return commit_step3_handoff(self._db(), ym)

    def toggle_allocation_lock(self, alloc_id, locked):
        self._db().update_allocation(alloc_id, locked=int(bool(locked)))
        return {"ok": True}

    def clear_allocations(self, target_ym=None, phase=None, preserve_locked=False):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        db = self._db()
        plan = db.get_or_create_plan(ym)
        db.clear_allocations(plan["id"], phase=phase, preserve_locked=bool(preserve_locked))
        return {"ok": True}

    # === Accounts ===
    def list_accounts(self):
        accounts = self._db().list_accounts()
        return {"ok": True, "accounts": accounts}

    def upsert_account(self, payload):
        data = payload if isinstance(payload, dict) else {}
        try:
            self._db().upsert_account(
                user_id=data.get("user_id", ""),
                owner_name=data.get("owner_name", ""),
                password=data.get("password", ""),
                active=int(bool(data.get("active", True))),
                reserve_for_night=int(bool(data.get("reserve_for_night", False))),
                penalty_status=data.get("penalty_status", ""),
                expiry_date=data.get("expiry_date", ""),
                notes=data.get("notes", ""),
            )
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def delete_account(self, user_id):
        self._db().delete_account(user_id)
        return {"ok": True}

    def import_accounts_dialog(self, kind="csv"):
        if not self.window or webview is None:
            return {"ok": False, "message": "ファイルダイアログを利用できません。"}
        file_types = (
            ("Excel (*.xlsx)",)
            if kind == "xlsx"
            else ("CSV (*.csv)", "All files (*.*)")
        )
        selected = self.window.create_file_dialog(
            webview.OPEN_DIALOG,
            allow_multiple=False,
            file_types=file_types,
        )
        if not selected:
            return {"ok": False, "cancelled": True}
        path = selected[0]
        try:
            db = self._db()
            if kind == "xlsx" or str(path).lower().endswith(".xlsx"):
                res = import_accounts_from_xlsx(db, path)
            else:
                res = import_accounts_from_csv(db, path)
            return {"ok": True, **res, "path": path}
        except Exception as exc:
            return {"ok": False, "message": f"取込に失敗しました: {exc}"}

    def import_from_google_sheets(self):
        try:
            res = import_from_google_sheets(self._db(), self.settings)
            return {"ok": True, **res}
        except Exception as exc:
            return {"ok": False, "message": f"Googleシートからの移行に失敗しました: {exc}"}

    def import_from_roster_sheet(self, sheet_url="", tab_name="", replace_existing=True):
        try:
            res = import_from_roster_sheet(
                self._db(),
                self.settings,
                sheet_id_or_url=sheet_url,
                tab_name=tab_name,
                replace_existing=bool(replace_existing),
            )
            return {"ok": True, **res}
        except Exception as exc:
            return {"ok": False, "message": f"名簿シートからの取込に失敗しました: {exc}"}

    def export_csv_dialog(self, dataset, target_ym=None):
        if not self.window or webview is None:
            return {"ok": False, "message": "ファイル保存ダイアログを利用できません。"}
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        default_name = f"{dataset}_{ym}.csv"
        save_path = self.window.create_file_dialog(
            webview.SAVE_DIALOG,
            save_filename=default_name,
        )
        if not save_path:
            return {"ok": False, "cancelled": True}
        target_path = save_path[0] if isinstance(save_path, (list, tuple)) else save_path
        db = self._db()
        try:
            if dataset == "accounts":
                header = ["会員番号", "名義人", "有効", "夜温存", "ペナルティ", "期限", "最終確認", "メモ"]
                rows = [
                    [
                        a["user_id"],
                        a["owner_name"],
                        "1" if a["active"] else "0",
                        "1" if a["reserve_for_night"] else "0",
                        a["penalty_status"],
                        a["expiry_date"],
                        a["last_checked_at"],
                        a["notes"],
                    ]
                    for a in db.list_accounts()
                ]
            elif dataset == "allocations":
                plan = db.get_or_create_plan(ym)
                parks = db.get_parks_by_code()
                header = ["会員番号", "希望", "フェーズ", "日付", "時間帯", "公園", "ロック"]
                rows = [
                    [
                        a["user_id"],
                        a["pref_index"],
                        "夕方" if a["phase"] == "evening" else "夜追加",
                        a["play_date"],
                        TIME_SLOT_LABELS.get(int(a["slot_row"]), str(a["slot_row"])),
                        parks.get(a["park_code"], {}).get("name", a["park_code"]),
                        "1" if a["locked"] else "0",
                    ]
                    for a in db.list_allocations(plan["id"])
                ]
            else:
                res_data = self.get_tool_results(dataset, ym)
                header = res_data["header"]
                rows = res_data["rows"]
            export_rows_to_csv(target_path, header, rows)
            return {"ok": True, "path": str(target_path), "count": len(rows)}
        except Exception as exc:
            return {"ok": False, "message": f"CSV出力に失敗しました: {exc}"}

    # === Results ===
    def get_tool_results(self, tool_key, target_ym=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        tool = next((t for t in TOOL_REGISTRY if t.get("tool_key") == tool_key), None)
        header = list(tool.get("output_header", [])) if tool else []
        raw_rows = self._db().list_tool_results(tool_key, ym)
        rows = []
        summary_counts = {}
        for item in raw_rows:
            if tool_key == "apply":
                row = [
                    item["user_id"],
                    str(item["pref_index"]),
                    item["status"],
                    item["col1"],
                    item["col2"],
                    item["recorded_at"],
                ]
            elif tool_key == "confirm_win":
                row = [
                    item["user_id"],
                    item["col1"],
                    item["col2"],
                    item["col3"],
                    item["status"],
                    item["col4"],
                ]
            else:
                row = [
                    item["user_id"],
                    item["col1"],
                    item["col2"],
                    item["col3"],
                    item["col4"],
                    item["col5"],
                    item["col6"],
                ]
                if header:
                    row = row[: len(header)]
            rows.append(row)

            if tool_key == "reserve" and item["col1"] and item["col1"] not in {"ログイン不可", "一時停止期間中"}:
                key = f"{item['col1']} {item['col2']} {item['col3']}".strip()
                summary_counts[key] = summary_counts.get(key, 0) + 1
            elif tool_key == "elect":
                for d, t, p in ((item["col1"], item["col2"], item["col3"]), (item["col4"], item["col5"], item["col6"])):
                    if d and d not in {"ログイン不可", "一時停止期間中"}:
                        key = f"{d} {t} {p}".strip()
                        summary_counts[key] = summary_counts.get(key, 0) + 1

        summary = [
            {"label": label, "count": count}
            for label, count in sorted(summary_counts.items())
        ]
        return {"ok": True, "toolKey": tool_key, "targetYm": ym, "header": header, "rows": rows, "summary": summary}

    def clear_tool_results(self, tool_key, target_ym=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        db = self._db()
        db.clear_tool_results(tool_key, ym)
        db.clear_progress_rows(f"{tool_key}:{ym}")
        return {"ok": True}

    # === DB Backup / Restore ===
    def backup_db_dialog(self):
        if not self.window or webview is None:
            return {"ok": False, "message": "ファイル保存ダイアログを利用できません。"}
        save_path = self.window.create_file_dialog(
            webview.SAVE_DIALOG,
            save_filename="court_reserve_backup.db",
        )
        if not save_path:
            return {"ok": False, "cancelled": True}
        dest = save_path[0] if isinstance(save_path, (list, tuple)) else save_path
        try:
            self._db().backup_to(dest)
            return {"ok": True, "path": str(dest)}
        except Exception as exc:
            return {"ok": False, "message": f"バックアップに失敗しました: {exc}"}

    def restore_db_dialog(self):
        if not self.window or webview is None:
            return {"ok": False, "message": "ファイル選択ダイアログを利用できません。"}
        selected = self.window.create_file_dialog(
            webview.OPEN_DIALOG,
            allow_multiple=False,
            file_types=("SQLite DB (*.db)", "All files (*.*)"),
        )
        if not selected:
            return {"ok": False, "cancelled": True}
        src = selected[0]
        try:
            self._db().restore_from(src)
            return {"ok": True, "path": str(src)}
        except Exception as exc:
            return {"ok": False, "message": f"復元に失敗しました: {exc}"}

    # === Updates ===
    def get_app_info(self):
        return {
            "version": APP_VERSION,
            "githubRepo": self.settings.get("github_repo", GITHUB_REPO),
            "dbPath": self.settings.get("db_path", str(DEFAULT_DB_PATH)),
            "storageMode": self.settings.get("storage_mode", "sqlite"),
        }

    def check_for_updates(self):
        repo = str(self.settings.get("github_repo", "") or GITHUB_REPO).strip()
        token = str(self.settings.get("github_token", "") or "").strip()
        return fetch_latest_release(github_repo=repo, token=token, current_version=APP_VERSION)

    def install_update(self):
        info = self.check_for_updates()
        if not info.get("ok"):
            return info
        if not info.get("has_update"):
            return {"ok": False, "message": f"現在のバージョン (v{APP_VERSION}) は最新です。"}
        download_url = info.get("download_url")
        if not download_url:
            return {"ok": False, "message": f"現在のOS ({info.get('platform')}) 向けビルドがリリース内に見つかりません。"}
        token = str(self.settings.get("github_token", "") or "").strip()
        try:
            zip_path = download_and_prepare_update(
                download_url,
                expected_sha256=info.get("sha256", ""),
                token=token,
            )
            res = apply_update_and_restart(zip_path)
        except Exception as exc:
            return {"ok": False, "message": f"アップデートに失敗しました: {exc}"}

        if res.get("restarting"):
            def _exit_soon():
                try:
                    if self.window:
                        self.window.destroy()
                except Exception:
                    pass
                os._exit(0)

            threading.Timer(1.2, _exit_soon).start()
        return res

    # === Settings / Help / Diagnostics ===
    def get_settings(self):
        return stringify_settings(self.settings)

    def get_default_settings(self):
        return stringify_default_settings()

    def save_settings(self, settings):
        new_settings, error = coerce_settings(settings)
        if error:
            return {"ok": False, "message": error}
        # 任意空欄の許可（github_token, default_target_ym, roster_tab_name）
        for optional_key in ("github_token", "default_target_ym", "roster_tab_name"):
            if optional_key in settings and not str(settings.get(optional_key, "")).strip():
                new_settings[optional_key] = ""
        try:
            save_settings(new_settings)
        except OSError as exc:
            return {"ok": False, "message": f"設定の保存に失敗しました: {exc}"}
        self.settings = load_settings()
        apply_settings_env(self.settings)
        return {"ok": True}

    def check_settings(self, settings):
        overrides, error = coerce_settings(settings)
        if error:
            return {"ok": False, "report": error}
        ok, report = validate_settings(merge_settings(overrides))
        return {"ok": ok, "report": report}

    def open_file_dialog(self):
        if not self.window or webview is None:
            return ""
        result = self.window.create_file_dialog(
            webview.OPEN_DIALOG,
            allow_multiple=False,
            file_types=("JSON (*.json)", "All files (*.*)"),
        )
        if result:
            return result[0]
        return ""

    def get_help_topics(self):
        return [{"title": title, "body": body} for title, body in build_help_topics()]

    def create_diagnostic_report(self):
        result = create_diagnostic_report(self.settings)
        if not result.get("ok"):
            return {"ok": False, "message": result.get("message", "作成に失敗しました。")}
        return {"ok": True, "path": result.get("path", ""), "dir": result.get("dir", "")}

    # === Fixed Roster Account Management & Monthly Step 1 ===
    def _roster_gateway(self):
        cred_path = str(self.settings.get("sheets_credentials", "") or "").strip()
        return GoogleSheetsRosterGateway(cred_path)

    def get_account_workspace_summary(self, target_ym=None):
        db = self._db()
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        cfg = db.get_roster_sync_config()
        if not cfg.get("spreadsheet_id"):
            cfg["spreadsheet_id"] = (
                extract_spreadsheet_id(self.settings.get("roster_sheet_id"))
                or DEFAULT_ROSTER_SHEET_ID
            )
        if not cfg.get("tab_name"):
            cfg["tab_name"] = str(self.settings.get("roster_tab_name") or "").strip()
        try:
            last_diff = json.loads(cfg.get("last_diff_json") or "{}")
        except Exception:
            last_diff = {}
        wb_counts, _ = get_writeback_summary(db)
        renewal = get_renewal_dashboard(db)
        issues = db.list_roster_issues()
        sid = cfg.get("spreadsheet_id", "")
        roster_url = f"https://docs.google.com/spreadsheets/d/{sid}/edit" if sid else ""
        step1 = get_monthly_step1_state(db, ym)
        in_roster_count = sum(1 for a in db.list_accounts() if int(a.get("in_roster", 1) or 0))
        renewal_total_count = int(renewal["counts"].get("due_soon", 0) or 0) + int(renewal["counts"].get("expired", 0) or 0)
        return {
            "ok": True,
            "roster_config": {
                **cfg,
                "last_diff": last_diff,
                "roster_url": roster_url,
            },
            "in_roster_count": in_roster_count,
            "renewal_total_count": renewal_total_count,
            "issues_count": len(issues),
            "issues": issues,
            "writeback_counts": wb_counts,
            "renewal_counts": renewal["counts"],
            "step1_counts": step1["counts"],
            "step1_stage": step1["stage"],
        }

    def list_fixed_roster_tabs(self, sheet_url=""):
        try:
            db = self._db()
            cfg = db.get_roster_sync_config()
            sid = (
                extract_spreadsheet_id(sheet_url)
                or extract_spreadsheet_id(cfg.get("spreadsheet_id"))
                or extract_spreadsheet_id(self.settings.get("roster_sheet_id"))
                or DEFAULT_ROSTER_SHEET_ID
            )
            info = inspect_fixed_roster_sheet(
                self._roster_gateway(),
                sid,
                tab_name=str(cfg.get("tab_name") or self.settings.get("roster_tab_name") or "").strip(),
            )
            return {"ok": True, **info}
        except Exception as exc:
            return {"ok": False, "message": f"名簿シートのタブ取得に失敗しました: {exc}"}

    def save_fixed_roster_config(self, sheet_url, tab_name):
        sid = extract_spreadsheet_id(sheet_url) or DEFAULT_ROSTER_SHEET_ID
        tab = str(tab_name or "").strip()
        if not tab:
            return {"ok": False, "message": "固定名簿タブ名を指定してください。"}
        db = self._db()
        try:
            info = inspect_fixed_roster_sheet(self._roster_gateway(), sid, tab_name=tab)
            if info.get("header_error"):
                return {"ok": False, "message": info["header_error"]}
            saved = db.save_roster_sync_config(
                spreadsheet_id=sid,
                spreadsheet_title=info.get("spreadsheet_title", ""),
                tab_name=tab,
                column_map_json=json.dumps(info.get("column_map") or {}, ensure_ascii=False),
                last_error="",
            )
            new_settings = dict(self.settings)
            new_settings["roster_sheet_id"] = sid
            new_settings["roster_tab_name"] = tab
            save_settings(new_settings)
            self.settings = load_settings()
            return {"ok": True, "roster_config": saved, **info}
        except Exception as exc:
            return {"ok": False, "message": f"固定名簿の設定確認に失敗しました: {exc}"}

    def sync_fixed_roster(self, target_ym=None, sheet_url="", tab_name=""):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        try:
            res = sync_fixed_roster_sheet(
                self._db(),
                self._roster_gateway(),
                settings=self.settings,
                spreadsheet_id=sheet_url,
                tab_name=tab_name,
                target_ym=ym,
            )
            return res
        except RosterNotConfiguredError as exc:
            return {"ok": False, "error_code": "not_configured", "message": str(exc)}
        except Exception as exc:
            return {
                "ok": False,
                "error_code": "sync_error",
                "keep_config": True,
                "message": f"固定名簿の読み込みに失敗しました: {exc}",
            }

    def open_fixed_roster_in_browser(self):
        cfg = self._db().get_roster_sync_config()
        sid = (
            extract_spreadsheet_id(cfg.get("spreadsheet_id"))
            or extract_spreadsheet_id(self.settings.get("roster_sheet_id"))
            or DEFAULT_ROSTER_SHEET_ID
        )
        url = f"https://docs.google.com/spreadsheets/d/{sid}/edit"
        try:
            webbrowser.open(url)
            return {"ok": True, "url": url}
        except Exception as exc:
            return {"ok": False, "message": f"ブラウザで開けませんでした: {exc}", "url": url}

    def list_roster_accounts(self):
        db = self._db()
        accounts, wb_counts = list_roster_accounts_enriched(db)
        return {
            "ok": True,
            "accounts": accounts,
            "writeback_counts": wb_counts,
            "issues": db.list_roster_issues(),
        }

    def get_renewal_dashboard(self):
        return {"ok": True, **get_renewal_dashboard(self._db())}

    def mark_renewal_requested(self, user_id, target_expiry_date, note=""):
        try:
            req = mark_renewal_req(self._db(), user_id, target_expiry_date, note=note)
            return {"ok": True, "request": req}
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def cancel_renewal_request(self, user_id, target_expiry_date):
        try:
            cancel_renewal_req(self._db(), user_id, target_expiry_date)
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def list_writeback_status(self):
        counts, items = get_writeback_summary(self._db())
        return {"ok": True, "counts": counts, "items": items}

    def retry_writeback(self, item_ids=None):
        try:
            summary = flush_writeback_queue(
                self._db(),
                self._roster_gateway(),
                item_ids=item_ids,
            )
            counts, items = get_writeback_summary(self._db())
            return {**summary, "counts": counts, "items": items}
        except Exception as exc:
            counts, items = get_writeback_summary(self._db())
            return {
                "ok": False,
                "message": f"名簿への反映に失敗しました: {exc}",
                "counts": counts,
                "items": items,
            }

    def get_monthly_step1(self, target_ym=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        self.target_ym = ym
        return {"ok": True, **get_monthly_step1_state(self._db(), ym)}

    def update_monthly_step1_account(self, target_ym, user_id, patch):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        data = patch if isinstance(patch, dict) else {}
        try:
            mc = set_monthly_account_flags(
                self._db(),
                ym,
                user_id,
                reserve_for_night=data.get("reserve_for_night"),
                manual_excluded=data.get("manual_excluded"),
            )
            return {"ok": True, "item": mc}
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def confirm_step1_reserve_decision(self, target_ym=None, decided=True):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        try:
            db = self._db()
            plan = db.get_or_create_plan(ym)
            if str(plan.get("month_closed_at") or "").strip():
                return {"ok": False, "month_closed": True, "message": f"{ym} は月次締め完了済みのため変更できません。"}
            state = get_monthly_step1_state(db, ym)
            db.update_plan(
                ym,
                night_reserve_accounts=state["counts"]["reserved_night_accounts"],
                step1_reserve_decided=1 if decided else 0,
            )
            return {"ok": True, **get_monthly_step1_state(db, ym)}
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def run_limit_check_for_users(self, target_ym=None, user_ids=None, scope="monthly_step1"):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        t_ids = [str(u).strip() for u in (user_ids or []) if str(u).strip()]
        resolved_scope = "" if t_ids else str(scope or "monthly_step1")
        if t_ids:
            self._db().clear_tool_results_for_users("limit", ym, t_ids)
        options = {
            "target_ym": ym,
            "target_user_ids": t_ids,
            "limit_scope": resolved_scope,
            "fresh_fetch": bool(t_ids or resolved_scope == "all_roster"),
        }
        prep = self.prepare_run("tools/アカウント期限確認.py", options=options)
        if not prep.get("ok"):
            return prep
        return self.run_tool("tools/アカウント期限確認.py", options=options)

    # === Monthly Step 2: Court & Vote Planning ===
    def get_step2_state(self, target_ym=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        self.target_ym = ym
        return {"ok": True, **build_step2_state(self._db(), ym)}

    def bulk_add_step2_wed_fri(self, target_ym=None, payload=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        data = payload if isinstance(payload, dict) else {}
        try:
            res = bulk_add_wed_fri_events(
                self._db(),
                ym,
                selected_dates=data.get("selected_dates"),
                desired_courts_17=data.get("desired_courts_17", 3),
                desired_courts_19=data.get("desired_courts_19", 1),
                selected_park_code=data.get("selected_park_code", ""),
            )
            return {**res, "state": build_step2_state(self._db(), ym)}
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def add_step2_event(self, target_ym=None, payload=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        data = payload if isinstance(payload, dict) else {}
        try:
            res = add_plan_event(
                self._db(),
                ym,
                play_date=data.get("play_date", ""),
                event_type=data.get("event_type", "通常練習"),
                selected_park_code=data.get("selected_park_code", ""),
                desired_courts_17=data.get("desired_courts_17", 3),
                desired_courts_19=data.get("desired_courts_19", 1),
                confirm_merge=bool(data.get("confirm_merge", False)),
            )
            if res.get("ok"):
                res["state"] = build_step2_state(self._db(), ym)
            return res
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def update_step2_event(self, target_ym=None, event_id=None, payload=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        data = payload if isinstance(payload, dict) else {}
        try:
            res = update_plan_event(
                self._db(),
                ym,
                int(event_id),
                play_date=data.get("play_date"),
                event_type=data.get("event_type"),
                selected_park_code=data.get("selected_park_code"),
                desired_courts_17=data.get("desired_courts_17"),
                desired_courts_19=data.get("desired_courts_19"),
                confirm_merge=bool(data.get("confirm_merge", False)),
            )
            if res.get("ok"):
                res["state"] = build_step2_state(self._db(), ym)
            return res
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def delete_step2_event(self, target_ym=None, event_id=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        try:
            res = delete_plan_event(self._db(), ym, int(event_id))
            res["state"] = build_step2_state(self._db(), ym)
            return res
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def set_step2_slot_votes(self, target_ym=None, payload=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        data = payload if isinstance(payload, dict) else {}
        try:
            res = set_slot_planned_votes(
                self._db(),
                ym,
                data.get("play_date", ""),
                data.get("park_code", ""),
                int(data.get("slot_row", 5)),
                votes_value=data.get("planned_votes"),
                confirm_current=bool(data.get("confirm_current", False)),
            )
            res["state"] = build_step2_state(self._db(), ym)
            return res
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def fill_step2_recommended_votes(self, target_ym=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        try:
            res = fill_empty_recommended_votes(self._db(), ym)
            res["state"] = build_step2_state(self._db(), ym)
            return res
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def commit_step2_handoff(self, target_ym=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        try:
            return commit_step2_handoff(self._db(), ym)
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    # === Monthly Resume & Steps 4-11 ===
    def get_monthly_resume_summary(self, target_ym=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        self.target_ym = ym
        try:
            return {"ok": True, **get_monthly_resume_summary(self._db(), ym)}
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def get_step4_state(self, target_ym=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        self.target_ym = ym
        try:
            return {"ok": True, **build_step4_state(self._db(), ym)}
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def start_evening_submission(self, target_ym=None, payload=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        data = payload if isinstance(payload, dict) else {}
        try:
            return start_evening_submission(
                self._db(),
                ym,
                op_uids=data.get("op_uids"),
                resume_only=bool(data.get("resume_only", False)),
                mode=str(data.get("mode") or "site").strip(),
            )
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def record_evening_op_outcome(self, target_ym=None, payload=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        data = payload if isinstance(payload, dict) else {}
        try:
            return record_evening_op_outcome(
                self._db(),
                ym,
                data.get("op_uid", ""),
                outcome=data.get("outcome", ""),
                execution_id=data.get("execution_id", ""),
                application_no=data.get("application_no", ""),
                error=data.get("error", ""),
                observed_summary=data.get("observed_summary"),
                allow_matched_correction=bool(data.get("allow_matched_correction", False)),
                correction_reason=str(data.get("correction_reason") or "").strip(),
            )
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def mark_evening_ops_stopped(self, target_ym=None, reason="ユーザー操作により停止", unresolved_as="stopped"):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        try:
            return mark_evening_ops_stopped(self._db(), ym, reason=reason, unresolved_as=unresolved_as)
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def save_site_observations(self, target_ym=None, obs_type="", user_observations=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        try:
            return save_site_observations(self._db(), ym, obs_type, user_observations or {})
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def reconcile_evening_applications(self, target_ym=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        try:
            return reconcile_evening_applications(self._db(), ym)
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def get_step5_state(self, target_ym=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        self.target_ym = ym
        try:
            return {"ok": True, **build_step5_state(self._db(), ym)}
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def adopt_observed_application(self, target_ym=None, payload=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        data = payload if isinstance(payload, dict) else {}
        try:
            return adopt_observed_application(
                self._db(),
                ym,
                data.get("user_id", ""),
                data.get("play_date", ""),
                data.get("slot_row", 5),
                data.get("park_code", ""),
                adopt=bool(data.get("adopt", True)),
                application_no=data.get("application_no", ""),
                note=data.get("note", ""),
            )
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def record_unapplied_skip(self, target_ym=None, op_uid="", reason="今回は見送る"):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        try:
            return record_unapplied_skip(self._db(), ym, op_uid, reason=reason)
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def get_step6_state(self, target_ym=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        self.target_ym = ym
        try:
            return {"ok": True, **build_step6_state(self._db(), ym)}
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def create_or_toggle_night_proposal(self, target_ym=None, payload=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        data = payload if isinstance(payload, dict) else {}
        try:
            return create_or_toggle_night_proposal(
                self._db(),
                ym,
                action_type=data.get("action_type", "add"),
                user_id=data.get("user_id", ""),
                play_date=data.get("play_date", ""),
                slot_row=data.get("slot_row", 0),
                park_code=data.get("park_code", ""),
                target_op_uid=data.get("target_op_uid", ""),
                note=data.get("note", ""),
            )
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def delete_night_proposal(self, target_ym=None, proposal_id=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        try:
            return delete_night_proposal(self._db(), ym, int(proposal_id))
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def keep_evening_without_changes(self, target_ym=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        try:
            return keep_evening_without_changes(self._db(), ym)
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def approve_night_changes(self, target_ym=None, acknowledge_low_votes=False):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        try:
            return approve_night_changes(self._db(), ym, acknowledge_low_votes=bool(acknowledge_low_votes))
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def get_step7_state(self, target_ym=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        self.target_ym = ym
        try:
            return {"ok": True, **build_step7_state(self._db(), ym)}
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def start_night_submission(self, target_ym=None, op_uids=None, mode="site"):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        uids = op_uids
        run_mode = mode
        if isinstance(op_uids, dict):
            run_mode = str(op_uids.get("mode") or mode or "site").strip()
            uids = op_uids.get("op_uids")
        try:
            return start_night_submission(self._db(), ym, op_uids=uids, mode=run_mode)
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def record_night_op_outcome(self, target_ym=None, payload=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        data = payload if isinstance(payload, dict) else {}
        try:
            return record_night_op_outcome(
                self._db(),
                ym,
                data.get("op_uid", ""),
                outcome=data.get("outcome", ""),
                execution_id=data.get("execution_id", ""),
                application_no=data.get("application_no", ""),
                error=data.get("error", ""),
                allow_matched_correction=bool(data.get("allow_matched_correction", False)),
                correction_reason=str(data.get("correction_reason") or "").strip(),
            )
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def mark_night_manual_done(self, target_ym=None, op_uid="", note="サイト上で手動取消・確認済み"):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        try:
            return mark_night_manual_done(self._db(), ym, op_uid, note=note)
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def mark_night_ops_stopped(self, target_ym=None, reason="ユーザー操作により停止", unresolved_as="stopped"):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        try:
            return mark_night_ops_stopped(self._db(), ym, reason=reason, unresolved_as=unresolved_as)
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def reconcile_night_changes(self, target_ym=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        try:
            return reconcile_night_changes(self._db(), ym)
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def reconcile_lottery_outcomes(self, target_ym=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        try:
            return reconcile_lottery_outcomes(self._db(), ym)
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def confirm_lottery_loss(self, target_ym, outcome_uid, note="落選画面で確認済み"):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        try:
            return confirm_lottery_loss(self._db(), ym, outcome_uid, note=note)
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def get_step8_state(self, target_ym=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        self.target_ym = ym
        try:
            return {"ok": True, **build_step8_state(self._db(), ym)}
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def get_step9_state(self, target_ym=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        self.target_ym = ym
        try:
            return {"ok": True, **build_step9_state(self._db(), ym)}
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def toggle_win_selection(self, target_ym=None, outcome_uid="", decision="confirm", note=""):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        try:
            return toggle_win_selection(self._db(), ym, outcome_uid, decision, note=note)
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def skip_all_wins(self, target_ym=None, reason="当月は確保を見送る"):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        try:
            return skip_all_wins(self._db(), ym, reason=reason)
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def get_step10_state(self, target_ym=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        self.target_ym = ym
        try:
            return {"ok": True, **build_step10_state(self._db(), ym)}
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def update_win_confirm_form(self, target_ym=None, outcome_uid="", payload=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        data = payload if isinstance(payload, dict) else {}
        try:
            return update_win_confirm_form(
                self._db(),
                ym,
                outcome_uid,
                purpose=data.get("purpose", ""),
                people_count=data.get("people_count"),
                reservation_no=data.get("reservation_no", ""),
                note=data.get("note", ""),
            )
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def record_win_confirmation(self, target_ym=None, outcome_uid="", payload=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        data = payload if isinstance(payload, dict) else {}
        try:
            return record_win_confirmation(
                self._db(),
                ym,
                outcome_uid,
                status=data.get("status", "confirmed"),
                purpose=data.get("purpose", ""),
                people_count=data.get("people_count"),
                reservation_no=data.get("reservation_no", ""),
                note=data.get("note", ""),
            )
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def reconcile_reservations(self, target_ym=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        try:
            return reconcile_reservations(self._db(), ym)
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def get_step11_state(self, target_ym=None):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        self.target_ym = ym
        try:
            return {"ok": True, **build_step11_state(self._db(), ym)}
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def close_monthly_workflow(self, target_ym=None, closure_note="", force_with_note=False):
        ym = str(target_ym or self.target_ym or default_target_ym()).strip()
        try:
            return close_monthly_workflow(self._db(), ym, closure_note=closure_note, force_with_note=bool(force_with_note))
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

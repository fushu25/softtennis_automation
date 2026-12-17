"""月次ステップ④（夕方申込み実行・途中停止）と⑤（申込内容確認・照合）の業務ロジック。"""

import calendar
from datetime import date, datetime
import json
import re

import core.account_management as account_management
from core.court_allocation import get_step3_state
from core.local_db import default_target_ym, now_jst_tz_iso
from core.planner import TIME_SLOT_LABELS
from core.text_normalizer import TextNormalizer


SENTINEL_FETCH_ERRORS = {"ログイン不可", "一時停止期間中", "取得失敗", "読取失敗"}


def is_within_application_window(target_ym, *, today=None):
    """通常の抽選申込期間（JST利用前月1日〜10日）内かを判定する。"""
    m = re.match(r"^(\d{4})-(\d{2})$", str(target_ym or "").strip())
    if not m:
        return False, f"利用月の形式が不正です: {target_ym}"
    year, month = int(m.group(1)), int(m.group(2))
    prev_year, prev_month = (year - 1, 12) if month == 1 else (year, month - 1)
    start_d = date(prev_year, prev_month, 1)
    end_d = date(prev_year, prev_month, 10)
    ref = today or account_management.today_jst()
    if ref < start_d or ref > end_d:
        return (
            False,
            f"{target_ym} の通常申込期間（{start_d.month}/{start_d.day}〜{end_d.month}/{end_d.day}）外です（本日: {ref.isoformat()}）。",
        )
    return True, ""


def _ts_comparable(raw_ts):
    s = str(raw_ts or "").strip()
    if not s:
        return ""
    s = s.replace("/", "-").replace("T", " ")
    return s[:19]


STEP4_ACTIVE_STATUSES = {
    "pending",
    "planned",
    "retryable",
    "paused",
    "stopped",
    "failed",
    "sending",
    "applied",
    "completed_screen",
    "matched",
    "unknown",
    "not_applied",
    "unapplied",
    "skipped",
    "excluded",
}

STEP4_SENDABLE_STATUSES = {
    "pending",
    "planned",
    "retryable",
    "paused",
    "stopped",
    "failed",
    "not_applied",
    "unapplied",
}


def _safe_json_loads(raw, default):
    text = str(raw or "").strip()
    if not text:
        return default
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, type(default)) else default
    except Exception:
        return default


def _park_label(parks_by_code, park_code):
    p = parks_by_code.get(str(park_code or "").strip(), {})
    return str(p.get("name") or p.get("bname") or park_code or "").strip()


def _normalize_park_code(raw_park, parks_by_code):
    val = str(raw_park or "").strip()
    if not val:
        return ""
    if val in parks_by_code:
        return val
    for code, info in parks_by_code.items():
        if val in {
            str(info.get("name", "")).strip(),
            str(info.get("bname", "")).strip(),
            str(info.get("iname", "")).strip(),
        }:
            return code
    if "猿江" in val:
        return "sarue"
    if "光" in val:
        return "hikari"
    if "舎人" in val:
        return "toneri"
    return val


def _normalize_slot_row(raw_slot):
    val = str(raw_slot or "").strip()
    if val in {"5", "17", "17:00", "17-19", "17:00-19:00"}:
        return 5
    if val in {"6", "19", "19:00", "19-21", "19:00-21:00"}:
        return 6
    if "17" in val:
        return 5
    if "19" in val:
        return 6
    try:
        num = int(val)
        return num if num in (5, 6) else 0
    except ValueError:
        return 0


def _op_slot_key(row):
    return (
        str(row.get("user_id", "")).strip(),
        str(row.get("play_date", "")).strip(),
        int(row.get("slot_row", 0) or 0),
        str(row.get("park_code", "")).strip(),
    )


def _format_op_row(row, accounts_by_id, parks_by_code, *, attempt_counts=None):
    uid = str(row.get("user_id", "")).strip()
    acc = accounts_by_id.get(uid, {})
    sr = int(row.get("slot_row", 0) or 0)
    pk = str(row.get("park_code", "")).strip()
    ph = str(row.get("phase", ""))
    op_uid = str(row.get("op_uid", ""))
    op_type = "manual_cancel" if ph == "night_cancel" else ("adopted_extra" if ph == "adopted_extra" else ("night_add" if ph == "night" else "apply"))
    return {
        "op_uid": op_uid,
        "plan_id": int(row.get("plan_id", 0) or 0),
        "target_ym": str(row.get("target_ym", "")),
        "phase": ph,
        "op_type": op_type,
        "alloc_version": int(row.get("alloc_version", 0) or 0),
        "change_proposal_id": row.get("change_proposal_id"),
        "depends_on_op_uid": str(row.get("depends_on_op_uid") or ""),
        "user_id": uid,
        "owner_name": str(acc.get("owner_name") or "").strip(),
        "pref_index": int(row.get("pref_index", 0) or 0),
        "play_date": str(row.get("play_date", "")),
        "slot_row": sr,
        "slot_label": TIME_SLOT_LABELS.get(sr, str(sr)),
        "park_code": pk,
        "park_name": _park_label(parks_by_code, pk),
        "status": str(row.get("status", "pending")),
        "attempt_count": (attempt_counts or {}).get(op_uid, 0),
        "active_execution_id": str(row.get("active_execution_id", "")),
        "last_execution_id": str(row.get("active_execution_id", "")),
        "application_no": str(row.get("application_no", "")),
        "last_error": str(row.get("last_error", "")),
        "skip_reason": str(row.get("skip_reason", "")),
        "observed_summary": _safe_json_loads(row.get("observed_summary_json"), {}),
        "updated_at": str(row.get("updated_at", "")),
    }


def _check_step3_staleness(plan, step3):
    handoff = _safe_json_loads(plan.get("step3_handoff_json"), {})
    committed_ver = int(handoff.get("alloc_version") or plan.get("alloc_version") or 0)
    committed = bool(committed_ver > 0 and handoff.get("alloc_version"))
    stale_reasons = []
    if committed:
        live_fp = str((step3.get("step1_summary") or {}).get("step1_fingerprint") or "")
        live_pv = int(step3.get("step2_plan_version") or 0)
        if handoff.get("step1_fingerprint") and live_fp and handoff["step1_fingerprint"] != live_fp:
            stale_reasons.append("Step ①の有効名義または夜温存設定が確定後に変更されました。")
        if handoff.get("plan_version") and live_pv and int(handoff["plan_version"]) != live_pv:
            stale_reasons.append("Step ②の計画内容（日付・公園・必要票数）が確定後に変更されました。")
        hv = step3.get("handoff_validation") or {}
        groups = hv.get("blocker_groups")
        if isinstance(groups, list) and groups:
            zero_cap = bool(hv.get("step1_incomplete_zero_capacity"))
            for g in groups:
                if zero_cap and g.get("derived"):
                    continue
                msg = str(g.get("message") or "").strip()
                if msg and msg not in stale_reasons:
                    stale_reasons.append(msg)
        elif hv.get("blockers"):
            for b in hv["blockers"]:
                if b not in stale_reasons:
                    stale_reasons.append(b)
    return committed, committed_ver, handoff, stale_reasons


def _ensure_evening_ops_from_step3(db, plan, target_ym, handoff):
    """Step ③の確定済み割り振りに沿って Step ④の操作行を冪等に同期する。"""
    alloc_version = int(handoff.get("alloc_version") or plan.get("alloc_version") or 0)
    if alloc_version <= 0:
        return []

    existing_ops = db.list_workflow_ops(plan["id"], phase="evening", include_superseded=False)
    ver_rec = db.get_latest_allocation_version(plan["id"], alloc_version)
    if ver_rec and ver_rec.get("allocations"):
        target_allocs = ver_rec["allocations"]
    else:
        target_allocs = [
            a
            for a in db.list_allocations(plan["id"], phase="evening")
            if str(a.get("play_date", "")).startswith(f"{target_ym}-")
        ]

    protected_statuses = {"matched", "applied", "completed_screen", "unknown", "sending"}
    active_by_slot = {}
    active_by_user_pref = {}
    for op in existing_ops:
        if op.get("status") in {"superseded", "cancelled"}:
            continue
        k = _op_slot_key(op)
        up = (str(op.get("user_id", "")).strip(), int(op.get("pref_index", 0) or 0))
        if k not in active_by_slot or op.get("status") in protected_statuses:
            active_by_slot[k] = op
        if up not in active_by_user_pref or op.get("status") in protected_statuses:
            active_by_user_pref[up] = op

    desired_op_uids = set()
    for alloc in target_allocs:
        uid = str(alloc.get("user_id", "")).strip()
        pd = str(alloc.get("play_date", "")).strip()
        sr = int(alloc.get("slot_row", 0) or 0)
        pk = str(alloc.get("park_code", "")).strip()
        pref = int(alloc.get("pref_index", 1) or 1)
        if not uid or not pd or sr not in (5, 6) or not pk:
            continue
        key = (uid, pd, sr, pk)
        existing_prot = None
        cand_slot = active_by_slot.get(key)
        cand_up = active_by_user_pref.get((uid, pref))
        if cand_slot and cand_slot.get("status") in protected_statuses:
            existing_prot = cand_slot
        elif cand_up and cand_up.get("status") in protected_statuses:
            existing_prot = cand_up
        if existing_prot is not None:
            desired_op_uids.add(existing_prot["op_uid"])
            continue
        if cand_slot and int(cand_slot.get("alloc_version") or 0) == alloc_version:
            desired_op_uids.add(cand_slot["op_uid"])
            continue
        op_uid = f"ev:{target_ym}:v{alloc_version}:{uid}:p{pref}"
        desired_op_uids.add(op_uid)
        db.upsert_workflow_op(
            op_uid,
            plan["id"],
            target_ym,
            phase="evening",
            alloc_version=alloc_version,
            user_id=uid,
            pref_index=pref,
            play_date=pd,
            slot_row=sr,
            park_code=pk,
            bname=str(alloc.get("bname") or ""),
            iname=str(alloc.get("iname") or ""),
            status="pending",
        )

    supersede_from = [
        "pending",
        "planned",
        "stopped",
        "paused",
        "retryable",
        "failed",
        "not_applied",
        "unapplied",
        "skipped",
        "excluded",
    ]
    for op in existing_ops:
        if op["op_uid"] in desired_op_uids:
            continue
        if op.get("status") in supersede_from:
            db.transition_workflow_op_status(
                op["op_uid"],
                supersede_from,
                "superseded",
            )

    return db.list_workflow_ops(plan["id"], phase="evening", include_superseded=False)


def get_step4_state(db, target_ym=None, *, today=None):
    """Step ④（夕方申込み実行・途中停止/再開）の画面状態を返す。"""
    ym = str(target_ym or default_target_ym()).strip()
    plan = db.get_or_create_plan(ym)
    step3 = get_step3_state(db, ym, auto_init=False, today=today)
    committed, committed_ver, handoff, stale_reasons = _check_step3_staleness(plan, step3)
    needs_recalc = bool(stale_reasons)

    accounts_by_id = {str(a["user_id"]).strip(): a for a in db.list_accounts()}
    parks_by_code = db.get_parks_by_code()

    if committed:
        ops_raw = _ensure_evening_ops_from_step3(db, plan, ym, handoff)
    else:
        ops_raw = [
            op
            for op in db.list_workflow_ops(plan["id"], phase="evening", include_superseded=False)
            if op.get("status") not in {"superseded", "cancelled"}
        ]

    attempt_counts = {}
    latest_attempt_mode = {}
    for a in db.list_op_attempts():
        k = str(a.get("op_uid") or "")
        attempt_counts[k] = attempt_counts.get(k, 0) + 1
        ex = str(a.get("execution_id") or "").strip()
        if (k, ex) not in latest_attempt_mode:
            latest_attempt_mode[(k, ex)] = str(a.get("mode") or "").strip()

    ops = [
        _format_op_row(op, accounts_by_id, parks_by_code, attempt_counts=attempt_counts)
        for op in ops_raw
        if op.get("status") not in {"superseded", "cancelled"}
    ]
    status_counts = {}
    for op in ops:
        st = op["status"]
        status_counts[st] = status_counts.get(st, 0) + 1

    sendable_count = sum(1 for op in ops if op["status"] in STEP4_SENDABLE_STATUSES)
    sending_count = status_counts.get("sending", 0)
    has_manual_sending = any(
        op["status"] == "sending"
        and (
            str(op.get("active_execution_id") or "").startswith("evman-")
            or latest_attempt_mode.get((op["op_uid"], str(op.get("active_execution_id") or "").strip())) == "manual"
        )
        for op in ops
    )
    unknown_count = status_counts.get("unknown", 0)
    applied_or_matched = (
        status_counts.get("applied", 0)
        + status_counts.get("completed_screen", 0)
        + status_counts.get("matched", 0)
    )
    skipped_count = status_counts.get("skipped", 0) + status_counts.get("excluded", 0)

    in_window, window_reason = is_within_application_window(ym, today=today)
    month_closed = bool(str(plan.get("month_closed_at") or "").strip())

    blockers = []
    if month_closed:
        blockers.append(f"{ym} は月次締め完了済みのため申込みを開始・変更できません。")
    if not committed:
        blockers.append("Step ③で④に渡す内容がまだ確定されていません。")
    if needs_recalc:
        blockers.extend(stale_reasons)
    if not ops and committed:
        blockers.append("送信対象の夕方申込み枠が0件です。")
    if not in_window and sendable_count > 0:
        blockers.append(window_reason)

    can_start = (not blockers) and sendable_count > 0 and sending_count == 0
    is_partial_stopped = (
        status_counts.get("stopped", 0) > 0
        or status_counts.get("paused", 0) > 0
        or status_counts.get("retryable", 0) > 0
        or (applied_or_matched > 0 and sendable_count > 0)
        or (unknown_count > 0 and sendable_count > 0)
    )
    can_go_step5 = (len(ops) > 0 and applied_or_matched > 0) or unknown_count > 0 or bool(
        db.list_site_observations(ym, "applied_list")
    )

    reserved_ids = list(handoff.get("reserved_night_user_ids") or [])

    return {
        "target_ym": ym,
        "month_closed": month_closed,
        "month_closed_at": str(plan.get("month_closed_at") or "").strip(),
        "alloc_version": committed_ver,
        "committed": committed,
        "needs_recalc": needs_recalc,
        "reserved_night_user_ids": reserved_ids,
        "blockers": blockers,
        "ops": ops,
        "summary": {
            "total_ops": len(ops),
            "planned_count": status_counts.get("pending", 0) + status_counts.get("planned", 0),
            "sending_count": sending_count,
            "applied_count": status_counts.get("applied", 0) + status_counts.get("completed_screen", 0),
            "matched_count": status_counts.get("matched", 0),
            "retryable_count": status_counts.get("retryable", 0),
            "stopped_count": status_counts.get("stopped", 0) + status_counts.get("paused", 0),
            "unknown_count": unknown_count,
            "not_applied_count": status_counts.get("not_applied", 0) + status_counts.get("unapplied", 0),
            "skipped_count": skipped_count,
            "sendable_count": sendable_count,
            "sent_or_done_count": applied_or_matched,
        },
        "has_manual_sending": has_manual_sending,
        "can_run_auto_tool": can_start,
        "can_start_submission": can_start,
        "is_partial_stopped": is_partial_stopped,
        "can_go_step5": can_go_step5,
    }


def start_evening_submission(db, target_ym=None, *, op_uids=None, resume_only=False, mode="site", today=None):
    """Step ④の夕方申込み送信を二重送信防止付き (CAS) で開始・再開する。"""
    ym = str(target_ym or default_target_ym()).strip()
    st = get_step4_state(db, ym, today=today)
    if st["blockers"]:
        return {"ok": False, "message": " / ".join(st["blockers"]), "queued_ops": [], "state": st}

    filter_uids = {str(u).strip() for u in (op_uids or []) if str(u).strip()}
    plan = db.get_or_create_plan(ym)
    reserved_night = set(st.get("reserved_night_user_ids") or [])
    run_mode = "manual" if str(mode or "site").strip() == "manual" else "site"
    exec_prefix = "evman" if run_mode == "manual" else "evrun"

    now_str = now_jst_tz_iso()
    execution_id = f"{exec_prefix}-{ym}-{datetime.now().strftime('%Y%m%d%H%M%S%f')}"

    queued_ops = []
    skipped_ops = []
    expected_from = {"pending", "planned", "retryable", "paused", "stopped", "failed", "not_applied", "unapplied"}
    if resume_only:
        expected_from = {"pending", "planned", "retryable", "paused", "stopped", "failed", "not_applied", "unapplied"}

    unknown_users = {
        str(op.get("user_id") or "").strip()
        for op in st["ops"]
        if op.get("status") == "unknown"
    }

    for op in st["ops"]:
        if filter_uids and op["op_uid"] not in filter_uids:
            continue
        if op["user_id"] in reserved_night:
            skipped_ops.append({**op, "skip_reason": "夜温存アカウントは夕方に使用しません"})
            continue
        if op["status"] == "unknown":
            skipped_ops.append({**op, "skip_reason": "結果不明(unknown)のため自動再送せず⑤で確認します"})
            continue
        if op["user_id"] in unknown_users and op["status"] != "matched":
            skipped_ops.append({**op, "skip_reason": "同アカウントに結果不明(unknown)枠があるため再送せず⑤で確認します"})
            continue
        if op["status"] not in expected_from:
            continue

        ok_cas, updated = db.transition_workflow_op_status(
            op["op_uid"],
            list(expected_from),
            "sending",
            execution_id=execution_id,
        )
        if not ok_cas:
            continue
        try:
            db.append_op_attempt(
                op["op_uid"],
                execution_id,
                mode=run_mode,
                status="started",
                detail=f"target_ym={ym}, alloc_version={op['alloc_version']}",
            )
        except Exception as exc:
            db.transition_workflow_op_status(
                op["op_uid"],
                ["sending"],
                op["status"],
                last_error=f"開始記録保存失敗のため送信中止: {exc}",
            )
            return {
                "ok": False,
                "message": f"送信開始の記録に失敗したため実行を中止しました: {exc}",
                "execution_id": execution_id,
                "queued_ops": [],
                "skipped_ops": skipped_ops,
                "state": get_step4_state(db, ym, today=today),
            }
        queued_ops.append(updated)

    if not queued_ops:
        return {
            "ok": False,
            "message": "送信可能な未送信・再送対象枠がありません（送信中・送信済み・結果不明の枠は自動再送されません）。",
            "execution_id": execution_id,
            "queued_ops": [],
            "skipped_ops": skipped_ops,
            "state": get_step4_state(db, ym, today=today),
        }

    return {
        "ok": True,
        "execution_id": execution_id,
        "started_at": now_str,
        "queued_ops": queued_ops,
        "skipped_ops": skipped_ops,
        "plan_id": plan["id"],
        "state": get_step4_state(db, ym, today=today),
    }


def record_evening_op_outcome(
    db,
    target_ym,
    op_uid,
    *,
    outcome,
    execution_id="",
    application_no="",
    error="",
    observed_summary=None,
    allow_matched_correction=False,
    correction_reason="",
):
    """Step ④の1件ごとの実行結果（送信済み/再試行可能/停止/結果不明/見送り）を原子的に記録する。"""
    ym = str(target_ym or default_target_ym()).strip()
    valid_outcomes = {"applied", "completed_screen", "retryable", "paused", "stopped", "unknown", "failed", "skipped"}
    if outcome not in valid_outcomes:
        return {"ok": False, "message": f"不正な結果ステータスです: {outcome}"}

    plan = db.get_or_create_plan(ym)
    if plan.get("month_closed_at"):
        return {"ok": False, "month_closed": True, "message": "この対象月は月締め済みのため更新できません。"}

    op = db.get_workflow_op(op_uid)
    if not op or str(op.get("target_ym", "")) != ym or op.get("phase") != "evening":
        return {"ok": False, "message": "指定された対象月・夕方操作が見つかりません。"}

    reason_str = str(correction_reason or "").strip()
    is_matched_correction = False
    if op.get("status") == "matched":
        if not allow_matched_correction or not reason_str:
            return {
                "ok": False,
                "protected_matched": True,
                "message": "サイト一致済みの枠は通常操作では変更できません。サイト上の取消とは別に記録のみ訂正する場合は、理由を入力して「記録訂正」を実行してください。",
                "state": get_step4_state(db, ym),
            }
        is_matched_correction = True
        prev_obs = _safe_json_loads(op.get("observed_summary_json"), {})
        corrections = list(prev_obs.get("corrections") or []) if isinstance(prev_obs.get("corrections"), list) else []
        corrections.append(
            {
                "at": now_jst_tz_iso(),
                "from": "matched",
                "to": outcome,
                "reason": reason_str,
                "note": "記録訂正（サイトの申込み取消ではない）",
            }
        )
        observed_summary = {
            **prev_obs,
            **(observed_summary if isinstance(observed_summary, dict) else {}),
            "corrections": corrections,
        }
        error = f"[記録訂正] {reason_str}"

    req_exec = str(execution_id or "").strip()
    active_exec = str(op.get("active_execution_id") or "").strip()
    if req_exec and active_exec and req_exec != active_exec:
        db.finish_op_attempt(
            op_uid,
            req_exec,
            status=f"stale:{outcome}",
            application_no=application_no,
            detail=f"stale execution ignored (active={active_exec}): {error}".strip(),
        )
        return {
            "ok": False,
            "stale_execution": True,
            "message": "古い実行IDからの状態更新を無視しました。",
        }

    summary_json = json.dumps(observed_summary, ensure_ascii=False) if observed_summary is not None else None
    exec_ref = str(req_exec or active_exec).strip()
    ok_cas, updated = db.transition_workflow_op_status(
        op_uid,
        list(STEP4_ACTIVE_STATUSES),
        outcome,
        execution_id=exec_ref,
        expected_execution_id=req_exec or None,
        application_no=application_no,
        last_error=error,
        skip_reason=error if outcome == "skipped" else None,
        observed_summary_json=summary_json,
    )
    if not ok_cas:
        if req_exec:
            db.finish_op_attempt(
                op_uid,
                req_exec,
                status=f"stale:{outcome}",
                application_no=application_no,
                detail=error or "execution mismatch during status update",
            )
            return {
                "ok": False,
                "stale_execution": True,
                "message": "実行IDの不一致により操作状態を更新できませんでした。",
            }
        return {"ok": False, "message": "操作状態を更新できませんでした。"}

    if is_matched_correction:
        db.append_op_attempt(
            op_uid,
            exec_ref or f"correct-{datetime.now().strftime('%Y%m%d%H%M%S%f')}",
            mode="correction",
            status=f"corrected:{outcome}",
            application_no=application_no,
            detail=f"記録訂正(サイト取消ではない): {reason_str}",
        )
    elif exec_ref:
        db.finish_op_attempt(
            op_uid,
            exec_ref,
            status=outcome,
            application_no=application_no,
            detail=error,
        )

    return {"ok": True, "op": updated, "state": get_step4_state(db, ym)}


def mark_evening_ops_stopped(db, target_ym, *, reason="ユーザー操作により停止", execution_id="", unresolved_as="stopped"):
    """途中停止時に未確定の送信中項目を停止/結果不明へ安全に戻し、送信済み分は保持する。"""
    ym = str(target_ym or default_target_ym()).strip()
    target_status = "unknown" if unresolved_as == "unknown" else "stopped"
    plan = db.get_or_create_plan(ym)
    if plan.get("month_closed_at"):
        return {"ok": False, "month_closed": True, "message": "この対象月は月締め済みです。", "stopped_count": 0}
    ops = db.list_workflow_ops(plan["id"], phase="evening", include_superseded=False)
    req_exec = str(execution_id or "").strip()
    updated_count = 0
    for op in ops:
        if op.get("status") != "sending":
            continue
        active_exec = str(op.get("active_execution_id") or "").strip()
        if req_exec and active_exec and req_exec != active_exec:
            continue
        exec_ref = str(req_exec or active_exec).strip()
        latest_attempt = db.get_latest_op_attempt(op["op_uid"], exec_ref)
        is_submitting = bool(latest_attempt and str(latest_attempt.get("status") or "").strip() == "submitting")
        op_target = "unknown" if (target_status == "unknown" or is_submitting) else target_status
        op_reason = (
            "送信実行後の未確定枠を結果不明として保護"
            if (op_target == "unknown" and target_status != "unknown")
            else reason
        )
        ok_cas, _ = db.transition_workflow_op_status(
            op["op_uid"],
            ["sending"],
            op_target,
            execution_id=exec_ref,
            expected_execution_id=req_exec or None,
            last_error=op_reason,
        )
        if ok_cas:
            updated_count += 1
            if exec_ref:
                db.finish_op_attempt(op["op_uid"], exec_ref, status=op_target, detail=op_reason)
    return {
        "ok": True,
        "stopped_count": updated_count,
        "state": get_step4_state(db, ym),
    }


def _grid_position_to_date(year, month, week_offset, col_index):
    month_days = calendar.monthrange(int(year), int(month))[1]
    wo = int(week_offset)
    ci = int(col_index)
    day = wo * 7 + ci if wo <= 3 else (month_days - 7) + ci
    return f"{int(year):04d}-{int(month):02d}-{day:02d}"


def _normalize_observation_record(rec, target_ym, parks_by_code):
    if not isinstance(rec, dict):
        return None
    if str(rec.get("record_type") or "").strip() == "loss_confirmed_marker":
        return None
    if rec.get("loss_confirmed") is True and not str(rec.get("play_date") or "").strip():
        return None
    if str(rec.get("status") or "").strip() == "SKIP":
        return None
    raw_pd = str(rec.get("play_date") or "").strip()
    raw_status = str(rec.get("status_label") or rec.get("status") or "").strip()
    raw_park = str(rec.get("park_code") or rec.get("park") or rec.get("bname") or rec.get("court") or "").strip()
    if raw_pd in SENTINEL_FETCH_ERRORS or raw_park in SENTINEL_FETCH_ERRORS or raw_status in SENTINEL_FETCH_ERRORS:
        return None
    sport = str(rec.get("sport") or "テニス").strip()
    pd = raw_pd
    if not pd and rec.get("week_offset") not in (None, "") and rec.get("col_index") not in (None, ""):
        try:
            year_s, mon_s = target_ym.split("-", 1)
            pd = _grid_position_to_date(int(year_s), int(mon_s), int(rec["week_offset"]), int(rec["col_index"]))
        except Exception:
            pd = ""
    elif pd:
        pd = TextNormalizer.resolve_date_for_target_ym(pd, target_ym) or pd
    sr = _normalize_slot_row(rec.get("slot_row") or rec.get("time_slot") or rec.get("time"))
    pk = _normalize_park_code(raw_park, parks_by_code)
    rec_ym = pd[:7] if len(pd) >= 7 else str(rec.get("target_ym") or "").strip()
    is_target_ym = (rec_ym == target_ym) if rec_ym else True
    is_tennis = ("テニス" in sport) or (sport == "")
    return {
        "user_id": str(rec.get("user_id") or "").strip(),
        "play_date": pd,
        "slot_row": sr,
        "park_code": pk,
        "sport": sport,
        "is_tennis": is_tennis,
        "is_target_ym": is_target_ym,
        "application_no": str(rec.get("application_no") or "").strip(),
        "status_label": str(rec.get("status_label") or rec.get("status") or "").strip(),
        "outcome": str(rec.get("outcome") or "").strip().lower(),
        "loss_confirmed": bool(rec.get("loss_confirmed")),
        "raw": rec,
    }


def save_site_observations(db, target_ym, obs_type, user_observations, *, observed_at=""):
    """アカウント単位のサイト取得結果（applied_list / elect / reserve）を保存する。失敗・途中欠落時は前回okを保持。"""
    ym = str(target_ym or default_target_ym()).strip()
    if obs_type not in {"applied_list", "elect", "reserve"}:
        raise ValueError(f"未対応の obs_type です: {obs_type}")
    stamp = observed_at or now_jst_tz_iso()
    saved = 0
    for uid, entry in (user_observations or {}).items():
        u = str(uid).strip()
        if not u:
            continue
        if isinstance(entry, list):
            fetch_status = "ok"
            records = list(entry)
            error_detail = ""
        elif isinstance(entry, dict):
            fetch_status = str(entry.get("fetch_status") or "ok").strip()
            if entry.get("is_complete") is False and fetch_status == "ok":
                fetch_status = "partial"
            records = list(entry.get("records")) if isinstance(entry.get("records"), list) else []
            if entry.get("loss_confirmed") and fetch_status == "ok":
                has_marker = any(isinstance(r, dict) and r.get("record_type") == "loss_confirmed_marker" for r in records)
                if not has_marker:
                    records.append({"record_type": "loss_confirmed_marker", "loss_confirmed": True})
            error_detail = str(entry.get("error_detail") or entry.get("error") or "").strip()
            if fetch_status != "ok" and not error_detail:
                error_detail = "一覧の取得が途中で欠落または失敗しました（再照合が必要）"
        else:
            continue
        db.upsert_site_observation(
            ym,
            obs_type,
            u,
            fetch_status=fetch_status,
            observed_at=stamp,
            records=records,
            error_detail=error_detail,
        )
        saved += 1
    return {"ok": True, "target_ym": ym, "obs_type": obs_type, "saved_count": saved, "observed_at": stamp}


def sync_tool_results_to_observations(db, target_ym, obs_type, *, force=False):
    """既存 tool_results (applied_list / elect / reserve) があれば monthly_site_observations に取り込む。"""
    ym = str(target_ym or default_target_ym()).strip()
    rows = db.list_tool_results(obs_type, ym)
    if not rows:
        return 0
    parks_by_code = db.get_parks_by_code()
    existing_obs = {o["user_id"]: o for o in db.list_site_observations(ym, obs_type)}
    rows_by_user = {}
    for row in rows:
        uid = str(row.get("user_id", "")).strip()
        if uid:
            rows_by_user.setdefault(uid, []).append(row)

    by_user = {}
    for uid, urows in rows_by_user.items():
        existing = existing_obs.get(uid)
        latest_row_ts = max(
            (_ts_comparable(r.get("updated_at") or r.get("created_at") or r.get("recorded_at") or "") for r in urows),
            default="",
        )
        obs_ts = _ts_comparable((existing or {}).get("observed_at") or "")
        if not force and existing and obs_ts and latest_row_ts and latest_row_ts <= obs_ts:
            continue

        if obs_type == "applied_list":
            row = urows[-1]
            c1 = str(row.get("col1", "")).strip()
            status_val = str(row.get("status", "")).strip()
            if c1 in SENTINEL_FETCH_ERRORS or status_val == "SKIP":
                by_user[uid] = {"fetch_status": "failed", "records": [], "error_detail": c1 or status_val or "SKIP"}
                continue
            recs = []
            for base in (1, 4):
                court = str(row.get(f"col{base}", "")).strip()
                date_str = str(row.get(f"col{base + 1}", "")).strip()
                time_str = str(row.get(f"col{base + 2}", "")).strip()
                if court in SENTINEL_FETCH_ERRORS or date_str in SENTINEL_FETCH_ERRORS:
                    by_user[uid] = {
                        "fetch_status": "failed",
                        "records": [],
                        "error_detail": court if court in SENTINEL_FETCH_ERRORS else date_str,
                    }
                    recs = None
                    break
                if court or date_str:
                    resolved_date = TextNormalizer.resolve_date_for_target_ym(date_str, ym) or date_str
                    recs.append(
                        {
                            "user_id": uid,
                            "play_date": resolved_date,
                            "slot_row": _normalize_slot_row(time_str),
                            "park_code": _normalize_park_code(court, parks_by_code),
                            "sport": "テニス",
                        }
                    )
            if recs is not None:
                by_user[uid] = {
                "fetch_status": "ok",
                "records": recs,
                "loss_confirmed": status_val == "LOSE",
            }
        elif obs_type == "elect":
            row = urows[-1]
            c1 = str(row.get("col1", "")).strip()
            status_val = str(row.get("status", "")).strip()
            if c1 in SENTINEL_FETCH_ERRORS or status_val == "SKIP":
                by_user[uid] = {"fetch_status": "failed", "records": [], "error_detail": c1 or status_val or "SKIP"}
                continue
            recs = []
            for d_col, t_col, p_col in (("col1", "col2", "col3"), ("col4", "col5", "col6")):
                d_val = str(row.get(d_col, "")).strip()
                t_val = str(row.get(t_col, "")).strip()
                p_val = str(row.get(p_col, "")).strip()
                if d_val and p_val:
                    resolved_date = TextNormalizer.resolve_date_for_target_ym(d_val, ym) or d_val
                    recs.append(
                        {
                            "user_id": uid,
                            "play_date": resolved_date,
                            "slot_row": _normalize_slot_row(t_val),
                            "park_code": _normalize_park_code(p_val, parks_by_code),
                            "sport": "テニス",
                        }
                    )
            by_user[uid] = {
                "fetch_status": "ok",
                "records": recs,
                "loss_confirmed": status_val == "LOSE",
            }
        elif obs_type == "reserve":
            failed_reason = ""
            recs = []
            for row in urows:
                c1 = str(row.get("col1", "")).strip()
                status_val = str(row.get("status", "")).strip()
                if c1 in SENTINEL_FETCH_ERRORS or status_val == "SKIP":
                    failed_reason = c1 or status_val or "SKIP"
                    break
                d_val = c1
                t_val = str(row.get("col2", "")).strip()
                p_val = str(row.get("col3", "")).strip()
                if d_val and p_val:
                    resolved_date = TextNormalizer.resolve_date_for_target_ym(d_val, ym) or d_val
                    recs.append(
                        {
                            "user_id": uid,
                            "play_date": resolved_date,
                            "slot_row": _normalize_slot_row(t_val),
                            "park_code": _normalize_park_code(p_val, parks_by_code),
                            "sport": "テニス",
                        }
                    )
            if failed_reason:
                by_user[uid] = {"fetch_status": "failed", "records": [], "error_detail": failed_reason}
            else:
                by_user[uid] = {
                "fetch_status": "ok",
                "records": recs,
                "loss_confirmed": status_val == "LOSE",
            }
    if by_user:
        save_site_observations(db, ym, obs_type, by_user)
    return len(by_user)


def reconcile_evening_applications(db, target_ym=None):
    """Step ⑤: ④の予定・送信記録とサイトの申込み内容確認結果を突合し、未反映・予定外・他種目・取得失敗を分離する。"""
    ym = str(target_ym or default_target_ym()).strip()
    sync_tool_results_to_observations(db, ym, "applied_list")
    plan = db.get_or_create_plan(ym)
    step3 = get_step3_state(db, ym, auto_init=False)
    committed, _, handoff, _ = _check_step3_staleness(plan, step3)
    if committed:
        _ensure_evening_ops_from_step3(db, plan, ym, handoff)

    parks_by_code = db.get_parks_by_code()
    ev_ops = db.list_workflow_ops(plan["id"], phase="evening", include_superseded=False)
    active_ops = [op for op in ev_ops if op.get("status") not in {"superseded", "cancelled"}]
    adopted_ops = [
        op
        for op in db.list_workflow_ops(plan["id"], phase="adopted_extra", include_superseded=False)
        if op.get("status") != "cancelled"
    ]

    obs_rows = db.list_site_observations(ym, "applied_list")
    obs_by_user = {str(o["user_id"]).strip(): o for o in obs_rows}

    matched_record_keys = set()
    other_scope_observations = []
    valid_records_by_user = {}

    for uid, obs in obs_by_user.items():
        if obs.get("fetch_status") != "ok":
            continue
        valid_recs = []
        for raw_rec in _safe_json_loads(obs.get("raw_records_json"), []):
            norm = _normalize_observation_record(raw_rec, ym, parks_by_code)
            if not norm:
                continue
            norm["user_id"] = uid
            if not norm["is_tennis"] or not norm["is_target_ym"]:
                other_scope_observations.append(
                    {
                        **norm,
                        "reason": "他種目" if not norm["is_tennis"] else "他月の申込み",
                    }
                )
                continue
            valid_recs.append(norm)
        valid_records_by_user[uid] = valid_recs

    matched_count = 0
    not_applied_count = 0
    fetch_failed_ops_count = 0

    _status_rank = {
        "matched": 0,
        "applied": 1,
        "completed_screen": 2,
        "unknown": 3,
        "sending": 4,
        "retryable": 5,
        "paused": 6,
        "stopped": 7,
        "failed": 8,
        "not_applied": 9,
        "unapplied": 9,
        "planned": 10,
        "pending": 10,
        "skipped": 11,
        "excluded": 11,
    }
    active_ops.sort(
        key=lambda op: (
            _status_rank.get(str(op.get("status", "")), 99),
            int(op.get("pref_index") or 0),
            int(op.get("id") or 0),
        )
    )

    for ad in adopted_ops:
        uid = str(ad.get("user_id", "")).strip()
        for idx, rec in enumerate(valid_records_by_user.get(uid, [])):
            if (uid, idx) in matched_record_keys:
                continue
            if (uid, rec["play_date"], rec["slot_row"], rec["park_code"]) == _op_slot_key(ad):
                matched_record_keys.add((uid, idx))
                break

    for op in active_ops:
        uid = str(op.get("user_id", "")).strip()
        if uid not in obs_by_user:
            continue
        obs = obs_by_user[uid]
        if obs.get("fetch_status") != "ok":
            fetch_failed_ops_count += 1
            db.upsert_workflow_op(
                op["op_uid"],
                plan["id"],
                ym,
                phase=op["phase"],
                last_error=f"申込内容確認の取得失敗: {obs.get('error_detail') or '通信エラー'}",
            )
            continue

        target_key = (
            uid,
            str(op.get("play_date", "")).strip(),
            int(op.get("slot_row", 0) or 0),
            str(op.get("park_code", "")).strip(),
        )
        found = None
        for idx, rec in enumerate(valid_records_by_user.get(uid, [])):
            if (uid, idx) in matched_record_keys:
                continue
            if (uid, rec["play_date"], rec["slot_row"], rec["park_code"]) == target_key:
                found = (idx, rec)
                break

        if found is not None:
            idx, rec = found
            matched_record_keys.add((uid, idx))
            if op.get("status") not in {"skipped", "excluded"}:
                db.transition_workflow_op_status(
                    op["op_uid"],
                    list(STEP4_ACTIVE_STATUSES),
                    "matched",
                    application_no=rec.get("application_no") or op.get("application_no", ""),
                    last_error="",
                    observed_summary_json=json.dumps(rec, ensure_ascii=False),
                )
                matched_count += 1
        else:
            if op.get("status") not in {"skipped", "excluded", "pending", "planned"}:
                db.transition_workflow_op_status(
                    op["op_uid"],
                    list(STEP4_ACTIVE_STATUSES),
                    "not_applied",
                    last_error="サイト上の申込み一覧に該当枠が見つかりませんでした。",
                )
                not_applied_count += 1
            elif op.get("status") in {"pending", "planned"}:
                db.upsert_workflow_op(
                    op["op_uid"],
                    plan["id"],
                    ym,
                    phase=op["phase"],
                    status="not_applied",
                    last_error="未送信のままサイト照合に到達しました。",
                )
                not_applied_count += 1

    next_rev = int(plan.get("evening_reconcile_version", 0) or 0) + 1
    db.update_plan(ym, evening_reconcile_version=next_rev)

    return {
        "ok": True,
        "target_ym": ym,
        "reconcile_version": next_rev,
        "matched_count": matched_count,
        "not_applied_count": not_applied_count,
        "fetch_failed_count": fetch_failed_ops_count,
        "other_scope_observations": other_scope_observations,
        "state": get_step5_state(db, ym),
    }


def adopt_observed_application(
    db,
    target_ym,
    user_id,
    play_date,
    slot_row,
    park_code,
    *,
    adopt=True,
    application_no="",
    note="",
):
    """Step ⑤で見つかった予定外のサイト上申込みをこの月の夕方確定分に編入する。"""
    ym = str(target_ym or default_target_ym()).strip()
    plan = db.get_or_create_plan(ym)
    if plan.get("month_closed_at"):
        return {"ok": False, "month_closed": True, "message": "この対象月は月締め済みのため更新できません。"}
    uid = str(user_id).strip()
    pd = str(play_date).strip()
    sr = int(slot_row)
    pk = str(park_code).strip()
    op_uid = f"ev_extra:{plan['id']}:{uid}:{pd}:{sr}:{pk}"

    if not adopt:
        db.upsert_workflow_op(
            op_uid,
            plan["id"],
            ym,
            phase="adopted_extra",
            user_id=uid,
            play_date=pd,
            slot_row=sr,
            park_code=pk,
            status="cancelled",
            skip_reason=note or "予定外申込みをこの月対象外として除外",
        )
        return {"ok": True, "state": get_step5_state(db, ym)}

    db.upsert_workflow_op(
        op_uid,
        plan["id"],
        ym,
        phase="adopted_extra",
        alloc_version=int(plan.get("alloc_version") or 1),
        user_id=uid,
        pref_index=0,
        play_date=pd,
        slot_row=sr,
        park_code=pk,
        status="matched",
        application_no=application_no,
        last_error="",
        skip_reason=note,
        observed_summary_json=json.dumps(
            {
                "user_id": uid,
                "play_date": pd,
                "slot_row": sr,
                "park_code": pk,
                "sport": "テニス",
                "adopted": True,
                "note": note,
            },
            ensure_ascii=False,
        ),
    )
    return {"ok": True, "op_uid": op_uid, "state": get_step5_state(db, ym)}


def record_unapplied_skip(db, target_ym, op_uid, *, reason="今回は見送る"):
    """Step ⑤の未反映枠について「今回は見送る」理由を記録して次工程へ進める状態にする。"""
    ym = str(target_ym or default_target_ym()).strip()
    plan = db.get_or_create_plan(ym)
    if plan.get("month_closed_at"):
        return {"ok": False, "month_closed": True, "message": "この対象月は月締め済みのため更新できません。"}
    op = db.get_workflow_op(op_uid)
    if not op or str(op.get("target_ym", "")) != ym:
        return {"ok": False, "message": "指定された操作が見つかりません。"}
    if op.get("status") == "matched":
        return {
            "ok": False,
            "protected_matched": True,
            "message": "サイト一致済みの枠は見送りへ変更できません（サイトの申込みは取り消されません）。",
            "state": get_step5_state(db, ym),
        }
    ok_cas, updated = db.transition_workflow_op_status(
        op_uid,
        list(STEP4_ACTIVE_STATUSES),
        "skipped",
        skip_reason=str(reason or "今回は見送る").strip(),
    )
    if not ok_cas:
        return {"ok": False, "message": "状態を見送りへ更新できませんでした。"}
    return {"ok": True, "op": updated, "state": get_step5_state(db, ym)}


def get_step5_state(db, target_ym=None):
    """Step ⑤（夕方申込み内容の確認・確定結果）の画面状態を返す。"""
    ym = str(target_ym or default_target_ym()).strip()
    plan = db.get_or_create_plan(ym)
    accounts_by_id = {str(a["user_id"]).strip(): a for a in db.list_accounts()}
    parks_by_code = db.get_parks_by_code()

    ev_ops = db.list_workflow_ops(plan["id"], phase="evening", include_superseded=False)
    extra_ops = db.list_workflow_ops(plan["id"], phase="adopted_extra", include_superseded=False)
    active_ops = [op for op in (ev_ops + extra_ops) if op.get("status") not in {"superseded", "cancelled"}]

    obs_rows = db.list_site_observations(ym, "applied_list")
    obs_by_user = {str(o["user_id"]).strip(): o for o in obs_rows}

    matched_ops = []
    unverified_ops = []
    missing_ops = []
    fetch_failed_ops = []
    skipped_ops = []
    planned_keys = set()

    for op in active_ops:
        formatted = _format_op_row(op, accounts_by_id, parks_by_code)
        uid = formatted["user_id"]
        planned_keys.add((uid, formatted["play_date"], formatted["slot_row"], formatted["park_code"]))
        obs = obs_by_user.get(uid)
        formatted["observation_status"] = obs.get("fetch_status") if obs else "not_fetched"
        formatted["observed_at"] = obs.get("observed_at", "") if obs else ""

        if formatted["status"] == "matched":
            if obs and obs.get("fetch_status") != "ok":
                formatted["recheck_fetch_failed"] = True
                formatted["fetch_error"] = obs.get("error_detail") or "今回読取失敗（前回一致を保持）"
                formatted["last_ok_observed_at"] = obs.get("last_ok_observed_at", "")
            else:
                formatted["recheck_fetch_failed"] = False
                formatted["fetch_error"] = ""
            matched_ops.append(formatted)
        elif formatted["status"] in {"skipped", "excluded"}:
            skipped_ops.append(formatted)
        elif obs and obs.get("fetch_status") != "ok":
            formatted["fetch_error"] = obs.get("error_detail") or "取得失敗"
            formatted["last_ok_observed_at"] = obs.get("last_ok_observed_at", "")
            fetch_failed_ops.append(formatted)
        elif formatted["status"] in {"not_applied", "unapplied", "stopped", "retryable", "paused", "failed", "unknown"}:
            missing_ops.append(formatted)
        else:
            unverified_ops.append(formatted)

    extra_observations = []
    other_scope_observations = []
    fetch_failed_users = []

    for uid, obs in obs_by_user.items():
        acc = accounts_by_id.get(uid, {})
        if obs.get("fetch_status") != "ok":
            fetch_failed_users.append(
                {
                    "user_id": uid,
                    "owner_name": str(acc.get("owner_name") or "").strip(),
                    "fetch_status": obs.get("fetch_status", "failed"),
                    "error_detail": obs.get("error_detail") or "取得失敗",
                    "last_ok_observed_at": obs.get("last_ok_observed_at", ""),
                    "last_ok_records": _safe_json_loads(obs.get("last_ok_records_json"), []),
                }
            )
            continue

        for raw_rec in _safe_json_loads(obs.get("raw_records_json"), []):
            norm = _normalize_observation_record(raw_rec, ym, parks_by_code)
            if not norm:
                continue
            norm["user_id"] = uid
            norm["owner_name"] = str(acc.get("owner_name") or "").strip()
            norm["park_name"] = _park_label(parks_by_code, norm["park_code"])
            norm["slot_label"] = TIME_SLOT_LABELS.get(norm["slot_row"], str(norm["slot_row"]))

            if not norm["is_tennis"] or not norm["is_target_ym"]:
                norm["reason"] = "他種目" if not norm["is_tennis"] else "他月"
                other_scope_observations.append(norm)
                continue

            key = (uid, norm["play_date"], norm["slot_row"], norm["park_code"])
            if key not in planned_keys:
                extra_observations.append(norm)

    slot_summary_map = {}
    for op in active_ops:
        is_extra = op.get("phase") == "adopted_extra"
        if is_extra and op.get("status") != "matched":
            continue
        key = (op["play_date"], op["park_code"], int(op["slot_row"]))
        bucket = slot_summary_map.setdefault(
            key,
            {
                "play_date": op["play_date"],
                "park_code": op["park_code"],
                "park_name": _park_label(parks_by_code, op["park_code"]),
                "slot_row": int(op["slot_row"]),
                "slot_label": TIME_SLOT_LABELS.get(int(op["slot_row"]), str(op["slot_row"])),
                "planned_count": 0,
                "confirmed_count": 0,
                "missing_count": 0,
                "skipped_count": 0,
            },
        )
        if not is_extra:
            bucket["planned_count"] += 1
        if op.get("status") == "matched":
            bucket["confirmed_count"] += 1
        elif op.get("status") in {"skipped", "excluded"}:
            bucket["skipped_count"] += 1
        else:
            bucket["missing_count"] += 1

    per_slot_summary = sorted(
        slot_summary_map.values(),
        key=lambda r: (r["play_date"], r["slot_row"], r["park_code"]),
    )

    unresolved_count = len(unverified_ops) + len(missing_ops) + len(fetch_failed_ops)
    can_proceed_to_step6 = (len(matched_ops) + len(skipped_ops) > 0) and unresolved_count == 0

    return {
        "target_ym": ym,
        "reconcile_version": int(plan.get("evening_reconcile_version", 0) or 0),
        "matched_ops": matched_ops,
        "unverified_ops": unverified_ops,
        "missing_ops": missing_ops,
        "fetch_failed_ops": fetch_failed_ops,
        "skipped_ops": skipped_ops,
        "extra_observations": extra_observations,
        "other_scope_observations": other_scope_observations,
        "fetch_failed_users": fetch_failed_users,
        "per_slot_summary": per_slot_summary,
        "summary": {
            "total_planned": sum(1 for o in active_ops if o.get("phase") != "adopted_extra"),
            "matched_count": len(matched_ops),
            "unverified_count": len(unverified_ops),
            "missing_count": len(missing_ops),
            "fetch_failed_count": len(fetch_failed_ops) + len(fetch_failed_users),
            "skipped_count": len(skipped_ops),
            "extra_count": len(extra_observations),
            "other_scope_count": len(other_scope_observations),
            "unresolved_count": unresolved_count,
        },
        "can_proceed_to_step6": can_proceed_to_step6,
    }

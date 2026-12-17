"""月次ステップ⑥（夜の最終調整・追加変更確認）と⑦（夜分の実行・反映確認）の業務ロジック。"""

from datetime import datetime
import json

from core.account_management import get_monthly_step1_state
from core.court_execution import (
    STEP4_ACTIVE_STATUSES,
    _format_op_row,
    _normalize_observation_record,
    _park_label,
    _safe_json_loads,
    _ts_comparable,
    get_step5_state,
    is_within_application_window,
    sync_tool_results_to_observations,
)
from core.court_planning import calculate_slot_recommendation
from core.local_db import default_target_ym, now_jst_tz_iso
from core.planner import TIME_SLOT_LABELS


STEP7_SENDABLE_STATUSES = {
    "pending",
    "planned",
    "retryable",
    "paused",
    "stopped",
    "failed",
    "not_applied",
    "unapplied",
}

STEP7_DISPLAY_LABELS = {
    "pending": "未送信",
    "planned": "未送信",
    "retryable": "未送信（再試行）",
    "paused": "未送信（一時停止）",
    "stopped": "未送信（途中停止）",
    "failed": "未送信（要確認）",
    "not_applied": "未反映（再送可）",
    "unapplied": "未反映（再送可）",
    "sending": "送信中",
    "manual_required": "手作業で対応する",
    "applied": "送信済み",
    "completed_screen": "送信済み",
    "unknown": "結果不明（サイト確認待ち）",
    "matched": "反映済み",
    "manual_done": "反映済み（手作業完了）",
    "skipped": "今回は見送る",
    "excluded": "今回は見送る",
}


def _active_evening_ops(db, plan_id):
    ev_ops = db.list_workflow_ops(plan_id, phase="evening", include_superseded=False)
    ad_ops = db.list_workflow_ops(plan_id, phase="adopted_extra", include_superseded=False)
    return [op for op in (ev_ops + ad_ops) if op.get("status") == "matched"]


def _unresolved_evening_ops(db, plan_id):
    ev_ops = db.list_workflow_ops(plan_id, phase="evening", include_superseded=False)
    return [
        op
        for op in ev_ops
        if op.get("status") in {"applied", "completed_screen", "sending", "unknown"}
    ]


def _site_counts_map(db, plan_id):
    """plan_park_counts / plan_days から夕方・夜のサイト申込数を辞書化する。"""
    out = {}
    for phase in ("evening", "night"):
        for pc in db.list_plan_park_counts(plan_id, phase=phase):
            key = (
                str(pc.get("play_date", "")).strip(),
                str(pc.get("park_code", "")).strip(),
                int(pc.get("slot_row", 0) or 0),
            )
            bucket = out.setdefault(
                key,
                {"evening": None, "night": None, "evening_failed": False, "night_failed": False},
            )
            if pc.get("fetch_status") == "ok" and pc.get("total_count") is not None:
                bucket[phase] = pc.get("total_count")
                bucket[f"{phase}_failed"] = False
            elif pc.get("fetch_status") and pc.get("fetch_status") != "ok":
                bucket[f"{phase}_failed"] = True
    for dc in db.list_plan_days(plan_id):
        pd = str(dc.get("play_date", "")).strip()
        for pk, sr, col_ev, col_nt in (
            ("sarue", 5, "evening_votes_sarue_17", "night_votes_sarue_17"),
            ("sarue", 6, "evening_votes_sarue_19", "night_votes_sarue_19"),
            ("hikari", 5, "evening_votes_hikari_17", "night_votes_hikari_17"),
            ("hikari", 6, "evening_votes_hikari_19", "night_votes_hikari_19"),
        ):
            v_ev = dc.get(col_ev)
            v_nt = dc.get(col_nt)
            if v_ev is not None or v_nt is not None:
                bucket = out.setdefault(
                    (pd, pk, sr),
                    {"evening": None, "night": None, "evening_failed": False, "night_failed": False},
                )
                if bucket["evening"] is None and not bucket["evening_failed"] and v_ev is not None:
                    bucket["evening"] = v_ev
                if bucket["night"] is None and not bucket["night_failed"] and v_nt is not None:
                    bucket["night"] = v_nt
    return out


def _format_proposal(row, accounts_by_id, parks_by_code):
    uid = str(row.get("user_id", "")).strip()
    sr = int(row.get("target_slot_row", 0) or 0)
    pk = str(row.get("target_park_code", "")).strip()
    return {
        "proposal_id": int(row["id"]),
        "id": int(row["id"]),
        "plan_id": int(row.get("plan_id", 0) or 0),
        "target_ym": str(row.get("target_ym", "")),
        "action_type": str(row.get("kind", "add")),
        "kind": str(row.get("kind", "add")),
        "user_id": uid,
        "owner_name": str(accounts_by_id.get(uid, {}).get("owner_name") or "").strip(),
        "target_op_uid": str(row.get("source_op_uid", "")),
        "source_op_uid": str(row.get("source_op_uid", "")),
        "source_play_date": str(row.get("source_play_date", "")),
        "source_slot_row": int(row.get("source_slot_row", 0) or 0),
        "source_park_code": str(row.get("source_park_code", "")),
        "source_park_name": _park_label(parks_by_code, row.get("source_park_code", "")),
        "play_date": str(row.get("target_play_date", "")),
        "slot_row": sr,
        "slot_label": TIME_SLOT_LABELS.get(sr, str(sr)) if sr else "",
        "park_code": pk,
        "park_name": _park_label(parks_by_code, pk),
        "status": str(row.get("status", "draft")),
        "note": str(row.get("note", "")),
        "updated_at": str(row.get("updated_at", "")),
    }


def _compute_proposed_state(db, target_ym, *, today=None):
    ym = str(target_ym or default_target_ym()).strip()
    plan = db.get_or_create_plan(ym)
    step5 = get_step5_state(db, ym)
    parks_by_code = db.get_parks_by_code()
    accounts_by_id = {str(a["user_id"]).strip(): a for a in db.list_accounts()}

    s1 = get_monthly_step1_state(db, ym, today=today)
    s1_rows = s1.get("rows") or []
    usable_ids = {r["user_id"] for r in s1_rows if r.get("check_state") == "available"}
    reserved_night_ids = {
        r["user_id"]
        for r in s1_rows
        if r.get("check_state") == "available" and int(r.get("reserve_for_night", 0) or 0)
    }

    confirmed_evening = _active_evening_ops(db, plan["id"])
    unresolved_evening = _unresolved_evening_ops(db, plan["id"])
    evening_by_uid = {}
    evening_op_by_uid = {}
    for op in confirmed_evening:
        uid = str(op.get("user_id", "")).strip()
        evening_by_uid.setdefault(uid, []).append(op)
        evening_op_by_uid[str(op["op_uid"])] = op
    unresolved_ev_by_uid = {}
    for op in unresolved_evening:
        uid = str(op.get("user_id", "")).strip()
        unresolved_ev_by_uid.setdefault(uid, []).append(op)

    proposals_raw = [
        p
        for p in db.list_night_proposals(plan["id"], include_superseded=False)
        if str(p.get("status", "")) not in {"superseded", "cancelled"}
    ]
    proposals = [_format_proposal(p, accounts_by_id, parks_by_code) for p in proposals_raw]

    cancelled_op_uids = set()
    added_slots_by_uid = {}
    validation_errors = []

    for prop in proposals:
        action = prop["action_type"]
        uid = prop["user_id"]
        target_uid = prop["target_op_uid"]
        if uid not in accounts_by_id:
            validation_errors.append(f"会員番号 {uid} がアカウント台帳に見つかりません。")
        elif uid not in usable_ids:
            validation_errors.append(f"{uid} はStep ①で利用不可（停止/期限切れ/未確認）のため使用できません。")

        if action in {"cancel", "modify", "move"}:
            if not target_uid or target_uid not in evening_op_by_uid:
                validation_errors.append(f"取消対象の夕方申込み ({target_uid or '未指定'}) が見つかりません。")
            else:
                src_uid = str(evening_op_by_uid[target_uid].get("user_id", "")).strip()
                if src_uid != uid:
                    validation_errors.append(
                        f"提案 {prop['proposal_id']} の会員番号 ({uid}) が取消対象 ({src_uid}) と一致しません。"
                    )
                elif target_uid in cancelled_op_uids:
                    validation_errors.append(
                        f"夕方申込み ({target_uid}) に対する変更・取消提案が重複しています。"
                    )
                else:
                    cancelled_op_uids.add(target_uid)

        if action in {"add", "modify", "move"}:
            pd = prop["play_date"]
            sr = prop["slot_row"]
            pk = prop["park_code"]
            if not pd or sr not in (5, 6) or pk not in parks_by_code:
                validation_errors.append(f"提案 {prop['proposal_id']} の日付・時間帯・公園が不正です。")
            else:
                added_slots_by_uid.setdefault(uid, []).append((pd, sr, pk, prop["proposal_id"]))

    candidate_ids = sorted(
        usable_ids | set(evening_by_uid.keys()) | set(unresolved_ev_by_uid.keys()) | set(added_slots_by_uid.keys())
    )
    account_pool = []
    final_active_entries = []

    for uid in candidate_ids:
        acc = accounts_by_id.get(uid, {})
        kept_ev = [
            op for op in evening_by_uid.get(uid, []) if str(op["op_uid"]) not in cancelled_op_uids
        ]
        unres_ev = unresolved_ev_by_uid.get(uid, [])
        adds = added_slots_by_uid.get(uid, [])
        active_total = len(kept_ev) + len(unres_ev) + len(adds)
        if active_total > 2:
            validation_errors.append(
                f"{uid} の合計申込み数が上限2枠を超えています（現在 {active_total} 枠 / 未確定夕方 {len(unres_ev)} 枠含む）。"
            )

        seen_time = {}
        for op in kept_ev + unres_ev:
            tkey = (str(op.get("play_date", "")), int(op.get("slot_row", 0) or 0))
            seen_time.setdefault(tkey, []).append(op.get("park_code", ""))
            if op in kept_ev:
                final_active_entries.append(
                    {
                        "source": "evening",
                        "op_uid": op["op_uid"],
                        "user_id": uid,
                        "play_date": op["play_date"],
                        "slot_row": int(op["slot_row"]),
                        "park_code": op["park_code"],
                    }
                )
        for pd, sr, pk, pid in adds:
            tkey = (pd, sr)
            if tkey in seen_time:
                prev_pks = ", ".join(_park_label(parks_by_code, x) for x in seen_time[tkey])
                validation_errors.append(
                    f"{uid} は {pd} {TIME_SLOT_LABELS.get(sr, sr)} に既に別枠（{prev_pks}）があり、同日時の公園重複はできません。"
                )
            seen_time.setdefault(tkey, []).append(pk)
            final_active_entries.append(
                {
                    "source": "night_proposal",
                    "proposal_id": pid,
                    "user_id": uid,
                    "play_date": pd,
                    "slot_row": sr,
                    "park_code": pk,
                }
            )

        is_usable = uid in usable_ids
        account_pool.append(
            {
                "user_id": uid,
                "owner_name": str(acc.get("owner_name") or "").strip(),
                "reserve_for_night": uid in reserved_night_ids,
                "usable": is_usable,
                "evening_kept_count": len(kept_ev),
                "evening_unresolved_count": len(unres_ev),
                "night_added_count": len(adds),
                "total_after_change": active_total,
                "remaining_capacity": max(0, 2 - active_total) if is_usable else 0,
            }
        )

    site_counts = _site_counts_map(db, plan["id"])
    desired_map = {}
    events = db.list_plan_events(plan["id"])
    for ev in events:
        pd = str(ev.get("play_date", "")).strip()
        pk = str(ev.get("selected_park_code", "")).strip()
        if pd and pk:
            c17 = int(ev.get("desired_courts_17", 0) or 0)
            c19 = int(ev.get("desired_courts_19", 0) or 0)
            if c17 > 0:
                desired_map[(pd, pk, 5)] = desired_map.get((pd, pk, 5), 0) + c17
            if c19 > 0:
                desired_map[(pd, pk, 6)] = desired_map.get((pd, pk, 6), 0) + c19
    if not events:
        for d in db.list_plan_days(plan["id"]):
            pd = str(d.get("play_date", "")).strip()
            pk = str(d.get("selected_park_code", "")).strip()
            if pd and pk:
                if int(d.get("desired_courts_17", 0) or 0) > 0:
                    desired_map[(pd, pk, 5)] = int(d.get("desired_courts_17", 0) or 0)
                if int(d.get("desired_courts_19", 0) or 0) > 0:
                    desired_map[(pd, pk, 6)] = int(d.get("desired_courts_19", 0) or 0)

    slot_keys = set(site_counts.keys()) | set(desired_map.keys())
    for item in final_active_entries:
        slot_keys.add((item["play_date"], item["park_code"], int(item["slot_row"])))
    for op in confirmed_evening:
        slot_keys.add((op["play_date"], op["park_code"], int(op["slot_row"])))

    ev_counts = {}
    for op in confirmed_evening:
        k = (op["play_date"], op["park_code"], int(op["slot_row"]))
        ev_counts[k] = ev_counts.get(k, 0) + 1

    cancel_counts = {}
    for op_uid in cancelled_op_uids:
        op = evening_op_by_uid[op_uid]
        k = (op["play_date"], op["park_code"], int(op["slot_row"]))
        cancel_counts[k] = cancel_counts.get(k, 0) + 1

    add_counts = {}
    for _, adds in added_slots_by_uid.items():
        for pd, sr, pk, _ in adds:
            k = (pd, pk, int(sr))
            add_counts[k] = add_counts.get(k, 0) + 1

    slot_matrix = []
    below_min_votes_warnings = []
    shortage_warnings = []
    count_warnings = []
    extra_buf = int(plan.get("extra_votes_buffer", 0) or 0)

    for pd, pk, sr in sorted(slot_keys):
        ev_cnt = ev_counts.get((pd, pk, sr), 0)
        can_cnt = cancel_counts.get((pd, pk, sr), 0)
        add_cnt = add_counts.get((pd, pk, sr), 0)
        after_cnt = max(0, ev_cnt - can_cnt + add_cnt)
        des_courts = desired_map.get((pd, pk, sr), 0)
        park_info = parks_by_code.get(pk, {})
        total_courts = int(park_info.get("total_courts", 0) or 0)

        sc = site_counts.get((pd, pk, sr), {})
        site_ev = sc.get("evening")
        site_nt = sc.get("night")
        night_failed = bool(sc.get("night_failed"))
        if night_failed:
            site_total = None
            count_inconsistent = False
            needs_refetch = True
            other_orgs = None
            recommended_votes = None
            count_warnings.append(
                f"{pd} {_park_label(parks_by_code, pk)} {TIME_SLOT_LABELS.get(sr, sr)}: 夜の申込数取得が失敗しているため夕方値へ代替せず再取得が必要です。"
            )
        else:
            site_total = site_nt if site_nt is not None else site_ev
            count_inconsistent = (site_total is not None and int(site_total) < ev_cnt)
            needs_refetch = (site_total is None) or count_inconsistent

            if not needs_refetch:
                other_orgs = int(site_total) - ev_cnt
                rec_info = calculate_slot_recommendation(
                    other_orgs,
                    des_courts,
                    total_courts,
                    extra_buffer=extra_buf,
                    fetch_status="ok",
                )
                recommended_votes = rec_info.get("recommended_votes")
            else:
                other_orgs = None
                recommended_votes = None
                if count_inconsistent:
                    count_warnings.append(
                        f"{pd} {_park_label(parks_by_code, pk)} {TIME_SLOT_LABELS.get(sr, sr)}: サイト総数({site_total}票)が確認済み票({ev_cnt}票)より少ないため再取得が必要です（推奨0票にはしません）。"
                    )

        shortage_against_desired = max(0, des_courts - after_cnt)
        row = {
            "play_date": pd,
            "park_code": pk,
            "park_name": _park_label(parks_by_code, pk),
            "slot_row": sr,
            "slot_label": TIME_SLOT_LABELS.get(sr, str(sr)),
            "desired_courts": des_courts,
            "total_courts": total_courts,
            "site_evening_count": site_ev,
            "site_night_count": site_nt,
            "site_total_count": site_total,
            "evening_confirmed_count": ev_cnt,
            "other_orgs_count": other_orgs,
            "recommended_votes": recommended_votes,
            "count_inconsistent": count_inconsistent,
            "needs_refetch": needs_refetch,
            "cancel_count": can_cnt,
            "night_add_count": add_cnt,
            "resulting_votes": after_cnt,
            "shortage_against_desired": shortage_against_desired,
        }
        slot_matrix.append(row)
        if (add_cnt > 0 or can_cnt > 0) and 0 < after_cnt < 3:
            below_min_votes_warnings.append(
                f"{pd} {_park_label(parks_by_code, pk)} {TIME_SLOT_LABELS.get(sr, sr)} の調整後合計が {after_cnt} 票です（3票未満は当選確率が下がります）。"
            )
        if (add_cnt > 0 or can_cnt > 0) and des_courts > 0 and after_cnt < des_courts:
            shortage_warnings.append(
                f"{pd} {_park_label(parks_by_code, pk)} {TIME_SLOT_LABELS.get(sr, sr)} は希望 {des_courts} 面に対して調整後 {after_cnt} 票（あと {des_courts - after_cnt} 不足）です。"
            )

    return {
        "plan": plan,
        "step5": step5,
        "confirmed_evening": [_format_op_row(op, accounts_by_id, parks_by_code) for op in confirmed_evening],
        "proposals": proposals,
        "account_pool": account_pool,
        "slot_matrix": slot_matrix,
        "validation_errors": list(dict.fromkeys(validation_errors)),
        "below_min_votes_warnings": below_min_votes_warnings,
        "shortage_warnings": shortage_warnings,
        "count_warnings": count_warnings,
        "final_active_entries": final_active_entries,
    }


def get_step6_state(db, target_ym=None, *, today=None):
    """Step ⑥（夜の最終調整・追加変更判断）の画面状態を返す。"""
    ym = str(target_ym or default_target_ym()).strip()
    computed = _compute_proposed_state(db, ym, today=today)
    plan = computed["plan"]
    final_meta = _safe_json_loads(plan.get("final_applications_json"), {})
    mode = str(final_meta.get("step6_mode") or "")

    step5_summary = computed["step5"]["summary"]
    step5_incomplete_warning = []
    if step5_summary["unresolved_count"] > 0:
        step5_incomplete_warning.append(
            f"Step ⑤に未照合・未反映が {step5_summary['unresolved_count']} 件あります。確認後に調整することを推奨します。"
        )

    return {
        "target_ym": ym,
        "night_change_version": int(plan.get("night_change_version", 0) or 0),
        "step6_mode": mode,
        "confirmed_evening": computed["confirmed_evening"],
        "proposals": computed["proposals"],
        "account_pool": computed["account_pool"],
        "slot_matrix": computed["slot_matrix"],
        "validation_errors": computed["validation_errors"],
        "below_min_votes_warnings": computed["below_min_votes_warnings"],
        "shortage_warnings": computed["shortage_warnings"],
        "count_warnings": computed["count_warnings"],
        "step5_warnings": step5_incomplete_warning,
        "can_keep_without_changes": (len(computed["confirmed_evening"]) > 0 or bool(final_meta)) and step5_summary["unresolved_count"] == 0,
        "can_approve_changes": len(computed["proposals"]) > 0 and len(computed["validation_errors"]) == 0,
    }


def create_or_toggle_night_proposal(
    db,
    target_ym,
    *,
    action_type,
    user_id,
    play_date="",
    slot_row=0,
    park_code="",
    target_op_uid="",
    note="",
):
    """Step ⑥の夜追加・取消・変更提案を追加し、同日時重複や利用不可口座を即時検証する。"""
    ym = str(target_ym or default_target_ym()).strip()
    action = str(action_type or "").strip()
    if action not in {"add", "cancel", "modify", "move"}:
        return {"ok": False, "message": "action_type は add / cancel / modify のいずれかを指定してください。"}

    plan = db.get_or_create_plan(ym)
    if plan.get("month_closed_at"):
        return {"ok": False, "month_closed": True, "message": "この対象月は月締め済みのため提案を作成できません。"}
    uid = str(user_id or "").strip()
    pd = str(play_date or "").strip()
    sr = int(slot_row or 0)
    pk = str(park_code or "").strip()
    target_uid = str(target_op_uid or "").strip()
    src_pd = ""
    src_sr = 0
    src_pk = ""
    src_pref = 0

    if action in {"cancel", "modify", "move"}:
        if not target_uid:
            return {"ok": False, "message": "取消または変更対象の夕方申込みを指定してください。"}
        op = db.get_workflow_op(target_uid)
        if (
            not op
            or int(op.get("plan_id", 0) or 0) != int(plan["id"])
            or str(op.get("target_ym", "")) != ym
            or op.get("phase") not in {"evening", "adopted_extra"}
            or op.get("status") != "matched"
        ):
            return {"ok": False, "message": "対象となる夕方反映済み申込みが見つかりません。"}
        op_uid_owner = str(op.get("user_id", "")).strip()
        if uid and uid != op_uid_owner:
            return {"ok": False, "message": f"会員番号 ({uid}) が取消対象の夕方申込み所有者 ({op_uid_owner}) と一致しません。"}
        if not uid:
            uid = op_uid_owner
        src_pd = str(op.get("play_date", ""))
        src_sr = int(op.get("slot_row", 0) or 0)
        src_pk = str(op.get("park_code", ""))
        src_pref = int(op.get("pref_index", 0) or 0)
        if action == "cancel":
            pd = src_pd
            sr = src_sr
            pk = src_pk

    if action in {"add", "modify", "move"}:
        if not pd.startswith(f"{ym}-"):
            return {"ok": False, "message": f"対象月 ({ym}) 以外の日付は追加できません。"}
        if sr not in (5, 6):
            return {"ok": False, "message": "時間帯は 17:00-19:00 または 19:00-21:00 を選択してください。"}
        if pk not in db.get_parks_by_code():
            return {"ok": False, "message": f"不明な公園コードです: {pk}"}

    created = db.upsert_night_proposal(
        plan["id"],
        ym,
        reconcile_version=int(plan.get("evening_reconcile_version", 0) or 0),
        kind=action,
        selected=1,
        user_id=uid,
        source_op_uid=target_uid,
        source_pref_index=src_pref,
        source_play_date=src_pd,
        source_slot_row=src_sr,
        source_park_code=src_pk,
        target_play_date=pd,
        target_slot_row=sr,
        target_park_code=pk,
        status="draft",
        note=note,
    )
    proposal_id = int(created["id"])
    computed = _compute_proposed_state(db, ym)
    if computed["validation_errors"]:
        db.delete_night_proposal(proposal_id)
        return {
            "ok": False,
            "message": " / ".join(computed["validation_errors"]),
            "state": get_step6_state(db, ym),
        }

    return {
        "ok": True,
        "proposal_id": proposal_id,
        "warnings": computed["below_min_votes_warnings"] + computed["shortage_warnings"],
        "state": get_step6_state(db, ym),
    }


def delete_night_proposal(db, target_ym, proposal_id):
    ym = str(target_ym or default_target_ym()).strip()
    plan = db.get_or_create_plan(ym)
    if plan.get("month_closed_at"):
        return {"ok": False, "month_closed": True, "message": "この対象月は月締め済みのため削除できません。"}
    db.delete_night_proposal(proposal_id)
    return {"ok": True, "state": get_step6_state(db, ym)}


def _build_final_applications_snapshot(db, plan, ym, step6_mode):
    parks_by_code = db.get_parks_by_code()
    accounts_by_id = {str(a["user_id"]).strip(): a for a in db.list_accounts()}

    ev_ops = _active_evening_ops(db, plan["id"])
    night_add_ops = [
        op
        for op in db.list_workflow_ops(plan["id"], phase="night", include_superseded=False)
        if op.get("status") not in {"superseded", "cancelled", "skipped", "excluded"}
    ]
    night_cancel_ops = [
        op
        for op in db.list_workflow_ops(plan["id"], phase="night_cancel", include_superseded=False)
        if op.get("status") not in {"superseded", "cancelled", "skipped", "excluded"}
    ]

    cancelled_ev_uids = set()
    completed_night_adds = []
    pending_night_ops = []

    for nop in night_cancel_ops:
        target_uid = str(nop.get("depends_on_op_uid") or "").strip()
        if nop.get("status") in {"manual_done", "matched"} and target_uid:
            cancelled_ev_uids.add(target_uid)
        elif nop.get("status") not in {"manual_done", "matched", "skipped", "excluded"}:
            pending_night_ops.append(nop["op_uid"])

    for nop in night_add_ops:
        if nop.get("status") == "matched":
            completed_night_adds.append(nop)
        else:
            pending_night_ops.append(nop["op_uid"])

    final_items = []
    for op in ev_ops:
        if str(op["op_uid"]) in cancelled_ev_uids:
            continue
        formatted = _format_op_row(op, accounts_by_id, parks_by_code)
        formatted["origin_phase"] = "evening"
        final_items.append(formatted)

    for op in completed_night_adds:
        formatted = _format_op_row(op, accounts_by_id, parks_by_code)
        formatted["origin_phase"] = "night"
        final_items.append(formatted)

    payload = {
        "target_ym": ym,
        "step6_mode": step6_mode,
        "night_change_version": int(plan.get("night_change_version", 0) or 0),
        "updated_at": now_jst_tz_iso(),
        "items": final_items,
        "pending_night_op_uids": pending_night_ops,
        "ready_for_step8": len(pending_night_ops) == 0,
    }
    db.update_plan(ym, final_applications_json=json.dumps(payload, ensure_ascii=False))
    return payload


def keep_evening_without_changes(db, target_ym):
    """Step ⑥: 変更なし（夕方分をそのまま最終確定）で Step ⑦ をスキップし Step ⑧ へ渡す。"""
    ym = str(target_ym or default_target_ym()).strip()
    plan = db.get_or_create_plan(ym)
    if plan.get("month_closed_at"):
        return {"ok": False, "month_closed": True, "message": "この対象月は月締め済みのため確定できません。"}
    step5 = get_step5_state(db, ym)
    if step5["summary"]["unresolved_count"] > 0 or not step5.get("can_proceed_to_step6"):
        return {
            "ok": False,
            "message": f"Step ⑤に未照合・未解決の夕方申込みが {step5['summary']['unresolved_count']} 件残っているため「夕方通りで確定」できません。",
            "state": get_step6_state(db, ym),
        }

    for p in db.list_night_proposals(plan["id"], include_superseded=False):
        db.upsert_night_proposal(
            plan["id"],
            ym,
            proposal_id=p["id"],
            status="superseded",
        )
    for ph in ("night", "night_cancel"):
        for op in db.list_workflow_ops(plan["id"], phase=ph, include_superseded=False):
            if op.get("status") not in {"matched", "manual_done"}:
                db.upsert_workflow_op(
                    op["op_uid"],
                    plan["id"],
                    ym,
                    phase=ph,
                    status="superseded",
                )

    next_ver = int(plan.get("night_change_version", 0) or 0) + 1
    db.update_plan(ym, night_change_version=next_ver)
    plan = db.get_or_create_plan(ym)
    snap = _build_final_applications_snapshot(db, plan, ym, "keep_evening")
    return {
        "ok": True,
        "target_ym": ym,
        "step6_mode": "keep_evening",
        "night_change_version": next_ver,
        "final_applications": snap,
        "state": get_step6_state(db, ym),
    }


def approve_night_changes(db, target_ym, *, acknowledge_low_votes=False, acknowledge_shortage=False):
    """Step ⑥で組んだ夜の追加・取消・変更提案を確定し Step ⑦の実行待ち行を生成する。"""
    ym = str(target_ym or default_target_ym()).strip()
    plan_check = db.get_or_create_plan(ym)
    if plan_check.get("month_closed_at"):
        return {"ok": False, "month_closed": True, "message": "この対象月は月締め済みのため確定できません。"}
    computed = _compute_proposed_state(db, ym)
    if not computed["proposals"]:
        return {"ok": False, "message": "追加・変更の提案がまだありません。変更なしで確定する場合は「夕方通りで確定」を押してください。"}
    if computed["validation_errors"]:
        return {"ok": False, "message": " / ".join(computed["validation_errors"]), "state": get_step6_state(db, ym)}
    ack = bool(acknowledge_low_votes or acknowledge_shortage)
    if computed["shortage_warnings"] and not ack:
        return {
            "ok": False,
            "needs_confirm": True,
            "warnings": computed["shortage_warnings"] + computed["below_min_votes_warnings"],
            "message": "希望面数を下回る枠があります。意図通りであれば確認して確定してください。",
            "state": get_step6_state(db, ym),
        }

    plan = computed["plan"]
    next_ver = int(plan.get("night_change_version", 0) or 0) + 1
    ev_by_uid = {str(op["op_uid"]): op for op in _active_evening_ops(db, plan["id"])}
    parks_by_code = db.get_parks_by_code()

    for ph in ("night", "night_cancel"):
        for old in db.list_workflow_ops(plan["id"], phase=ph, include_superseded=False):
            if old.get("status") in {"pending", "planned", "manual_required", "retryable", "paused", "stopped", "failed", "not_applied", "unapplied"}:
                db.upsert_workflow_op(
                    old["op_uid"],
                    plan["id"],
                    ym,
                    phase=ph,
                    status="superseded",
                )

    cancelled_ev_uids = {
        str(p.get("target_op_uid", "")).strip()
        for p in computed["proposals"]
        if p.get("action_type") in {"cancel", "modify", "move"} and str(p.get("target_op_uid", "")).strip()
    }
    assigned_prefs_by_uid = {}
    for ev in _active_evening_ops(db, plan["id"]):
        if str(ev["op_uid"]) in cancelled_ev_uids:
            continue
        assigned_prefs_by_uid.setdefault(str(ev["user_id"]).strip(), set()).add(int(ev.get("pref_index", 0) or 0))

    created_ops = []
    for prop in computed["proposals"]:
        pid = prop["proposal_id"]
        action = prop["action_type"]
        uid = prop["user_id"]
        db.upsert_night_proposal(
            plan["id"],
            ym,
            proposal_id=pid,
            selected=1,
            approved_version=next_ver,
            status="approved",
            note=prop.get("note", ""),
        )

        cancel_uid = ""
        if action in {"cancel", "modify", "move"}:
            t_uid = str(prop.get("target_op_uid", "")).strip()
            t_op = ev_by_uid.get(t_uid, {})
            t_owner = str(t_op.get("user_id", uid)).strip()
            pk_c = str(t_op.get("park_code", ""))
            pk_info = parks_by_code.get(pk_c, {})
            cancel_uid = f"nt_cancel:{plan['id']}:{pid}:v{next_ver}"
            db.upsert_workflow_op(
                cancel_uid,
                plan["id"],
                ym,
                phase="night_cancel",
                alloc_version=next_ver,
                change_proposal_id=pid,
                depends_on_op_uid=t_uid,
                user_id=t_owner,
                pref_index=int(t_op.get("pref_index", 0) or 0),
                play_date=str(t_op.get("play_date", "")),
                slot_row=int(t_op.get("slot_row", 0) or 0),
                park_code=pk_c,
                bname=str(pk_info.get("bname") or ""),
                iname=str(pk_info.get("iname") or ""),
                status="manual_required",
                observed_summary_json=json.dumps(
                    {"proposal_id": pid, "target_op_uid": t_uid, "action": action},
                    ensure_ascii=False,
                ),
            )
            created_ops.append(cancel_uid)

        if action in {"add", "modify", "move"}:
            add_uid = f"nt_add:{plan['id']}:{pid}:v{next_ver}"
            used_p = assigned_prefs_by_uid.setdefault(uid, set())
            pref_idx = 2 if 1 in used_p else 1
            used_p.add(pref_idx)
            pk_a = str(prop["park_code"])
            pk_info = parks_by_code.get(pk_a, {})
            db.upsert_workflow_op(
                add_uid,
                plan["id"],
                ym,
                phase="night",
                alloc_version=next_ver,
                change_proposal_id=pid,
                depends_on_op_uid=cancel_uid,
                user_id=uid,
                pref_index=pref_idx,
                play_date=prop["play_date"],
                slot_row=int(prop["slot_row"]),
                park_code=pk_a,
                bname=str(pk_info.get("bname") or ""),
                iname=str(pk_info.get("iname") or ""),
                status="pending",
                observed_summary_json=json.dumps({"proposal_id": pid, "action": action}, ensure_ascii=False),
            )
            created_ops.append(add_uid)

    db.update_plan(ym, night_change_version=next_ver)
    plan = db.get_or_create_plan(ym)
    snap = _build_final_applications_snapshot(db, plan, ym, "night_changes")
    return {
        "ok": True,
        "target_ym": ym,
        "night_change_version": next_ver,
        "created_op_uids": created_ops,
        "warnings": computed["below_min_votes_warnings"] + computed["shortage_warnings"],
        "final_applications": snap,
        "state": get_step7_state(db, ym),
    }


def _compute_move_resume_states(db, plan_id, ym, parks_by_code, accounts_by_id):
    """COURT_READJUSTMENT.md の 5状態再開表（移動元・移動先の両面観測）を返す。"""
    proposals = [
        p
        for p in db.list_night_proposals(plan_id, include_superseded=False)
        if p.get("kind") in {"modify", "move"} and str(p.get("status", "")) not in {"superseded", "cancelled"}
    ]
    if not proposals:
        return []

    night_add_ops = db.list_workflow_ops(plan_id, phase="night", include_superseded=False)
    night_cancel_ops = db.list_workflow_ops(plan_id, phase="night_cancel", include_superseded=False)
    obs_by_user = {str(o["user_id"]).strip(): o for o in db.list_site_observations(ym, "applied_list")}

    results = []
    for prop in proposals:
        pid = int(prop["id"])
        uid = str(prop.get("user_id", "")).strip()
        orig_key = (
            str(prop.get("source_play_date", "")),
            int(prop.get("source_slot_row", 0) or 0),
            str(prop.get("source_park_code", "")),
        )
        dest_key = (
            str(prop.get("target_play_date", "")),
            int(prop.get("target_slot_row", 0) or 0),
            str(prop.get("target_park_code", "")),
        )

        cancel_op = next((o for o in night_cancel_ops if int(o.get("change_proposal_id") or 0) == pid), None)
        add_op = next((o for o in night_add_ops if int(o.get("change_proposal_id") or 0) == pid), None)

        obs = obs_by_user.get(uid)
        if not obs or obs.get("fetch_status") != "ok":
            resume_state = "unknown"
            label = "結果不明（取得不能・読み取りのみ実施）"
            orig_present = None
            dest_present = None
        else:
            valid_keys = set()
            for raw_rec in _safe_json_loads(obs.get("raw_records_json"), []):
                norm = _normalize_observation_record(raw_rec, ym, parks_by_code)
                if norm and norm["is_tennis"] and norm["is_target_ym"]:
                    valid_keys.add((norm["play_date"], int(norm["slot_row"]), norm["park_code"]))
            orig_present = orig_key in valid_keys
            dest_present = dest_key in valid_keys
            if orig_present and not dest_present:
                resume_state = "before_change"
                label = "元の票あり・移動先なし（変更前のまま）"
            elif not orig_present and not dest_present:
                resume_state = "cancelled_waiting_add"
                label = "元の票なし・移動先なし（取消済み・追加待ち）"
            elif not orig_present and dest_present:
                resume_state = "move_completed"
                label = "元の票なし・移動先あり（移動反映済み・再追加不要）"
            else:
                resume_state = "unexpected_coexist"
                label = "元の票あり・移動先あり（想定外の併存・どちらも自動削除しない）"

        results.append(
            {
                "proposal_id": pid,
                "user_id": uid,
                "owner_name": str(accounts_by_id.get(uid, {}).get("owner_name") or "").strip(),
                "orig": {
                    "play_date": orig_key[0],
                    "slot_row": orig_key[1],
                    "park_code": orig_key[2],
                    "park_name": _park_label(parks_by_code, orig_key[2]),
                    "present": orig_present,
                    "op_uid": cancel_op["op_uid"] if cancel_op else "",
                    "op_status": cancel_op["status"] if cancel_op else "",
                },
                "dest": {
                    "play_date": dest_key[0],
                    "slot_row": dest_key[1],
                    "park_code": dest_key[2],
                    "park_name": _park_label(parks_by_code, dest_key[2]),
                    "present": dest_present,
                    "op_uid": add_op["op_uid"] if add_op else "",
                    "op_status": add_op["status"] if add_op else "",
                },
                "resume_state": resume_state,
                "label": label,
            }
        )
    return results


def get_step7_state(db, target_ym=None, *, today=None):
    """Step ⑦（夜の実行・再開表・5状態管理）の画面状態を返す。"""
    ym = str(target_ym or default_target_ym()).strip()
    plan = db.get_or_create_plan(ym)
    accounts_by_id = {str(a["user_id"]).strip(): a for a in db.list_accounts()}
    parks_by_code = db.get_parks_by_code()
    final_meta = _safe_json_loads(plan.get("final_applications_json"), {})
    step6_mode = str(final_meta.get("step6_mode") or "")

    ops_raw = (
        db.list_workflow_ops(plan["id"], phase="night_cancel", include_superseded=False)
        + db.list_workflow_ops(plan["id"], phase="night", include_superseded=False)
    )
    ops_raw = [op for op in ops_raw if op.get("status") not in {"superseded", "cancelled"}]

    latest_attempt_mode = {}
    for a in db.list_op_attempts():
        key = (str(a.get("op_uid") or ""), str(a.get("execution_id") or "").strip())
        if key not in latest_attempt_mode:
            latest_attempt_mode[key] = str(a.get("mode") or "").strip()

    ops = []
    status_buckets = {
        "unsent": 0,
        "manual": 0,
        "sent": 0,
        "reflected": 0,
        "skipped": 0,
    }
    for op in ops_raw:
        item = _format_op_row(op, accounts_by_id, parks_by_code)
        st = item["status"]
        item["display_status"] = STEP7_DISPLAY_LABELS.get(st, st)
        if st in {"pending", "planned", "retryable", "paused", "stopped", "failed", "not_applied", "unapplied"}:
            status_buckets["unsent"] += 1
        elif st == "manual_required":
            status_buckets["manual"] += 1
        elif st in {"applied", "completed_screen", "sending", "unknown"}:
            status_buckets["sent"] += 1
        elif st in {"matched", "manual_done"}:
            status_buckets["reflected"] += 1
        elif st in {"skipped", "excluded"}:
            status_buckets["skipped"] += 1
        ops.append(item)

    if step6_mode == "keep_evening" and not ops:
        can_proceed_to_step8 = True
    elif ops:
        unresolved = status_buckets["unsent"] + status_buckets["manual"] + status_buckets["sent"]
        can_proceed_to_step8 = unresolved == 0
    else:
        can_proceed_to_step8 = False

    in_window, window_reason = is_within_application_window(ym, today=today)
    month_closed_at = str(plan.get("month_closed_at") or "").strip()
    month_closed = bool(month_closed_at)
    sending_night = any(
        op["op_type"] != "manual_cancel" and op["status"] == "sending"
        for op in ops
    )
    has_manual_sending = any(
        op["op_type"] != "manual_cancel"
        and op["status"] == "sending"
        and (
            str(op.get("active_execution_id") or "").startswith("ntman-")
            or latest_attempt_mode.get((op["op_uid"], str(op.get("active_execution_id") or "").strip())) == "manual"
        )
        for op in ops
    )
    blockers = []
    if month_closed:
        blockers.append(f"{ym} は月次締め完了済みのため申込みを開始・変更できません。")
    if not in_window and (status_buckets["unsent"] > 0 or sending_night):
        blockers.append(window_reason)

    move_resume_states = _compute_move_resume_states(db, plan["id"], ym, parks_by_code, accounts_by_id)
    snap = _build_final_applications_snapshot(db, plan, ym, step6_mode or ("night_changes" if ops else ""))

    return {
        "target_ym": ym,
        "step6_mode": step6_mode,
        "skipped_entire_step7": step6_mode == "keep_evening" and not ops,
        "month_closed": month_closed,
        "month_closed_at": month_closed_at,
        "in_application_window": in_window,
        "window_reason": window_reason,
        "blockers": blockers,
        "has_manual_sending": has_manual_sending,
        "ops": ops,
        "move_resume_states": move_resume_states,
        "status_buckets": status_buckets,
        "can_start_submission": (not blockers) and status_buckets["unsent"] > 0 and not sending_night,
        "can_proceed_to_step8": can_proceed_to_step8,
        "final_applications": snap,
    }


def start_night_submission(db, target_ym, *, op_uids=None, mode="site", today=None):
    """Step ⑦の自動追加分（manual_required/unknown/反映済み/見送り を除く）をCAS付きで送信開始する。"""
    ym = str(target_ym or default_target_ym()).strip()
    plan = db.get_or_create_plan(ym)
    if plan.get("month_closed_at"):
        return {"ok": False, "month_closed": True, "message": "この対象月は月締め済みのため送信開始できません。", "execution_id": "", "queued_ops": []}
    in_window, window_reason = is_within_application_window(ym, today=today)
    st = get_step7_state(db, ym, today=today)
    if not in_window:
        return {"ok": False, "out_of_window": True, "message": window_reason, "execution_id": "", "queued_ops": [], "state": st}
    filter_uids = {str(u).strip() for u in (op_uids or []) if str(u).strip()}
    run_mode = "manual" if str(mode or "site").strip() == "manual" else "site"
    exec_prefix = "ntman" if run_mode == "manual" else "ntrun"
    execution_id = f"{exec_prefix}-{ym}-{datetime.now().strftime('%Y%m%d%H%M%S%f')}"

    pending_cancel_users = {
        op["user_id"]
        for op in st["ops"]
        if op["op_type"] == "manual_cancel" and op["status"] == "manual_required"
    }

    queued = []
    blocked_waiting_manual = []
    for op in st["ops"]:
        if filter_uids and op["op_uid"] not in filter_uids:
            continue
        if op["op_type"] == "manual_cancel":
            continue
        if op["status"] not in STEP7_SENDABLE_STATUSES:
            continue
        if op["user_id"] in pending_cancel_users:
            blocked_waiting_manual.append(op["user_id"])
            continue
        ok_cas, updated = db.transition_workflow_op_status(
            op["op_uid"],
            list(STEP7_SENDABLE_STATUSES),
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
                detail=f"night_add target_ym={ym}",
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
                "state": get_step7_state(db, ym),
            }
        queued.append(updated)

    if not queued:
        msg = "送信可能な夜の追加分がありません。"
        if blocked_waiting_manual:
            msg = f"先にサイトで手動取消を完了してください（対象: {', '.join(sorted(set(blocked_waiting_manual)))}）。"
        return {"ok": False, "message": msg, "execution_id": execution_id, "queued_ops": [], "state": get_step7_state(db, ym)}

    return {"ok": True, "execution_id": execution_id, "queued_ops": queued, "state": get_step7_state(db, ym)}


def record_night_op_outcome(
    db,
    target_ym,
    op_uid,
    *,
    outcome,
    execution_id="",
    application_no="",
    error="",
    allow_matched_correction=False,
    correction_reason="",
):
    """Step ⑦の送信結果（applied / retryable / stopped / unknown / skipped / manual_done）を記録する。"""
    ym = str(target_ym or default_target_ym()).strip()
    plan = db.get_or_create_plan(ym)
    if plan.get("month_closed_at"):
        return {"ok": False, "month_closed": True, "message": "この対象月は月締め済みのため更新できません。"}
    valid = {"applied", "completed_screen", "retryable", "paused", "stopped", "unknown", "failed", "skipped", "manual_done"}
    if outcome not in valid:
        return {"ok": False, "message": f"不正な結果ステータスです: {outcome}"}
    op = db.get_workflow_op(op_uid)
    if not op or str(op.get("target_ym", "")) != ym or op.get("phase") not in {"night", "night_cancel"}:
        return {"ok": False, "message": "Step ⑦の操作が見つかりません。"}

    reason_str = str(correction_reason or "").strip()
    if op.get("status") == "matched":
        if not allow_matched_correction or not reason_str:
            return {
                "ok": False,
                "protected_matched": True,
                "message": "サイト一致済みの枠は通常操作では変更できません。",
                "state": get_step7_state(db, ym),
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
            detail=f"stale night execution ignored (active={active_exec}): {error}".strip(),
        )
        return {"ok": False, "stale_execution": True, "message": "古い実行IDからの更新を無視しました。"}

    allowed = list(STEP4_ACTIVE_STATUSES | {"manual_required", "manual_done"})
    exec_ref = str(req_exec or active_exec).strip()
    ok_cas, updated = db.transition_workflow_op_status(
        op_uid,
        allowed,
        outcome,
        execution_id=exec_ref,
        expected_execution_id=req_exec or None,
        application_no=application_no,
        last_error=error,
        skip_reason=error if outcome == "skipped" else None,
    )
    if not ok_cas:
        if req_exec:
            db.finish_op_attempt(op_uid, req_exec, status=f"stale:{outcome}", application_no=application_no, detail=error)
            return {"ok": False, "stale_execution": True, "message": "実行ID不一致のため状態更新を無視しました。"}
        return {"ok": False, "message": "状態更新に失敗しました。"}

    if exec_ref:
        db.finish_op_attempt(op_uid, exec_ref, status=outcome, application_no=application_no, detail=error)

    return {"ok": True, "op": updated, "state": get_step7_state(db, ym)}


def mark_night_manual_done(db, target_ym, op_uid, *, note="サイト上で手動取消・確認済み"):
    """手動対応（サイト取消・見送り判断）を安全に完了記録する（本番サイトへの自動取消は行わない）。"""
    return record_night_op_outcome(db, target_ym, op_uid, outcome="manual_done", error=note)


def mark_night_ops_stopped(db, target_ym, *, reason="ユーザー操作により停止", unresolved_as="stopped", execution_id=""):
    ym = str(target_ym or default_target_ym()).strip()
    plan = db.get_or_create_plan(ym)
    if plan.get("month_closed_at"):
        return {"ok": False, "month_closed": True, "message": "この対象月は月締め済みです。", "stopped_count": 0}
    target_status = "unknown" if unresolved_as == "unknown" else "stopped"
    req_exec = str(execution_id or "").strip()
    count = 0
    for op in db.list_workflow_ops(plan["id"], phase="night", include_superseded=False):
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
            count += 1
            if exec_ref:
                db.finish_op_attempt(op["op_uid"], exec_ref, status=op_target, detail=op_reason)
    return {"ok": True, "stopped_count": count, "state": get_step7_state(db, ym)}


def reconcile_night_changes(db, target_ym=None):
    """Step ⑦: 夜の追加分と手動取消分をサイトの申込み内容確認結果と照合する。"""
    ym = str(target_ym or default_target_ym()).strip()
    plan = db.get_or_create_plan(ym)
    if plan.get("month_closed_at"):
        return {"ok": False, "month_closed": True, "message": "この対象月は月締め済みのため再照合できません。", "state": get_step7_state(db, ym)}
    sync_tool_results_to_observations(db, ym, "applied_list")
    parks_by_code = db.get_parks_by_code()
    obs_by_user = {str(o["user_id"]).strip(): o for o in db.list_site_observations(ym, "applied_list")}

    ops = (
        db.list_workflow_ops(plan["id"], phase="night_cancel", include_superseded=False)
        + db.list_workflow_ops(plan["id"], phase="night", include_superseded=False)
    )
    ops = [op for op in ops if op.get("status") not in {"superseded", "cancelled", "skipped", "excluded"}]

    matched = 0
    not_applied = 0
    fetch_failed = 0

    for op in ops:
        uid = str(op.get("user_id", "")).strip()
        if uid not in obs_by_user:
            continue
        obs = obs_by_user[uid]
        if obs.get("fetch_status") != "ok":
            fetch_failed += 1
            db.upsert_workflow_op(
                op["op_uid"],
                plan["id"],
                ym,
                phase=op["phase"],
                last_error=f"サイト確認の取得失敗: {obs.get('error_detail') or '通信エラー'}",
            )
            continue

        obs_ts = _ts_comparable(obs.get("observed_at") or "")
        op_ts = _ts_comparable(op.get("created_at") or "")
        if obs_ts and op_ts and obs_ts < op_ts:
            # 夜間提案・操作の作成前に取得された古い申込み確認結果では取消完了・追加完了を判定しない
            continue

        valid_recs = []
        for raw_rec in _safe_json_loads(obs.get("raw_records_json"), []):
            norm = _normalize_observation_record(raw_rec, ym, parks_by_code)
            if norm and norm["is_tennis"] and norm["is_target_ym"]:
                valid_recs.append(norm)

        target_key = (op["play_date"], int(op["slot_row"]), op["park_code"])
        present = any((r["play_date"], r["slot_row"], r["park_code"]) == target_key for r in valid_recs)

        if op.get("phase") == "night_cancel":
            if not present:
                db.transition_workflow_op_status(
                    op["op_uid"],
                    list(STEP4_ACTIVE_STATUSES | {"manual_required", "manual_done"}),
                    "manual_done",
                    last_error="",
                )
                matched += 1
        else:
            if present:
                db.transition_workflow_op_status(
                    op["op_uid"],
                    list(STEP4_ACTIVE_STATUSES),
                    "matched",
                    last_error="",
                )
                matched += 1
            elif op.get("status") not in {"pending", "planned", "skipped", "excluded"}:
                db.transition_workflow_op_status(
                    op["op_uid"],
                    list(STEP4_ACTIVE_STATUSES),
                    "not_applied",
                    last_error="サイト上の申込み一覧に夜の追加枠が見つかりませんでした。",
                )
                not_applied += 1

    return {
        "ok": True,
        "target_ym": ym,
        "matched_count": matched,
        "not_applied_count": not_applied,
        "fetch_failed_count": fetch_failed,
        "state": get_step7_state(db, ym),
    }

"""月次ステップ⑧（当落取得）・⑨（確保枠選択）・⑩（当選確定）・⑪（予約照合・月次締め）の業務ロジック。"""

import json

import core.account_management as account_management
from core.account_management import get_monthly_step1_state
from core.court_allocation import get_step3_state
from core.court_execution import (
    _normalize_observation_record,
    _park_label,
    _safe_json_loads,
    get_step4_state,
    get_step5_state,
    sync_tool_results_to_observations,
)
from core.court_planning import get_step2_state as build_step2_state
from core.court_readjustment import get_step6_state, get_step7_state
from core.local_db import default_target_ym, now_jst_tz_iso
from core.planner import TIME_SLOT_LABELS


def _desired_courts_map(db, plan):
    """Step ②の plan_events / plan_days から枠ごとの希望面数を exact key で集計する。"""
    desired = {}
    events = db.list_plan_events(plan["id"])
    for ev in events:
        pd = str(ev.get("play_date", "")).strip()
        pk = str(ev.get("selected_park_code", "")).strip()
        if not pd or not pk:
            continue
        c17 = int(ev.get("desired_courts_17", 0) or 0)
        c19 = int(ev.get("desired_courts_19", 0) or 0)
        if c17 > 0:
            desired[(pd, pk, 5)] = desired.get((pd, pk, 5), 0) + c17
        if c19 > 0:
            desired[(pd, pk, 6)] = desired.get((pd, pk, 6), 0) + c19
    if not events:
        for day in db.list_plan_days(plan["id"]):
            pd = str(day.get("play_date", "")).strip()
            pk = str(day.get("selected_park_code", "")).strip()
            if not pd or not pk:
                continue
            for sr, col in ((5, "desired_courts_17"), (6, "desired_courts_19")):
                c = int(day.get(col, 0) or 0)
                if c > 0:
                    desired[(pd, pk, sr)] = c
    return desired


def _final_application_items(db, plan, target_ym):
    snap = _safe_json_loads(plan.get("final_applications_json"), {})
    if snap.get("items"):
        return snap["items"]
    step7 = get_step7_state(db, target_ym)
    return (step7.get("final_applications") or {}).get("items") or []


def _parse_detail(row):
    raw = str(row.get("detail") or "").strip()
    if raw.startswith("{"):
        parsed = _safe_json_loads(raw, {})
        if parsed:
            return parsed
    return {"notes": raw} if raw else {}


def _dump_detail(meta):
    return json.dumps(meta, ensure_ascii=False)


def _is_protected_win_outcome(row):
    """確定操作済み・予約番号入力済み・サイト上で予約確認済みの当選枠は保護する。"""
    detail_meta = _parse_detail(row)
    if str(row.get("confirm_status") or "").strip() in {"confirmed", "submitted_waiting_reserve", "pending_reflection"}:
        return True
    if str(row.get("reservation_status") or "").strip() == "verified_reserved":
        return True
    if str(detail_meta.get("reservation_status") or "").strip() == "verified_reserved":
        return True
    if int(row.get("secured_courts", 0) or 0) > 0:
        return True
    if str(row.get("reservation_no") or "").strip():
        return True
    return False


def _obs_declares_explicit_loss(el_obs, target_ym, parks_by_code, pd, sr, pk):
    """当落observationが明示的落選記録またはユーザー確認済み落選宣言を含むか。"""
    if not el_obs or el_obs.get("fetch_status") != "ok":
        return False
    for raw in _safe_json_loads(el_obs.get("raw_records_json"), []):
        if not isinstance(raw, dict):
            continue
        if str(raw.get("record_type") or "").strip() == "loss_confirmed_marker":
            return True
        if raw.get("loss_confirmed") is True and not str(raw.get("play_date") or "").strip():
            return True
        out = str(raw.get("outcome") or "").strip().lower()
        lbl = str(raw.get("status_label") or raw.get("status") or "").strip()
        if out in {"lose", "lost"} or lbl in {"落選", "LOSE"}:
            norm = _normalize_observation_record(raw, target_ym, parks_by_code)
            if norm and (norm["play_date"], norm["slot_row"], norm["park_code"]) == (pd, sr, pk):
                return True
            if not str(raw.get("play_date") or "").strip():
                return True
    return False


def _derive_selection_status(row):
    if int(row.get("selected", 0) or 0) == 1:
        return "confirm"
    if int(row.get("skipped_explicit", 0) or 0) == 1:
        return "skip"
    return "unselected"


def _derive_reservation_status(row, detail_meta):
    explicit_rs = str(detail_meta.get("reservation_status") or "").strip()
    if explicit_rs:
        return explicit_rs
    if int(row.get("secured_courts", 0) or 0) >= 1:
        return "verified_reserved"
    cs = str(row.get("confirm_status") or "pending")
    if cs in {"confirmed", "submitted_waiting_reserve", "pending_reflection"}:
        return "pending_reflection"
    if int(row.get("skipped_explicit", 0) or 0) == 1 or row.get("result_status") == "lose":
        return "not_applicable"
    return "unverified"


def _format_outcome(row, accounts_by_id, parks_by_code):
    uid = str(row.get("user_id", "")).strip()
    acc = accounts_by_id.get(uid, {})
    pk = str(row.get("park_code", "")).strip()
    sr = int(row.get("slot_row", 0) or 0)
    detail_meta = _parse_detail(row)
    purpose = str(row.get("purpose") or "").strip()
    headcount = str(row.get("headcount") or "").strip()
    res_no = str(row.get("reservation_no") or "").strip()
    note = str(detail_meta.get("notes") or "").strip()
    return {
        "outcome_uid": str(row.get("outcome_uid", "")),
        "plan_id": int(row.get("plan_id", 0) or 0),
        "target_ym": str(row.get("target_ym", "")),
        "op_uid": str(detail_meta.get("op_uid") or ""),
        "user_id": uid,
        "owner_name": str(acc.get("owner_name") or "").strip(),
        "pref_index": int(row.get("pref_index", 1) or 1),
        "play_date": str(row.get("play_date", "")),
        "slot_row": sr,
        "slot_label": TIME_SLOT_LABELS.get(sr, str(sr)),
        "park_code": pk,
        "park_name": _park_label(parks_by_code, pk),
        "outcome_status": str(row.get("result_status", "unconfirmed")),
        "selection_status": _derive_selection_status(row),
        "confirm_status": str(row.get("confirm_status", "pending")),
        "confirm_form": {
            "purpose": purpose,
            "people_count": int(headcount) if headcount.isdigit() else "",
            "reservation_no": res_no,
            "note": note,
        },
        "reservation_status": _derive_reservation_status(row, detail_meta),
        "reservation_no": res_no,
        "secured_courts": int(row.get("secured_courts", 0) or 0),
        "notes": note,
        "updated_at": str(row.get("updated_at", "")),
    }


def reconcile_lottery_outcomes(db, target_ym=None):
    """Step ⑧: 最終申込み一覧とサイトの抽選当落（および既存予約確認）結果を突合する。"""
    ym = str(target_ym or default_target_ym()).strip()
    plan = db.get_or_create_plan(ym)
    if plan.get("month_closed_at"):
        return {"ok": False, "month_closed": True, "message": "この対象月は月締め済みのため再照合できません。", "state": get_step8_state(db, ym)}
    sync_tool_results_to_observations(db, ym, "elect")
    sync_tool_results_to_observations(db, ym, "reserve")
    parks_by_code = db.get_parks_by_code()
    final_items = _final_application_items(db, plan, ym)

    elect_obs_by_uid = {str(o["user_id"]).strip(): o for o in db.list_site_observations(ym, "elect")}
    reserve_obs_by_uid = {str(o["user_id"]).strip(): o for o in db.list_site_observations(ym, "reserve")}

    existing_by_uid_slot = {}
    for row in db.list_lottery_outcomes(plan["id"]):
        k = (row["user_id"], row["play_date"], int(row["slot_row"]), row["park_code"])
        existing_by_uid_slot[k] = row

    def _valid_recs(obs):
        if not obs or obs.get("fetch_status") != "ok":
            return []
        out = []
        for raw in _safe_json_loads(obs.get("raw_records_json"), []):
            norm = _normalize_observation_record(raw, ym, parks_by_code)
            if norm and norm["is_tennis"] and norm["is_target_ym"]:
                out.append(norm)
        return out

    handled_win_keys = set()
    now_str = now_jst_tz_iso()

    for item in final_items:
        uid = str(item.get("user_id", "")).strip()
        pd = str(item.get("play_date", "")).strip()
        sr = int(item.get("slot_row", 0) or 0)
        pk = str(item.get("park_code", "")).strip()
        op_uid = str(item.get("op_uid", "")).strip()
        pref_idx = int(item.get("pref_index", 1) or 1)
        app_no = str(item.get("application_no") or "").strip()
        if not uid or not pd or sr not in (5, 6) or not pk:
            continue

        slot_key = (uid, pd, sr, pk)
        prev = existing_by_uid_slot.get(slot_key, {})
        prev_detail = _parse_detail(prev)
        outcome_uid = prev.get("outcome_uid") or f"out:{plan['id']}:{uid}:{pd}:{sr}:{pk}"

        el_obs = elect_obs_by_uid.get(uid)
        rs_obs = reserve_obs_by_uid.get(uid)
        el_recs = [
            r
            for r in _valid_recs(el_obs)
            if r.get("outcome") not in {"lose", "lost"} and r.get("status_label") not in {"落選", "LOSE"}
        ]
        rs_recs = _valid_recs(rs_obs)

        won_in_elect = any((r["play_date"], r["slot_row"], r["park_code"]) == (pd, sr, pk) for r in el_recs)
        matched_res = next(
            (r for r in rs_recs if (r["play_date"], r["slot_row"], r["park_code"]) == (pd, sr, pk)),
            None,
        )
        is_protected_win = bool(prev) and _is_protected_win_outcome(prev)

        if matched_res is not None:
            handled_win_keys.add(slot_key)
            detail_meta = {
                **prev_detail,
                "op_uid": op_uid,
                "reservation_status": "verified_reserved",
                "notes": prev_detail.get("notes") or "サイト上で既に予約確定済み",
            }
            db.upsert_lottery_outcome(
                plan["id"],
                ym,
                outcome_uid,
                user_id=uid,
                pref_index=pref_idx,
                play_date=pd,
                slot_row=sr,
                park_code=pk,
                application_no=app_no,
                result_status="won",
                selected=1 if int(prev.get("skipped_explicit", 0) or 0) == 0 else 0,
                skipped_explicit=int(prev.get("skipped_explicit", 0) or 0),
                purpose=prev.get("purpose", ""),
                headcount=prev.get("headcount", ""),
                confirm_status="confirmed",
                reservation_no=matched_res.get("application_no") or prev.get("reservation_no", ""),
                secured_courts=1,
                detail=_dump_detail(detail_meta),
                observed_at=rs_obs.get("observed_at") or now_str,
            )
            continue

        if is_protected_win and not won_in_elect:
            preserve_rs = str(prev_detail.get("reservation_status") or "").strip()
            if not preserve_rs or preserve_rs == "not_applicable":
                preserve_rs = "pending_reflection"
            err_note = (
                f"当落結果取得失敗（確定済み枠を保護）: {el_obs.get('error_detail') or '要再確認'}"
                if (not el_obs or el_obs.get("fetch_status") != "ok")
                else "確定済み枠が当落一覧から消えたため要確認として保護しました（予約一覧で確認してください）"
            )
            detail_meta = {
                **prev_detail,
                "op_uid": op_uid,
                "reservation_status": preserve_rs,
                "notes": err_note,
            }
            db.upsert_lottery_outcome(
                plan["id"],
                ym,
                outcome_uid,
                user_id=uid,
                pref_index=pref_idx,
                play_date=pd,
                slot_row=sr,
                park_code=pk,
                application_no=app_no,
                result_status="unconfirmed",
                selected=int(prev.get("selected", 0) or 0),
                skipped_explicit=int(prev.get("skipped_explicit", 0) or 0),
                purpose=prev.get("purpose", ""),
                headcount=prev.get("headcount", ""),
                confirm_status=prev.get("confirm_status", "confirmed"),
                reservation_no=prev.get("reservation_no", ""),
                secured_courts=int(prev.get("secured_courts", 0) or 0),
                detail=_dump_detail(detail_meta),
                observed_at=(el_obs.get("observed_at") if el_obs else "") or now_str,
            )
            continue

        if not el_obs or el_obs.get("fetch_status") != "ok":
            err_note = (
                f"当落結果取得失敗: {el_obs.get('error_detail') or '要再確認'}"
                if el_obs
                else "当落結果がまだ取得されていません"
            )
            detail_meta = {**prev_detail, "op_uid": op_uid, "notes": err_note}
            db.upsert_lottery_outcome(
                plan["id"],
                ym,
                outcome_uid,
                user_id=uid,
                pref_index=pref_idx,
                play_date=pd,
                slot_row=sr,
                park_code=pk,
                application_no=app_no,
                result_status="unconfirmed",
                selected=int(prev.get("selected", 0) or 0),
                skipped_explicit=int(prev.get("skipped_explicit", 0) or 0),
                purpose=prev.get("purpose", ""),
                headcount=prev.get("headcount", ""),
                confirm_status=prev.get("confirm_status", "pending"),
                reservation_no=prev.get("reservation_no", ""),
                secured_courts=int(prev.get("secured_courts", 0) or 0),
                detail=_dump_detail(detail_meta),
                observed_at=(el_obs.get("observed_at") if el_obs else "") or now_str,
            )
            continue

        if won_in_elect:
            handled_win_keys.add(slot_key)
            detail_meta = {**prev_detail, "op_uid": op_uid}
            detail_meta.pop("loss_confirmed", None)
            db.upsert_lottery_outcome(
                plan["id"],
                ym,
                outcome_uid,
                user_id=uid,
                pref_index=pref_idx,
                play_date=pd,
                slot_row=sr,
                park_code=pk,
                application_no=app_no,
                result_status="won",
                selected=int(prev.get("selected", 0) or 0),
                skipped_explicit=int(prev.get("skipped_explicit", 0) or 0),
                purpose=prev.get("purpose", ""),
                headcount=prev.get("headcount", ""),
                confirm_status=prev.get("confirm_status", "pending"),
                reservation_no=prev.get("reservation_no", ""),
                secured_courts=int(prev.get("secured_courts", 0) or 0),
                detail=_dump_detail(detail_meta),
                observed_at=el_obs.get("observed_at") or now_str,
            )
        else:
            explicit_loss = _obs_declares_explicit_loss(el_obs, ym, parks_by_code, pd, sr, pk) or (
                prev.get("result_status") == "lose" and bool(prev_detail.get("loss_confirmed"))
            )
            if explicit_loss:
                detail_meta = {**prev_detail, "op_uid": op_uid, "reservation_status": "not_applicable", "loss_confirmed": True}
                db.upsert_lottery_outcome(
                    plan["id"],
                    ym,
                    outcome_uid,
                    user_id=uid,
                    pref_index=pref_idx,
                    play_date=pd,
                    slot_row=sr,
                    park_code=pk,
                    application_no=app_no,
                    result_status="lose",
                    selected=0,
                    skipped_explicit=1,
                    purpose=prev.get("purpose", ""),
                    headcount=prev.get("headcount", ""),
                    confirm_status="not_applicable",
                    reservation_no="",
                    secured_courts=0,
                    detail=_dump_detail(detail_meta),
                    observed_at=el_obs.get("observed_at") or now_str,
                )
            else:
                detail_meta = {
                    **prev_detail,
                    "op_uid": op_uid,
                    "notes": "当選一覧に未掲載のため未確認（落選画面を確認後に「落選を確認」を実行してください）",
                }
                db.upsert_lottery_outcome(
                    plan["id"],
                    ym,
                    outcome_uid,
                    user_id=uid,
                    pref_index=pref_idx,
                    play_date=pd,
                    slot_row=sr,
                    park_code=pk,
                    application_no=app_no,
                    result_status="unconfirmed",
                    selected=int(prev.get("selected", 0) or 0),
                    skipped_explicit=int(prev.get("skipped_explicit", 0) or 0),
                    purpose=prev.get("purpose", ""),
                    headcount=prev.get("headcount", ""),
                    confirm_status=prev.get("confirm_status", "pending"),
                    reservation_no=prev.get("reservation_no", ""),
                    secured_courts=int(prev.get("secured_courts", 0) or 0),
                    detail=_dump_detail(detail_meta),
                    observed_at=el_obs.get("observed_at") or now_str,
                )

    for uid, el_obs in elect_obs_by_uid.items():
        if el_obs.get("fetch_status") != "ok":
            continue
        for rec in _valid_recs(el_obs):
            if rec.get("outcome") in {"lose", "lost"} or rec.get("status_label") in {"落選", "LOSE"}:
                continue
            slot_key = (uid, rec["play_date"], rec["slot_row"], rec["park_code"])
            if slot_key in handled_win_keys:
                continue
            if not rec["play_date"] or rec["slot_row"] not in (5, 6) or not rec["park_code"]:
                continue
            prev = existing_by_uid_slot.get(slot_key, {})
            prev_detail = _parse_detail(prev)
            outcome_uid = prev.get("outcome_uid") or f"out_extra:{plan['id']}:{uid}:{rec['play_date']}:{rec['slot_row']}:{rec['park_code']}"
            detail_meta = {**prev_detail, "notes": prev_detail.get("notes") or "申込み一覧外の当選を自動検出"}
            db.upsert_lottery_outcome(
                plan["id"],
                ym,
                outcome_uid,
                user_id=uid,
                pref_index=int(prev.get("pref_index", 1) or 1),
                play_date=rec["play_date"],
                slot_row=rec["slot_row"],
                park_code=rec["park_code"],
                result_status="won",
                selected=int(prev.get("selected", 0) or 0),
                skipped_explicit=int(prev.get("skipped_explicit", 0) or 0),
                purpose=prev.get("purpose", ""),
                headcount=prev.get("headcount", ""),
                confirm_status=prev.get("confirm_status", "pending"),
                reservation_no=prev.get("reservation_no", ""),
                secured_courts=int(prev.get("secured_courts", 0) or 0),
                detail=_dump_detail(detail_meta),
                observed_at=el_obs.get("observed_at") or now_str,
            )

    return {"ok": True, "target_ym": ym, "state": get_step8_state(db, ym)}


def get_step8_state(db, target_ym=None):
    """Step ⑧（当落結果の確認・未確認分離）の画面状態を返す。"""
    ym = str(target_ym or default_target_ym()).strip()
    plan = db.get_or_create_plan(ym)
    accounts_by_id = {str(a["user_id"]).strip(): a for a in db.list_accounts()}
    parks_by_code = db.get_parks_by_code()

    raw = db.list_lottery_outcomes(plan["id"])
    outcomes = [_format_outcome(r, accounts_by_id, parks_by_code) for r in raw]
    won = [o for o in outcomes if o["outcome_status"] == "won"]
    lost = [o for o in outcomes if o["outcome_status"] == "lose"]
    unconfirmed = [o for o in outcomes if o["outcome_status"] == "unconfirmed"]

    elect_obs = db.list_site_observations(ym, "elect")
    fetch_failed_users = [
        {
            "user_id": o["user_id"],
            "owner_name": str(accounts_by_id.get(o["user_id"], {}).get("owner_name") or "").strip(),
            "error_detail": o.get("error_detail") or "取得失敗",
            "last_ok_observed_at": o.get("last_ok_observed_at", ""),
        }
        for o in elect_obs
        if o.get("fetch_status") != "ok"
    ]

    all_lost = bool(outcomes) and len(won) == 0 and len(unconfirmed) == 0
    already_reserved_count = sum(1 for o in won if o["reservation_status"] == "verified_reserved")

    return {
        "target_ym": ym,
        "outcomes": outcomes,
        "won_outcomes": won,
        "lost_outcomes": lost,
        "unconfirmed_outcomes": unconfirmed,
        "fetch_failed_users": fetch_failed_users,
        "summary": {
            "total_checked": len(outcomes),
            "won_count": len(won),
            "lose_count": len(lost),
            "unconfirmed_count": len(unconfirmed),
            "fetch_failed_count": len(fetch_failed_users),
            "already_reserved_count": already_reserved_count,
            "all_lost": all_lost,
        },
        "can_proceed_to_step9": len(won) > 0,
        "can_skip_to_step11": all_lost or (len(won) == 0 and len(outcomes) > 0 and len(unconfirmed) == 0),
    }


def confirm_lottery_loss(db, target_ym, outcome_uid, *, note="落選画面で確認済み"):
    """未確認枠をサイト落選画面で目視確認後に明示的に lose へ確定する。"""
    ym = str(target_ym or default_target_ym()).strip()
    plan = db.get_or_create_plan(ym)
    if plan.get("month_closed_at"):
        return {"ok": False, "month_closed": True, "message": "この対象月は月締め済みです。", "state": get_step8_state(db, ym)}
    cur = next((r for r in db.list_lottery_outcomes(plan["id"]) if str(r.get("outcome_uid")) == str(outcome_uid).strip()), None)
    if not cur:
        return {"ok": False, "message": "対象の結果が見つかりません。", "state": get_step8_state(db, ym)}
    if _is_protected_win_outcome(cur):
        return {
            "ok": False,
            "message": "確定操作済みまたは予約番号入力済みの枠は落選に変更できません。",
            "state": get_step8_state(db, ym),
        }
    prev_detail = _parse_detail(cur)
    detail_meta = {**prev_detail, "reservation_status": "not_applicable", "loss_confirmed": True, "notes": str(note or "落選画面で確認済み")}
    db.upsert_lottery_outcome(
        plan["id"],
        ym,
        cur["outcome_uid"],
        result_status="lose",
        selected=0,
        skipped_explicit=1,
        confirm_status="not_applicable",
        reservation_no="",
        secured_courts=0,
        detail=_dump_detail(detail_meta),
        observed_at=now_jst_tz_iso(),
    )
    return {"ok": True, "target_ym": ym, "state": get_step8_state(db, ym)}


def get_step9_state(db, target_ym=None):
    """Step ⑨（当選枠の中から確保する枠を選択・希望面数比較）の画面状態を返す。"""
    ym = str(target_ym or default_target_ym()).strip()
    plan = db.get_or_create_plan(ym)
    accounts_by_id = {str(a["user_id"]).strip(): a for a in db.list_accounts()}
    parks_by_code = db.get_parks_by_code()
    desired = _desired_courts_map(db, plan)

    won = [
        _format_outcome(r, accounts_by_id, parks_by_code)
        for r in db.list_lottery_outcomes(plan["id"])
        if r.get("result_status") == "won"
    ]

    grouped = {}
    for w in won:
        k = (w["play_date"], w["park_code"], int(w["slot_row"]))
        bucket = grouped.setdefault(
            k,
            {
                "play_date": w["play_date"],
                "park_code": w["park_code"],
                "park_name": w["park_name"],
                "slot_row": int(w["slot_row"]),
                "slot_label": w["slot_label"],
                "desired_courts": desired.get(k, 0),
                "won_count": 0,
                "selected_count": 0,
                "skipped_count": 0,
                "unselected_count": 0,
                "items": [],
            },
        )
        bucket["won_count"] += 1
        sel = w["selection_status"]
        if sel == "confirm":
            bucket["selected_count"] += 1
        elif sel == "skip":
            bucket["skipped_count"] += 1
        else:
            bucket["unselected_count"] += 1
        bucket["items"].append(w)

    slot_groups = []
    for k in sorted(set(grouped.keys()) | set(desired.keys())):
        if k in grouped:
            g = grouped[k]
        else:
            pd, pk, sr = k
            g = {
                "play_date": pd,
                "park_code": pk,
                "park_name": _park_label(parks_by_code, pk),
                "slot_row": sr,
                "slot_label": TIME_SLOT_LABELS.get(sr, str(sr)),
                "desired_courts": desired.get(k, 0),
                "won_count": 0,
                "selected_count": 0,
                "skipped_count": 0,
                "unselected_count": 0,
                "items": [],
            }
        g["gap_against_desired"] = g["selected_count"] - g["desired_courts"]
        slot_groups.append(g)

    selected_count = sum(1 for w in won if w["selection_status"] == "confirm")
    skipped_count = sum(1 for w in won if w["selection_status"] == "skip")
    pending_count = sum(1 for w in won if w["selection_status"] not in {"confirm", "skip"})

    return {
        "target_ym": ym,
        "won_outcomes": won,
        "slot_groups": slot_groups,
        "summary": {
            "won_count": len(won),
            "selected_count": selected_count,
            "skipped_count": skipped_count,
            "pending_count": pending_count,
        },
        "can_proceed_to_step10": selected_count > 0,
        "can_skip_to_step11": len(won) == 0 or (selected_count == 0 and pending_count == 0),
    }


def toggle_win_selection(db, target_ym, outcome_uid, decision, *, note=""):
    ym = str(target_ym or default_target_ym()).strip()
    if decision not in {"confirm", "skip", "unselected"}:
        return {"ok": False, "message": "選択状態は confirm / skip / unselected のみ指定できます。"}
    plan = db.get_or_create_plan(ym)
    if plan.get("month_closed_at"):
        return {"ok": False, "month_closed": True, "message": "この対象月は月締め済みのため変更できません。", "state": get_step9_state(db, ym)}
    rows = [r for r in db.list_lottery_outcomes(plan["id"]) if r["outcome_uid"] == outcome_uid]
    if not rows:
        return {"ok": False, "message": "指定された当選データが見つかりません。"}
    cur = rows[0]
    if cur.get("result_status") != "won":
        return {"ok": False, "message": "当選確定済みの結果のみ選択できます。"}
    if decision in {"skip", "unselected"} and _is_protected_win_outcome(cur):
        return {
            "ok": False,
            "protected": True,
            "message": "確定入力済みまたはサイト上で予約確認済みの当選枠は見送り・未選択へ変更できません。",
            "state": get_step9_state(db, ym),
        }

    sel_val = 1 if decision == "confirm" else 0
    skip_val = 1 if decision == "skip" else 0
    detail_meta = _parse_detail(cur)
    if note:
        detail_meta["notes"] = note

    db.upsert_lottery_outcome(
        plan["id"],
        ym,
        outcome_uid,
        selected=sel_val,
        skipped_explicit=skip_val,
        detail=_dump_detail(detail_meta),
    )
    return {"ok": True, "state": get_step9_state(db, ym)}


def skip_all_wins(db, target_ym, *, reason="当月は確保を見送る"):
    ym = str(target_ym or default_target_ym()).strip()
    plan = db.get_or_create_plan(ym)
    if plan.get("month_closed_at"):
        return {"ok": False, "month_closed": True, "message": "この対象月は月締め済みのため変更できません。", "state": get_step9_state(db, ym)}
    skipped_count = 0
    protected_count = 0
    for cur in db.list_lottery_outcomes(plan["id"]):
        if cur.get("result_status") != "won":
            continue
        if _is_protected_win_outcome(cur):
            protected_count += 1
            continue
        detail_meta = _parse_detail(cur)
        detail_meta["notes"] = reason
        detail_meta["reservation_status"] = "not_applicable"
        db.upsert_lottery_outcome(
            plan["id"],
            ym,
            cur["outcome_uid"],
            selected=0,
            skipped_explicit=1,
            confirm_status="skipped",
            secured_courts=0,
            detail=_dump_detail(detail_meta),
        )
        skipped_count += 1
    if protected_count > 0 and skipped_count == 0:
        return {
            "ok": False,
            "protected_count": protected_count,
            "skipped_count": 0,
            "message": f"確定済みまたは予約確認済みの枠が {protected_count} 件あるため一括見送りできませんでした。",
            "state": get_step9_state(db, ym),
        }
    return {
        "ok": True,
        "skipped_count": skipped_count,
        "protected_count": protected_count,
        "message": (
            f"{skipped_count} 件を見送りに設定しました（確定/予約済み {protected_count} 件は保護しました）。"
            if protected_count
            else f"{skipped_count} 件を見送りに設定しました。"
        ),
        "state": get_step9_state(db, ym),
    }


def _parse_people_count(value):
    if value in (None, ""):
        return None
    try:
        num = int(str(value).strip())
        return num if num >= 1 else None
    except (TypeError, ValueError):
        return None


def get_step10_state(db, target_ym=None):
    """Step ⑩（当選確定・安全ガード付き入力チェック・同人複数当選分離）の画面状態を返す。"""
    ym = str(target_ym or default_target_ym()).strip()
    plan = db.get_or_create_plan(ym)
    accounts_by_id = {str(a["user_id"]).strip(): a for a in db.list_accounts()}
    parks_by_code = db.get_parks_by_code()

    selected = [
        _format_outcome(r, accounts_by_id, parks_by_code)
        for r in db.list_lottery_outcomes(plan["id"])
        if (r.get("result_status") == "won" or _is_protected_win_outcome(r)) and int(r.get("selected", 0) or 0) == 1
    ]

    confirmed_count = 0
    captured_count = 0
    pending_input_count = 0
    for item in selected:
        form = item.get("confirm_form") or {}
        has_purpose = bool(str(form.get("purpose") or "").strip())
        has_people = _parse_people_count(form.get("people_count")) is not None
        item["form_complete"] = has_purpose and has_people
        if item["confirm_status"] in {"confirmed", "submitted_waiting_reserve"}:
            confirmed_count += 1
        elif item["confirm_status"] == "captured":
            captured_count += 1
            pending_input_count += 1
        else:
            pending_input_count += 1

    by_user_counts = {}
    for item in selected:
        by_user_counts[item["user_id"]] = by_user_counts.get(item["user_id"], 0) + 1
    for item in selected:
        item["multi_win_same_user"] = by_user_counts.get(item["user_id"], 0) > 1

    return {
        "target_ym": ym,
        "safety_mode": "capture_only",
        "safety_notice": "当選確定ツールは安全のためDOM採取モードのみ有効です。サイトでの確定操作後、こちらに利用目的・予定人数と確認状態を記録してください。",
        "items": selected,
        "summary": {
            "total_selected": len(selected),
            "confirmed_count": confirmed_count,
            "captured_count": captured_count,
            "pending_input_count": pending_input_count,
        },
        "can_proceed_to_step11": len(selected) == 0 or pending_input_count == 0,
    }


def update_win_confirm_form(
    db,
    target_ym,
    outcome_uid,
    *,
    purpose="",
    people_count=None,
    reservation_no="",
    note="",
):
    """Step ⑩の入力フォーム（利用目的・予定人数・予約番号・メモ）を下書き保存する。"""
    ym = str(target_ym or default_target_ym()).strip()
    plan = db.get_or_create_plan(ym)
    if plan.get("month_closed_at"):
        return {"ok": False, "month_closed": True, "message": "この対象月は月締め済みのため更新できません。", "state": get_step10_state(db, ym)}
    rows = [r for r in db.list_lottery_outcomes(plan["id"]) if r["outcome_uid"] == outcome_uid]
    if not rows:
        return {"ok": False, "message": "対象の当選枠が見つかりません。"}
    cur = rows[0]

    parsed_people = _parse_people_count(people_count)
    detail_meta = _parse_detail(cur)
    if note:
        detail_meta["notes"] = str(note).strip()

    db.upsert_lottery_outcome(
        plan["id"],
        ym,
        outcome_uid,
        purpose=str(purpose or "").strip(),
        headcount=str(parsed_people) if parsed_people is not None else "",
        reservation_no=str(reservation_no or "").strip() or cur.get("reservation_no", ""),
        detail=_dump_detail(detail_meta),
    )
    return {"ok": True, "state": get_step10_state(db, ym)}


def record_win_confirmation(
    db,
    target_ym,
    outcome_uid,
    *,
    status,
    purpose="",
    people_count=None,
    reservation_no="",
    note="",
):
    """Step ⑩: 利用目的・予定人数の必須チェックを行い、未入力のまま完了扱いにさせない。"""
    ym = str(target_ym or default_target_ym()).strip()
    if status not in {"confirmed", "submitted_waiting_reserve", "pending_reflection", "skipped", "captured"}:
        return {"ok": False, "message": f"不正な確定状態です: {status}"}

    plan = db.get_or_create_plan(ym)
    if plan.get("month_closed_at"):
        return {"ok": False, "month_closed": True, "message": "この対象月は月締め済みのため更新できません。", "state": get_step10_state(db, ym)}
    rows = [r for r in db.list_lottery_outcomes(plan["id"]) if r["outcome_uid"] == outcome_uid]
    if not rows:
        return {"ok": False, "message": "対象の当選枠が見つかりません。"}
    cur = rows[0]
    detail_meta = _parse_detail(cur)

    eff_purpose = str(purpose if purpose not in (None, "") else (cur.get("purpose") or "")).strip()
    eff_people = _parse_people_count(
        people_count if people_count not in (None, "") else cur.get("headcount")
    )
    eff_res_no = str(reservation_no or cur.get("reservation_no") or "").strip()

    if status in {"confirmed", "submitted_waiting_reserve"}:
        missing = []
        if not eff_purpose:
            missing.append("利用目的")
        if eff_people is None:
            missing.append("予定人数")
        if missing:
            return {
                "ok": False,
                "message": f"確定手続きを完了する前に「{'・'.join(missing)}」を入力してください。",
                "state": get_step10_state(db, ym),
            }

    if note:
        detail_meta["notes"] = str(note).strip()
    if status in {"confirmed", "submitted_waiting_reserve", "pending_reflection"}:
        detail_meta["reservation_status"] = "pending_reflection"
        next_sel, next_skip = int(cur.get("selected", 1) or 1), 0
    elif status == "skipped":
        detail_meta["reservation_status"] = "not_applicable"
        next_sel, next_skip = 0, 1
    else:
        next_sel, next_skip = int(cur.get("selected", 1) or 1), int(cur.get("skipped_explicit", 0) or 0)

    db.upsert_lottery_outcome(
        plan["id"],
        ym,
        outcome_uid,
        selected=next_sel,
        skipped_explicit=next_skip,
        purpose=eff_purpose,
        headcount=str(eff_people) if eff_people is not None else "",
        confirm_status=status,
        reservation_no=eff_res_no,
        detail=_dump_detail(detail_meta),
    )
    return {"ok": True, "state": get_step10_state(db, ym)}


def reconcile_reservations(db, target_ym=None):
    """Step ⑪: サイトの予約確認結果を厳密突合（今月・テニスのみ、重複排除、公園/時刻相殺禁止、反映待ち分離）。"""
    ym = str(target_ym or default_target_ym()).strip()
    plan = db.get_or_create_plan(ym)
    if plan.get("month_closed_at"):
        return {"ok": False, "month_closed": True, "message": "この対象月は月締め済みのため再照合できません。", "state": get_step11_state(db, ym)}
    sync_tool_results_to_observations(db, ym, "reserve")
    parks_by_code = db.get_parks_by_code()
    obs_by_uid = {str(o["user_id"]).strip(): o for o in db.list_site_observations(ym, "reserve")}

    outcomes = db.list_lottery_outcomes(plan["id"])
    target_confirm_outcomes = [
        o
        for o in outcomes
        if (o.get("result_status") == "won" or _is_protected_win_outcome(o)) and int(o.get("selected", 0) or 0) == 1
    ]

    valid_site_records = []
    other_scope_records = []
    duplicate_site_slots = []
    duplicate_rows_detected = []
    seen_exact_res = set()
    seen_user_time = {}

    for uid, obs in obs_by_uid.items():
        if obs.get("fetch_status") != "ok":
            continue
        for raw in _safe_json_loads(obs.get("raw_records_json"), []):
            norm = _normalize_observation_record(raw, ym, parks_by_code)
            if not norm:
                continue
            norm["user_id"] = uid
            if not norm["is_tennis"] or not norm["is_target_ym"]:
                norm["reason"] = "他種目" if not norm["is_tennis"] else "他月"
                other_scope_records.append(norm)
                continue
            dedup_key = (
                uid,
                norm["play_date"],
                norm["slot_row"],
                norm["park_code"],
                str(norm.get("application_no") or "").strip(),
            )
            exact_slot_only = (uid, norm["play_date"], norm["slot_row"], norm["park_code"])
            if dedup_key in seen_exact_res or any(
                (r["user_id"], r["play_date"], r["slot_row"], r["park_code"]) == exact_slot_only
                for r in valid_site_records
            ):
                duplicate_rows_detected.append(norm)
                continue
            seen_exact_res.add(dedup_key)
            valid_site_records.append(norm)
            seen_user_time.setdefault((uid, norm["play_date"], norm["slot_row"]), []).append(norm)

    for ut_key, recs in seen_user_time.items():
        if len(recs) > 1:
            duplicate_site_slots.append(
                {
                    "user_id": ut_key[0],
                    "play_date": ut_key[1],
                    "slot_row": ut_key[2],
                    "slot_label": TIME_SLOT_LABELS.get(ut_key[2], str(ut_key[2])),
                    "parks": [_park_label(parks_by_code, r["park_code"]) for r in recs],
                    "count": len(recs),
                }
            )

    verified_count = 0
    pending_reflection_count = 0
    fetch_failed_count = 0
    now_str = now_jst_tz_iso()

    for cur in target_confirm_outcomes:
        uid = str(cur["user_id"]).strip()
        obs = obs_by_uid.get(uid)
        detail_meta = _parse_detail(cur)
        secured = int(cur.get("secured_courts", 0) or 0)
        res_no = str(cur.get("reservation_no") or "").strip()

        if not obs or obs.get("fetch_status") != "ok":
            fetch_failed_count += 1
            new_res_status = "fetch_failed" if obs else "unverified"
        else:
            exact_key = (uid, cur["play_date"], int(cur["slot_row"]), cur["park_code"])
            matched_rec = next(
                (r for r in valid_site_records if (r["user_id"], r["play_date"], r["slot_row"], r["park_code"]) == exact_key),
                None,
            )
            if matched_rec is not None:
                new_res_status = "verified_reserved"
                secured = 1
                res_no = matched_rec.get("application_no") or res_no
                verified_count += 1
            else:
                secured = 0
                if cur.get("confirm_status") in {"confirmed", "submitted_waiting_reserve", "pending_reflection"}:
                    new_res_status = "pending_reflection"
                    pending_reflection_count += 1
                else:
                    new_res_status = "not_confirmed_on_site"

        detail_meta["reservation_status"] = new_res_status
        db.upsert_lottery_outcome(
            plan["id"],
            ym,
            cur["outcome_uid"],
            result_status="won" if new_res_status == "verified_reserved" else cur.get("result_status"),
            reservation_no=res_no,
            secured_courts=secured,
            detail=_dump_detail(detail_meta),
            observed_at=(obs.get("observed_at") if obs else "") or now_str,
        )

    return {
        "ok": True,
        "target_ym": ym,
        "verified_count": verified_count,
        "pending_reflection_count": pending_reflection_count,
        "fetch_failed_count": fetch_failed_count,
        "duplicate_site_slots": duplicate_site_slots,
        "duplicate_rows_detected": duplicate_rows_detected,
        "other_scope_records": other_scope_records,
        "state": get_step11_state(db, ym),
    }


def get_step11_state(db, target_ym=None):
    """Step ⑪（予約照合・厳密枠別充足・月次締め）の画面状態を返す。"""
    ym = str(target_ym or default_target_ym()).strip()
    plan = db.get_or_create_plan(ym)
    accounts_by_id = {str(a["user_id"]).strip(): a for a in db.list_accounts()}
    parks_by_code = db.get_parks_by_code()
    desired = _desired_courts_map(db, plan)

    obs_by_uid = {str(o["user_id"]).strip(): o for o in db.list_site_observations(ym, "reserve")}
    valid_site_records = []
    other_scope_records = []
    fetch_failed_users = []
    duplicate_rows_detected = []
    seen_exact_res = set()
    seen_user_time = {}

    for uid, obs in obs_by_uid.items():
        if obs.get("fetch_status") != "ok":
            fetch_failed_users.append(
                {
                    "user_id": uid,
                    "owner_name": str(accounts_by_id.get(uid, {}).get("owner_name") or "").strip(),
                    "error_detail": obs.get("error_detail") or "取得失敗",
                    "last_ok_observed_at": obs.get("last_ok_observed_at", ""),
                }
            )
            continue
        for raw in _safe_json_loads(obs.get("raw_records_json"), []):
            norm = _normalize_observation_record(raw, ym, parks_by_code)
            if not norm:
                continue
            norm["user_id"] = uid
            norm["owner_name"] = str(accounts_by_id.get(uid, {}).get("owner_name") or "").strip()
            norm["park_name"] = _park_label(parks_by_code, norm["park_code"])
            norm["slot_label"] = TIME_SLOT_LABELS.get(norm["slot_row"], str(norm["slot_row"]))
            if not norm["is_tennis"] or not norm["is_target_ym"]:
                norm["reason"] = "他種目" if not norm["is_tennis"] else "他月"
                other_scope_records.append(norm)
                continue
            dedup_key = (
                uid,
                norm["play_date"],
                norm["slot_row"],
                norm["park_code"],
                str(norm.get("application_no") or "").strip(),
            )
            exact_slot_only = (uid, norm["play_date"], norm["slot_row"], norm["park_code"])
            if dedup_key in seen_exact_res or any(
                (r["user_id"], r["play_date"], r["slot_row"], r["park_code"]) == exact_slot_only
                for r in valid_site_records
            ):
                duplicate_rows_detected.append(norm)
                continue
            seen_exact_res.add(dedup_key)
            valid_site_records.append(norm)
            seen_user_time.setdefault((uid, norm["play_date"], norm["slot_row"]), []).append(norm)

    duplicate_site_slots = [
        {
            "user_id": k[0],
            "owner_name": str(accounts_by_id.get(k[0], {}).get("owner_name") or "").strip(),
            "play_date": k[1],
            "slot_row": k[2],
            "slot_label": TIME_SLOT_LABELS.get(k[2], str(k[2])),
            "parks": [_park_label(parks_by_code, r["park_code"]) for r in recs],
            "count": len(recs),
        }
        for k, recs in sorted(seen_user_time.items())
        if len(recs) > 1
    ]

    outcomes = [
        _format_outcome(r, accounts_by_id, parks_by_code)
        for r in db.list_lottery_outcomes(plan["id"])
    ]
    selected = [
        o
        for o in outcomes
        if (o["outcome_status"] == "won" or _is_protected_win_outcome(o)) and o["selection_status"] == "confirm"
    ]

    verified_items = [o for o in selected if o["reservation_status"] == "verified_reserved"]
    pending_reflection_items = [o for o in selected if o["reservation_status"] == "pending_reflection"]
    fetch_failed_items = [o for o in selected if o["reservation_status"] == "fetch_failed"]
    unverified_items = [
        o
        for o in selected
        if o["reservation_status"] not in {"verified_reserved", "pending_reflection", "fetch_failed"}
    ]

    site_counts_by_slot = {}
    for rec in valid_site_records:
        k = (rec["play_date"], rec["park_code"], int(rec["slot_row"]))
        site_counts_by_slot[k] = site_counts_by_slot.get(k, 0) + 1

    all_slot_keys = sorted(
        set(desired.keys())
        | {(o["play_date"], o["park_code"], int(o["slot_row"])) for o in selected}
        | set(site_counts_by_slot.keys())
    )
    slot_reconciliation = []
    for k in all_slot_keys:
        pd, pk, sr = k
        des = desired.get(k, 0)
        sel_cnt = sum(1 for o in selected if (o["play_date"], o["park_code"], int(o["slot_row"])) == k)
        ver_cnt = sum(1 for o in verified_items if (o["play_date"], o["park_code"], int(o["slot_row"])) == k)
        pend_cnt = sum(1 for o in pending_reflection_items if (o["play_date"], o["park_code"], int(o["slot_row"])) == k)
        obs_cnt = site_counts_by_slot.get(k, 0)
        shortage = max(0, des - ver_cnt)
        excess = max(0, ver_cnt - des)
        slot_reconciliation.append(
            {
                "play_date": pd,
                "park_code": pk,
                "park_name": _park_label(parks_by_code, pk),
                "slot_row": sr,
                "slot_label": TIME_SLOT_LABELS.get(sr, str(sr)),
                "desired_courts": des,
                "selected_count": sel_cnt,
                "verified_reserved_count": ver_cnt,
                "pending_reflection_count": pend_cnt,
                "site_reserved_count": obs_cnt,
                "shortage": shortage,
                "excess": excess,
            }
        )

    closure = _safe_json_loads(plan.get("month_closure_json"), {})
    closed_at = str(plan.get("month_closed_at") or "")

    s3 = get_step3_state(db, ym, auto_init=False)
    s4 = get_step4_state(db, ym)
    s5 = get_step5_state(db, ym)
    s6 = get_step6_state(db, ym)
    s7 = get_step7_state(db, ym)
    s8 = get_step8_state(db, ym)
    s9 = get_step9_state(db, ym)
    s10 = get_step10_state(db, ym)

    upstream_blockers = []
    resume_step = None

    def _add_blocker(step_num, message):
        nonlocal resume_step
        upstream_blockers.append({"step": step_num, "message": message})
        if resume_step is None or step_num < resume_step:
            resume_step = step_num

    if int((s3.get("handoff_validation") or {}).get("committed_version", 0) or 0) <= 0 or s4.get("needs_recalc"):
        _add_blocker(3, "③ 割り振りが未確定または要再計算です")
    if (
        s4["summary"]["total_ops"] == 0
        or s4["summary"]["sending_count"] > 0
        or s4["summary"]["sendable_count"] > 0
        or s4["summary"].get("unknown_count", 0) > 0
    ):
        _add_blocker(4, "④ 夕方申込みに未送信・停止・結果不明が残っています")
    if not s5.get("can_proceed_to_step6"):
        _add_blocker(5, "⑤ 夕方申込みの照合・未反映処理が完了していません")
    if not s6.get("step6_mode"):
        _add_blocker(6, "⑥ 夜の最終調整または「夕方通りで確定」が完了していません")
    if not s7.get("can_proceed_to_step8"):
        _add_blocker(7, "⑦ 夜の追加・手動取消の反映が完了していません")
    if (
        s8["summary"]["total_checked"] == 0
        or s8["summary"]["unconfirmed_count"] > 0
        or len(s8.get("fetch_failed_users") or []) > 0
    ):
        _add_blocker(8, "⑧ 当落結果が未取得・未確認・取得失敗です")
    if s9["summary"]["won_count"] > 0 and s9["summary"]["pending_count"] > 0:
        _add_blocker(9, "⑨ 当選枠の確保/見送り選択が完了していません")
    if s10["summary"]["total_selected"] > 0 and not s10.get("can_proceed_to_step11"):
        _add_blocker(10, "⑩ 確保枠の確定入力が完了していません")

    has_step11_issues = bool(
        pending_reflection_items or fetch_failed_items or fetch_failed_users or duplicate_site_slots or unverified_items
    )
    if has_step11_issues and (resume_step is None or 11 < resume_step):
        resume_step = 11
    has_blocking_issues = has_step11_issues or bool(upstream_blockers)

    return {
        "target_ym": ym,
        "selected_items": selected,
        "verified_items": verified_items,
        "pending_reflection_items": pending_reflection_items,
        "fetch_failed_items": fetch_failed_items,
        "unverified_items": unverified_items,
        "duplicate_site_slots": duplicate_site_slots,
        "duplicate_rows_detected": duplicate_rows_detected,
        "other_scope_records": other_scope_records,
        "fetch_failed_users": fetch_failed_users,
        "slot_reconciliation": slot_reconciliation,
        "upstream_blockers": upstream_blockers,
        "resume_step": resume_step,
        "month_closed": bool(closed_at),
        "month_closed_at": closed_at,
        "month_closure": closure,
        "summary": {
            "selected_count": len(selected),
            "verified_count": len(verified_items),
            "pending_reflection_count": len(pending_reflection_items),
            "fetch_failed_count": len(fetch_failed_items) + len(fetch_failed_users),
            "unverified_count": len(unverified_items),
            "duplicate_count": len(duplicate_site_slots),
            "duplicate_rows_count": len(duplicate_rows_detected),
            "other_scope_count": len(other_scope_records),
            "won_total_count": sum(1 for o in outcomes if o["outcome_status"] == "won"),
            "total_desired_courts": sum(s["desired_courts"] for s in slot_reconciliation),
            "total_verified_courts": sum(s["verified_reserved_count"] for s in slot_reconciliation),
            "total_shortage": sum(s["shortage"] for s in slot_reconciliation),
            "total_excess": sum(s["excess"] for s in slot_reconciliation),
            "upstream_blocker_count": len(upstream_blockers),
        },
        "can_close_cleanly": not has_blocking_issues,
    }


def close_monthly_workflow(db, target_ym=None, *, closure_note="", force_with_note=False):
    """Step ⑪: 月次締めを記録する（未完了工程・反映待ち・重複・取得失敗がある場合は明示確認が必要）。"""
    ym = str(target_ym or default_target_ym()).strip()
    plan_check = db.get_or_create_plan(ym)
    if plan_check.get("month_closed_at"):
        return {
            "ok": False,
            "month_closed": True,
            "message": f"{ym} は既に月締め済みです（{plan_check.get('month_closed_at')}）。",
            "state": get_step11_state(db, ym),
        }
    st = get_step11_state(db, ym)
    if not st["can_close_cleanly"] and not (force_with_note and str(closure_note or "").strip()):
        reasons = [b["message"] for b in st.get("upstream_blockers") or []]
        if st["pending_reflection_items"]:
            reasons.append(f"反映待ち {len(st['pending_reflection_items'])} 件")
        if st["unverified_items"]:
            reasons.append(f"予約未照合 {len(st['unverified_items'])} 件")
        if st["fetch_failed_items"] or st["fetch_failed_users"]:
            reasons.append("予約取得失敗あり")
        if st["duplicate_site_slots"]:
            reasons.append(f"同日時の重複予約 {len(st['duplicate_site_slots'])} 件")
        return {
            "ok": False,
            "needs_confirm": True,
            "resume_step": st.get("resume_step"),
            "message": f"未解消項目（{', '.join(reasons)}）があるため通常締めできません。事情を記録して締める場合はメモを入力してください。",
            "state": st,
        }

    closed_at = now_jst_tz_iso()
    payload = {
        "closed_at": closed_at,
        "closure_note": str(closure_note or "").strip(),
        "force_with_note": bool(force_with_note),
        "summary": st["summary"],
    }
    db.update_plan(
        ym,
        month_closed_at=closed_at,
        month_closure_json=json.dumps(payload, ensure_ascii=False),
    )
    return {"ok": True, "month_closed_at": closed_at, "state": get_step11_state(db, ym)}


def get_monthly_resume_summary(db, target_ym=None, *, today=None):
    """①〜⑪の現在位置・最優先ステータス・次の一手サマリーを返す。"""
    ym = str(target_ym or default_target_ym()).strip()
    s1 = get_monthly_step1_state(db, ym, today=today)
    s2 = build_step2_state(db, ym, today=today)
    s3 = get_step3_state(db, ym, auto_init=False, today=today)
    s4 = get_step4_state(db, ym, today=today)
    s5 = get_step5_state(db, ym)
    s6 = get_step6_state(db, ym, today=today)
    s7 = get_step7_state(db, ym)
    s8 = get_step8_state(db, ym)
    s9 = get_step9_state(db, ym)
    s10 = get_step10_state(db, ym)
    s11 = get_step11_state(db, ym)

    step1_done = bool(s1.get("stage") == "ready_for_step2")
    s2_plan = s2.get("plan") or {}
    s2_sum = s2.get("summary") or {}
    s2_events = s2.get("events") or []
    step2_handoff = _safe_json_loads(s2_plan.get("step2_handoff_json"), {})
    step2_committed = bool(
        step2_handoff
        and int(step2_handoff.get("plan_version") or 0) > 0
        and str(step2_handoff.get("committed_at") or "").strip()
    )
    step2_can_handoff = bool((s2.get("handoff_validation") or {}).get("can_handoff"))
    step2_current_plan_ver = int(s2_plan.get("plan_version") or 1)
    step2_handoff_ver = int(step2_handoff.get("plan_version") or 0)
    step2_done = bool(
        step1_done
        and len(s2_events) > 0
        and step2_can_handoff
        and step2_committed
        and step2_handoff_ver >= step2_current_plan_ver
    )
    step3_committed = bool((s3.get("handoff_validation") or {}).get("committed_version", 0) > 0)
    step3_done = bool(step3_committed and not s4.get("needs_recalc"))
    step4_done = bool(s4["summary"]["total_ops"] > 0 and s4["summary"]["sendable_count"] == 0 and s4["summary"]["sending_count"] == 0)
    step5_done = bool(s5["can_proceed_to_step6"])
    step6_done = bool(s6["step6_mode"])
    step7_done = bool(s7["can_proceed_to_step8"])
    step8_done = bool(s8["summary"]["total_checked"] > 0 and s8["summary"]["unconfirmed_count"] == 0)
    step9_done = bool(s8["summary"]["all_lost"] or (s9["summary"]["won_count"] > 0 and s9["summary"]["pending_count"] == 0))
    step10_done = bool(s8["summary"]["all_lost"] or s9["can_skip_to_step11"] or (s10["summary"]["total_selected"] > 0 and s10["can_proceed_to_step11"]))
    step11_done = bool(s11["month_closed"])

    def _step2_incomplete_guidance():
        if not s2_events:
            return "次の工程", "② 練習日・公園・票数の計画を作成してください。", "② 練習日と票数へ"
        unselected_cnt = int(s2_sum.get("unselected_park_count", 0) or 0)
        if unselected_cnt > 0:
            return "要入力", f"② 公園が未選択の予定が {unselected_cnt}件 あります。", f"未選択{unselected_cnt}件を確認"
        blank_cnt = int(s2_sum.get("blank_slot_count", 0) or 0)
        if blank_cnt > 0:
            return "要入力", f"② 計画票が未入力の枠が {blank_cnt}枠 あります。", f"未入力{blank_cnt}枠を確認"
        reconfirm_cnt = int(s2_sum.get("reconfirm_slot_count", 0) or 0)
        if reconfirm_cnt > 0:
            return "要確認", f"② 再確認が必要な枠が {reconfirm_cnt}枠 あります。", f"要確認{reconfirm_cnt}枠を確認"
        if not step2_can_handoff:
            blockers = (s2.get("handoff_validation") or {}).get("blockers") or []
            msg = str(blockers[0].get("message") or "").strip() if blockers and isinstance(blockers[0], dict) else "② 計画の条件を確認してください。"
            return "要見直し", msg, "② 計画を確認"
        return "確定待ち", "② 計画の下書きが揃いました。「③に渡す内容を確定」で割り振りへ渡してください。", "② ③に渡す内容を確定"

    statuses = {
        1: "done" if step1_done else "current",
        2: "done" if step2_done else ("warning" if (step1_done and s2_events and not step2_can_handoff) else "todo"),
        3: "warning" if s4.get("needs_recalc") else ("done" if step3_done else "todo"),
        4: "warning" if s4.get("is_partial_stopped") else ("done" if step4_done else "todo"),
        5: "warning" if s5["summary"]["missing_count"] > 0 or s5["summary"]["fetch_failed_count"] > 0 else ("done" if step5_done else "todo"),
        6: "done" if step6_done else "todo",
        7: "skipped" if s7.get("skipped_entire_step7") else ("done" if step7_done else "todo"),
        8: "warning" if s8["summary"]["unconfirmed_count"] > 0 else ("done" if step8_done else "todo"),
        9: "skipped" if s8["summary"]["all_lost"] else ("done" if step9_done else "todo"),
        10: "skipped" if s8["summary"]["all_lost"] or s9["can_skip_to_step11"] else ("done" if step10_done else "todo"),
        11: "done" if step11_done else "todo",
    }

    if s11["month_closed"]:
        current_step = 11
        badge = "完了"
        headline = f"{ym} の月次処理は締め完了済みです。"
        cta_label = "⑪ 予約照合を開く"
    elif step1_done and s2_events and not step2_can_handoff:
        current_step = 2
        badge, headline, cta_label = _step2_incomplete_guidance()
    elif s4.get("needs_recalc"):
        current_step = 3
        badge = "要見直し"
        recalc_g = s3.get("recalc_guidance") or {}
        headline = recalc_g.get("message") or "①または②が更新されたため、③で割り振りの再計算・再確定が必要です。"
        cta_label = "③ 再計算を確認" if recalc_g.get("needs_recalc_action") else "③ 割り振りを見直す"
    elif s4.get("is_partial_stopped"):
        current_step = 4
        badge = "途中停止"
        headline = f"④ 夕方申込みが途中で止まっています（残り {s4['summary']['sendable_count']} 件を再開可能）。"
        cta_label = "④ 途中から再開する"
    elif s5["summary"]["missing_count"] > 0 or s5["summary"]["fetch_failed_count"] > 0:
        current_step = 5
        badge = "要確認"
        headline = f"⑤ サイト照合で未反映・取得失敗があります（未反映 {s5['summary']['missing_count']} 件）。"
        cta_label = "⑤ 照合結果を確認"
    elif s8["summary"]["unconfirmed_count"] > 0:
        current_step = 8
        badge = "要確認"
        headline = f"⑧ 当落結果が未確認の枠が {s8['summary']['unconfirmed_count']} 件あります。"
        cta_label = "⑧ 当落を確認する"
    elif s9["summary"]["won_count"] > 0 and s9["summary"]["pending_count"] > 0:
        current_step = 9
        badge = "判断待ち"
        headline = f"⑨ 当選 {s9['summary']['won_count']} 件から確保する枠を選んでください。"
        cta_label = "⑨ 確保枠を選ぶ"
    elif s10["summary"]["total_selected"] > 0 and not s10["can_proceed_to_step11"]:
        rem_cnt = int(s10["summary"]["pending_input_count"] or 0)
        current_step = 10
        badge = "対応中"
        headline = f"⑩ 確保枠の確定記録が残り {rem_cnt} 件あります。"
        cta_label = f"残り{rem_cnt}件を記録"
    elif s11["pending_reflection_items"] or s11["duplicate_site_slots"]:
        current_step = 11
        badge = "要確認"
        headline = "⑪ 予約確認で反映待ちまたは重複枠があります。サイトを確認してください。"
        cta_label = "⑪ 予約照合を開く"
    elif step8_done and s8["summary"]["unconfirmed_count"] == 0 and (s8["summary"]["all_lost"] or s9["can_skip_to_step11"] or step10_done):
        current_step = 11
        badge = "締め確認"
        headline = "⑪ 予約確認および月次締めを行ってください。"
        cta_label = "⑪ 予約照合・月次締めを開く"
    elif step7_done and s8["summary"]["total_checked"] == 0:
        current_step = 8
        badge = "次の工程"
        headline = "⑧ サイトの当落結果を取り込んで結果を確認してください。"
        cta_label = "⑧ 当落結果を取得"
    elif step6_done and not step7_done:
        current_step = 7
        badge = "実行待ち"
        headline = "⑦ 夜の追加・手動取消の反映を完了してください。"
        cta_label = "⑦ 夜の反映を見る"
    elif step5_done and not step6_done:
        current_step = 6
        badge = "判断待ち"
        headline = "⑥ 夜の最終調整を行うか、夕方通りで確定してください。"
        cta_label = "⑥ 夜の調整を開く"
    elif step4_done and not step5_done:
        current_step = 5
        badge = "確認待ち"
        headline = "⑤ 申込み内容確認を取り込み、④の予定と一致しているか照合してください。"
        cta_label = "⑤ 申込み照合を開く"
    elif step3_done and not step4_done:
        current_step = 4
        badge = "送信待ち"
        headline = "④ 夕方申込みを開始できます。"
        cta_label = "④ 夕方申込みへ進む"
    elif step2_done and not step3_done:
        current_step = 3
        badge = "割り振り"
        headline = "③ アカウント割り振りを確認し、④に渡す内容を確定してください。"
        cta_label = "③ 割り振りへ進む"
    elif step1_done and not step2_done:
        current_step = 2
        badge, headline, cta_label = _step2_incomplete_guidance()
    else:
        current_step = 1
        badge = "確認中"
        headline = "① 今月使う名義の期限確認と温存設定を進めてください。"
        cta_label = "① 名義確認を開く"

    statuses[current_step] = statuses.get(current_step) if statuses.get(current_step) in {"warning", "done", "skipped"} else "current"

    return {
        "target_ym": ym,
        "today_jst": (today or account_management.today_jst()).isoformat(),
        "current_step": current_step,
        "status_badge": badge,
        "headline": headline,
        "cta_label": cta_label,
        "step_statuses": {str(k): v for k, v in statuses.items()},
    }

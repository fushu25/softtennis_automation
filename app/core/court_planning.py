"""月次②（コート・票数の決定）の複数予定管理・推奨票計算・①継承・③引継ぎ検証ロジック。"""

import calendar
import datetime
import hashlib
import json
import math
import re

from core.account_management import get_monthly_step1_state
from core.local_db import default_target_ym, now_jst_iso
from core.planner import TIME_SLOT_LABELS, date_to_grid_position, parse_play_date


WEEKDAY_JP = ["月", "火", "水", "木", "金", "土", "日"]
PREFERRED_PARK_ORDER = ["sarue", "hikari", "toneri"]
EVENT_TYPES = ("通常練習", "練習試合")


def _ym_bounds(target_ym):
    m = re.match(r"^(\d{4})-(\d{2})$", str(target_ym or "").strip())
    if not m:
        raise ValueError(f"利用月の形式が不正です: {target_ym}")
    year = int(m.group(1))
    month = int(m.group(2))
    if not (1 <= month <= 12):
        raise ValueError(f"利用月の月が範囲外です: {target_ym}")
    return year, month, calendar.monthrange(year, month)[1]


def format_md_weekday(play_date):
    d = parse_play_date(play_date)
    if d is None:
        return {"date_label": str(play_date or ""), "weekday": "", "weekday_index": None}
    wd = WEEKDAY_JP[d.weekday()]
    return {
        "date_label": f"{d.month}/{d.day}",
        "full_label": f"{d.month}/{d.day}（{wd}）",
        "weekday": wd,
        "weekday_index": d.weekday(),
    }


def park_display_name(park):
    code = str((park or {}).get("code") or "").strip()
    name = str((park or {}).get("name") or code).strip()
    if code == "hikari" and name == "光":
        return "光が丘"
    return name


def _normalize_date_for_ym(raw_date, target_ym):
    text = str(raw_date or "").strip()
    if not text:
        return None
    d = parse_play_date(text)
    if d is not None:
        return d.isoformat()
    ym_y, ym_m, _ = _ym_bounds(target_ym)
    text_norm = text.translate(str.maketrans("０１２３４５６７８９／", "0123456789/"))
    m = re.search(r"(\d{1,2})\s*[/月]\s*(\d{1,2})", text_norm)
    if m:
        mo, dy = int(m.group(1)), int(m.group(2))
        if mo == ym_m:
            try:
                return datetime.date(ym_y, mo, dy).isoformat()
            except ValueError:
                return None
    return None


def _match_park_code(park_text, parks_by_code):
    raw = str(park_text or "").strip()
    if not raw:
        return ""
    if raw in parks_by_code:
        return raw
    for code, park in parks_by_code.items():
        names = {str(park.get("name") or "").strip(), park_display_name(park)}
        for nm in names:
            if nm and (nm == raw or nm in raw or raw in nm):
                return code
    if "猿江" in raw:
        return "sarue"
    if "光" in raw:
        return "hikari"
    if "舎人" in raw:
        return "toneri"
    return ""


def _parse_slot_row(slot_text):
    t = str(slot_text or "").strip()
    if t in {"5", "17", "17:00-19:00", "17-19", "17〜19時"} or t.startswith("17"):
        return 5
    if t in {"6", "19", "19:00-21:00", "19-21", "19〜21時"} or t.startswith("19"):
        return 6
    return None


def calculate_slot_recommendation(
    other_votes,
    desired_courts,
    total_courts,
    *,
    extra_buffer=0,
    fetch_status="ok",
    site_total_courts=None,
    prev_total_count=None,
    prev_fetched_at="",
):
    desired = max(0, int(desired_courts or 0))
    buf = max(0, int(extra_buffer or 0))
    total = int(total_courts) if total_courts is not None else 0

    if desired == 0:
        return {
            "status": "unused",
            "recommended_votes": 0,
            "base_votes": 0,
            "raw_votes": 0.0,
            "label": "利用なし",
            "reason": "希望面数が0面のため計画対象外",
            "prev_total_count": prev_total_count,
            "prev_fetched_at": prev_fetched_at,
        }

    if total <= 0:
        return {
            "status": "manual_required",
            "recommended_votes": None,
            "base_votes": None,
            "raw_votes": None,
            "label": "手動で判断",
            "reason": "総面数が不明または0以下のため手動で判断してください",
            "prev_total_count": prev_total_count,
            "prev_fetched_at": prev_fetched_at,
        }

    if site_total_courts is not None and int(site_total_courts) != total:
        return {
            "status": "court_count_mismatch",
            "recommended_votes": None,
            "base_votes": None,
            "raw_votes": None,
            "label": "面数要確認",
            "reason": f"設定総面数（{total}面）と取得対象面数（{int(site_total_courts)}面）が異なります",
            "prev_total_count": prev_total_count,
            "prev_fetched_at": prev_fetched_at,
        }

    if desired > total:
        return {
            "status": "exceeds_courts",
            "recommended_votes": None,
            "base_votes": None,
            "raw_votes": None,
            "label": "面数超過",
            "reason": f"希望面数（{desired}面）が総面数（{total}面）を超えています",
            "prev_total_count": prev_total_count,
            "prev_fetched_at": prev_fetched_at,
        }

    if desired == total:
        return {
            "status": "manual_required",
            "recommended_votes": None,
            "base_votes": None,
            "raw_votes": None,
            "label": "手動で判断",
            "reason": f"希望面数が総面数（{total}面）と同数のため通常式を適用しません",
            "prev_total_count": prev_total_count,
            "prev_fetched_at": prev_fetched_at,
        }

    if fetch_status != "ok" or other_votes is None:
        return {
            "status": "unavailable",
            "recommended_votes": None,
            "base_votes": None,
            "raw_votes": None,
            "label": "—",
            "reason": "申込数が未取得または取得不可のため推奨を計算できません",
            "prev_total_count": prev_total_count,
            "prev_fetched_at": prev_fetched_at,
        }

    others = max(0, int(other_votes))
    if others < 0:
        others = 0
    denom = total - desired
    raw = (float(others) * float(desired)) / float(denom)
    ceil_votes = math.ceil(raw)
    base = max(desired, ceil_votes)
    rec = base + buf
    return {
        "status": "ok",
        "recommended_votes": rec,
        "base_votes": base,
        "raw_votes": round(raw, 2),
        "label": f"{rec}票",
        "reason": "",
        "prev_total_count": prev_total_count,
        "prev_fetched_at": prev_fetched_at,
    }


def compute_own_applied_counts(db, target_ym, parks_by_code):
    rows = db.list_tool_results("applied_list", target_ym)
    counts = {}
    for row in rows:
        pd = _normalize_date_for_ym(row.get("col1"), target_ym)
        sr = _parse_slot_row(row.get("col2"))
        pk = _match_park_code(row.get("col3"), parks_by_code)
        if pd and sr in {5, 6} and pk:
            key = (pd, sr, pk)
            counts[key] = counts.get(key, 0) + 1
    return counts


def migrate_legacy_plan_days(db, plan_id, target_ym):
    """既存の plan_days を冪等に plan_events / plan_slot_votes / plan_park_counts へ移行する。"""
    legacy_days = db.list_plan_days(plan_id)
    if not legacy_days:
        return {"migrated_events": 0}
    existing_events = db.list_plan_events(plan_id)
    migrated_ids = {
        int(ev["legacy_plan_day_id"])
        for ev in existing_events
        if ev.get("legacy_plan_day_id") is not None
    }
    existing_event_dates = {
        str(ev.get("play_date") or "").strip()
        for ev in existing_events
        if str(ev.get("play_date") or "").strip()
    }
    now = now_jst_iso()
    migrated_events = 0

    for day in legacy_days:
        day_id = int(day["id"])
        if day_id in migrated_ids:
            continue
        pd = str(day.get("play_date") or "").strip()
        if not pd:
            continue
        park_code = str(day.get("selected_park_code") or "").strip()
        raw_dt = str(day.get("day_type") or "").strip()
        event_type = "練習試合" if "試合" in raw_dt else "通常練習"
        c17 = int(day.get("desired_courts_17") or 0)
        c19 = int(day.get("desired_courts_19") or 0)
        memo = str(day.get("memo") or "").strip()
        is_shadow_counts_row = (
            c17 == 0
            and c19 == 0
            and not memo
            and day.get("evening_votes_17") is None
            and day.get("evening_votes_19") is None
        )

        if pd not in existing_event_dates and not is_shadow_counts_row:
            db.create_plan_event(
                plan_id,
                pd,
                event_type=event_type,
                selected_park_code=park_code,
                desired_courts_17=c17,
                desired_courts_19=c19,
                memo=memo,
                legacy_plan_day_id=day_id,
            )
            existing_event_dates.add(pd)
            migrated_events += 1

        if park_code:
            for slot_row, field_name in ((5, "evening_votes_17"), (6, "evening_votes_19")):
                if db.get_plan_slot_vote(plan_id, pd, park_code, slot_row) is None:
                    raw_val = day.get(field_name)
                    if raw_val is not None:
                        db.upsert_plan_slot_vote(
                            plan_id,
                            pd,
                            park_code,
                            slot_row,
                            planned_votes=max(0, int(raw_val)),
                            source="migrated",
                            votes_updated_at=now,
                            needs_reconfirm=0,
                            reconfirm_reason="",
                        )

        existing_counts = {
            (c["play_date"], c["park_code"], int(c["slot_row"])): c
            for c in db.list_plan_park_counts(plan_id, phase="evening")
        }
        for pk, sr, col in (
            ("sarue", 5, "evening_sarue_17"),
            ("sarue", 6, "evening_sarue_19"),
            ("hikari", 5, "evening_hikari_17"),
            ("hikari", 6, "evening_hikari_19"),
        ):
            val = day.get(col)
            if val is not None and (pd, pk, sr) not in existing_counts:
                db.upsert_plan_park_count(
                    plan_id,
                    target_ym,
                    pd,
                    pk,
                    sr,
                    phase="evening",
                    total_count=int(val),
                    fetch_status="ok",
                    fetched_at=now,
                )
    return {"migrated_events": migrated_events}


def _comparison_parks(parks, events):
    by_code = {p["code"]: p for p in parks}
    used_codes = {ev.get("selected_park_code") for ev in events if ev.get("selected_park_code")}
    ordered = []
    seen = set()
    for code in PREFERRED_PARK_ORDER:
        if code in by_code:
            ordered.append(by_code[code])
            seen.add(code)
    for p in parks:
        code = p["code"]
        if code in seen:
            continue
        if int(p.get("counts_enabled", 0) or 0) or code in used_codes:
            ordered.append(p)
            seen.add(code)
    return [
        {
            "code": p["code"],
            "name": park_display_name(p),
            "raw_name": p["name"],
            "total_courts": int(p.get("total_courts", 0) or 0),
            "bname": str(p.get("bname") or "").strip(),
            "iname": str(p.get("iname") or "").strip(),
            "facility_verified": bool(str(p.get("iname") or "").strip()),
            "counts_enabled": bool(int(p.get("counts_enabled", 0) or 0)),
        }
        for p in ordered
    ]


def _step1_fingerprint(step1_state):
    rows = step1_state.get("rows") or []
    evening_ids = sorted(
        r["user_id"]
        for r in rows
        if r.get("check_state") == "available" and not int(r.get("reserve_for_night", 0) or 0)
    )
    night_ids = sorted(
        r["user_id"]
        for r in rows
        if r.get("check_state") == "available" and int(r.get("reserve_for_night", 0) or 0)
    )
    payload = {
        "evening_ids": evening_ids,
        "night_ids": night_ids,
        "stage": step1_state.get("stage", ""),
    }
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()[:16]
    return digest, evening_ids, night_ids


def _mark_group_slots_reconfirm(db, plan_id, play_date, park_code, slot_rows, reason):
    if not park_code:
        return
    for sr in slot_rows:
        existing = db.get_plan_slot_vote(plan_id, play_date, park_code, sr)
        if existing and existing.get("planned_votes") is not None:
            db.upsert_plan_slot_vote(
                plan_id,
                play_date,
                park_code,
                sr,
                needs_reconfirm=1,
                reconfirm_reason=reason,
            )


def _sync_slot_votes_with_counts(db, plan, events, parks_by_code):
    """計算パラメータ変化に追従して保存済み入力がある枠を必要に応じて要再確認へする。"""
    pass


def get_step2_state(db, target_ym=None, *, today=None):
    ym = str(target_ym or "").strip() or default_target_ym()
    year, month, month_days = _ym_bounds(ym)
    plan = db.get_or_create_plan(ym)
    migrate_legacy_plan_days(db, plan["id"], ym)

    step1 = get_monthly_step1_state(db, ym, today=today)
    digest, evening_user_ids, reserved_night_user_ids = _step1_fingerprint(step1)
    s1_counts = step1["counts"]
    evening_accounts = max(0, s1_counts["available"] - s1_counts["reserved_night_accounts"])
    evening_capacity = s1_counts["evening_votes"]
    night_reserved_capacity = s1_counts["night_reserved_votes"]

    parks_raw = db.list_parks()
    parks_by_code = {p["code"]: p for p in parks_raw}
    events = db.list_plan_events(plan["id"])
    comp_parks = _comparison_parks(parks_raw, events)
    comp_by_code = {p["code"]: p for p in comp_parks}

    extra_buffer = int(plan.get("extra_votes_buffer", 0) or 0)
    park_counts = db.list_plan_park_counts(plan["id"], phase="evening")
    counts_by_key = {(c["play_date"], c["park_code"], int(c["slot_row"])): c for c in park_counts}
    slot_votes = db.list_plan_slot_votes(plan["id"])
    votes_by_key = {(v["play_date"], v["park_code"], int(v["slot_row"])): v for v in slot_votes}
    own_applied = compute_own_applied_counts(db, ym, parks_by_code)

    # 同一日・同一公園のイベントを合算グループ化（未選択 '' は個別カードのまま扱う）
    group_members = {}
    for ev in events:
        pk = str(ev.get("selected_park_code") or "").strip()
        if pk:
            group_members.setdefault((ev["play_date"], pk), []).append(ev)

    # 日付ごとの登録済み概要（追加パネルでの同日既存通知用）
    events_by_date = {}
    for ev in events:
        events_by_date.setdefault(ev["play_date"], []).append(ev)
    existing_parks_by_date = {}
    for pd, ev_list in events_by_date.items():
        labels = []
        for ev in ev_list:
            pk = str(ev.get("selected_park_code") or "").strip()
            p_name = park_display_name(parks_by_code[pk]) if pk in parks_by_code else "公園未選択"
            labels.append({"event_id": ev["id"], "event_type": ev["event_type"], "park_code": pk, "park_name": p_name})
        existing_parks_by_date[pd] = labels

    def _build_comparisons(play_date, slot_row, desired_courts):
        comparisons = {}
        for park_meta in comp_parks:
            code = park_meta["code"]
            raw_rec = counts_by_key.get((play_date, code, slot_row))
            own = own_applied.get((play_date, slot_row, code), 0)
            fetch_status = raw_rec["fetch_status"] if raw_rec else "unfetched"
            raw_total = raw_rec["total_count"] if raw_rec else None
            fetched_at = raw_rec.get("fetched_at", "") if raw_rec else ""
            prev_total = raw_rec.get("prev_total_count") if raw_rec else None
            prev_at = raw_rec.get("prev_fetched_at", "") if raw_rec else ""
            site_courts = raw_rec.get("site_total_courts") if raw_rec else None
            mismatch_review = False
            other_votes = None
            if fetch_status == "ok" and raw_total is not None:
                if own > int(raw_total):
                    mismatch_review = True
                    other_votes = None
                else:
                    other_votes = max(0, int(raw_total) - own)

            calc = calculate_slot_recommendation(
                other_votes,
                desired_courts,
                park_meta["total_courts"],
                extra_buffer=extra_buffer,
                fetch_status="failed" if mismatch_review else fetch_status,
                site_total_courts=site_courts,
                prev_total_count=prev_total,
                prev_fetched_at=prev_at,
            )
            if mismatch_review:
                calc["status"] = "mismatch_review"
                calc["label"] = "要確認"
                calc["reason"] = f"照合済み自団体票（{own}票）がサイト総申込数（{raw_total}票）を上回っています"
            comparisons[code] = {
                "park_code": code,
                "park_name": park_meta["name"],
                "total_courts": park_meta["total_courts"],
                "facility_verified": park_meta["facility_verified"],
                "fetch_status": fetch_status,
                "total_count": raw_total,
                "own_applied_count": own,
                "other_votes": other_votes,
                "fetched_at": fetched_at,
                "error_detail": raw_rec.get("error_detail", "") if raw_rec else "",
                **calc,
            }
        return comparisons

    active_slots = []
    seen_group_keys = set()
    enriched_events = []

    for ev in events:
        pd = ev["play_date"]
        pk = str(ev.get("selected_park_code") or "").strip()
        date_meta = format_md_weekday(pd)
        grp_list = group_members.get((pd, pk), []) if pk else []
        is_merged = len(grp_list) > 1
        is_merge_primary = (not is_merged) or (grp_list[0]["id"] == ev["id"])
        group_key = (pd, pk) if pk else ("__event__", ev["id"])

        park_meta = comp_by_code.get(pk) or (
            {
                "code": pk,
                "name": park_display_name(parks_by_code[pk]),
                "total_courts": int(parks_by_code[pk].get("total_courts", 0) or 0),
                "facility_verified": bool(str(parks_by_code[pk].get("iname") or "").strip()),
            }
            if pk in parks_by_code
            else None
        )

        ev_slots = {}
        for slot_row, court_col in ((5, "desired_courts_17"), (6, "desired_courts_19")):
            ev_desired = max(0, int(ev.get(court_col) or 0))
            eff_desired = (
                sum(max(0, int(g.get(court_col) or 0)) for g in grp_list)
                if is_merged
                else ev_desired
            )
            comparisons = _build_comparisons(pd, slot_row, eff_desired)
            sel_comp = comparisons.get(pk) if pk else None
            vote_row = votes_by_key.get((pd, pk, slot_row)) if pk else None
            planned_votes = vote_row["planned_votes"] if vote_row else None
            needs_reconfirm = bool(vote_row.get("needs_reconfirm", 0)) if vote_row else False
            reconfirm_reason = vote_row.get("reconfirm_reason", "") if vote_row else ""
            vote_source = vote_row.get("source", "") if vote_row else ""
            votes_updated_at = vote_row.get("votes_updated_at", "") if vote_row else ""
            saved_votes = vote_row.get("saved_votes") if vote_row else None

            below_desired = (
                pk != ""
                and eff_desired > 0
                and planned_votes is not None
                and int(planned_votes) < eff_desired
            )
            counted_in_total = bool(pk and eff_desired > 0 and planned_votes is not None and is_merge_primary)
            if counted_in_total and (group_key, slot_row) not in seen_group_keys:
                seen_group_keys.add((group_key, slot_row))
                active_slots.append(
                    {
                        "play_date": pd,
                        "date_label": date_meta["full_label"],
                        "park_code": pk,
                        "park_name": park_meta["name"] if park_meta else "",
                        "facility_verified": park_meta["facility_verified"] if park_meta else False,
                        "slot_row": slot_row,
                        "slot_label": "17〜19時" if slot_row == 5 else "19〜21時",
                        "desired_courts": eff_desired,
                        "planned_votes": int(planned_votes),
                        "needs_reconfirm": needs_reconfirm,
                        "below_desired": below_desired,
                        "is_merged": is_merged,
                        "event_ids": [g["id"] for g in grp_list] if is_merged else [ev["id"]],
                    }
                )

            ev_slots[str(slot_row)] = {
                "slot_row": slot_row,
                "slot_label": "17〜19時" if slot_row == 5 else "19〜21時",
                "event_desired_courts": ev_desired,
                "effective_desired_courts": eff_desired,
                "comparisons": comparisons,
                "selected_comparison": sel_comp,
                "planned_votes": planned_votes,
                "vote_source": vote_source,
                "votes_updated_at": votes_updated_at,
                "saved_votes": saved_votes,
                "needs_reconfirm": needs_reconfirm,
                "reconfirm_reason": reconfirm_reason,
                "below_desired": below_desired,
                "is_merged": is_merged,
                "is_merge_primary": is_merge_primary,
                "merge_primary_event_id": grp_list[0]["id"] if is_merged else ev["id"],
                "merge_breakdown": (
                    [
                        {
                            "event_id": g["id"],
                            "event_type": g["event_type"],
                            "desired_courts": max(0, int(g.get(court_col) or 0)),
                        }
                        for g in grp_list
                    ]
                    if is_merged
                    else []
                ),
            }

        enriched_events.append(
            {
                **ev,
                **date_meta,
                "park_name": park_meta["name"] if park_meta else "公園未選択",
                "facility_verified": park_meta["facility_verified"] if park_meta else False,
                "is_merged": is_merged,
                "is_merge_primary": is_merge_primary,
                "merge_count": len(grp_list) if is_merged else 1,
                "slots": ev_slots,
            }
        )

    # 1. 月全体の合計チェック
    planned_total = sum(s["planned_votes"] for s in active_slots)
    month_diff = evening_capacity - planned_total

    # 2. 同日・同時間帯の複数公園横断チェック（合計不足と合算しない）
    slot_time_totals = {}
    for s in active_slots:
        key = (s["play_date"], s["slot_row"])
        entry = slot_time_totals.setdefault(
            key,
            {
                "play_date": s["play_date"],
                "date_label": s["date_label"],
                "slot_row": s["slot_row"],
                "slot_label": s["slot_label"],
                "planned_votes": 0,
                "limit_accounts": evening_accounts,
                "parks": [],
            },
        )
        entry["planned_votes"] += s["planned_votes"]
        entry["parks"].append(f"{s['park_name']} {s['planned_votes']}票")

    time_slot_conflicts = []
    for entry in slot_time_totals.values():
        if entry["planned_votes"] > entry["limit_accounts"]:
            entry["deficit"] = entry["planned_votes"] - entry["limit_accounts"]
            time_slot_conflicts.append(entry)

    # 未完了・要確認項目
    unselected_events = [e for e in enriched_events if not str(e.get("selected_park_code") or "").strip()]
    blank_slots = []
    reconfirm_slots = []
    unverified_facility_slots = []
    below_desired_warnings = []
    checked_group_slot = set()

    for ev in enriched_events:
        pk = str(ev.get("selected_park_code") or "").strip()
        if not pk:
            continue
        for sr_str in ("5", "6"):
            slot = ev["slots"][sr_str]
            if not slot["is_merge_primary"]:
                continue
            gk = (ev["play_date"], pk, sr_str)
            if gk in checked_group_slot:
                continue
            checked_group_slot.add(gk)
            if slot["effective_desired_courts"] <= 0:
                continue
            item_ref = {
                "event_id": ev["id"],
                "play_date": ev["play_date"],
                "date_label": ev["full_label"],
                "park_code": pk,
                "park_name": ev["park_name"],
                "slot_row": int(sr_str),
                "slot_label": slot["slot_label"],
                "desired_courts": slot["effective_desired_courts"],
            }
            if slot["planned_votes"] is None:
                blank_slots.append(item_ref)
            if slot["needs_reconfirm"]:
                reconfirm_slots.append({**item_ref, "reason": slot["reconfirm_reason"]})
            if not ev["facility_verified"] and (slot["planned_votes"] is None or int(slot["planned_votes"] or 0) > 0):
                unverified_facility_slots.append(item_ref)
            if slot["below_desired"] and int(slot["planned_votes"] or 0) >= 0:
                below_desired_warnings.append({**item_ref, "planned_votes": int(slot["planned_votes"])})

    # 前回引き継ぎや固定割り振りへの影響確認
    handoff_raw = {}
    try:
        handoff_raw = json.loads(plan.get("step2_handoff_json") or "{}")
    except Exception:
        handoff_raw = {}
    step1_changed_since_handoff = bool(
        handoff_raw
        and handoff_raw.get("step1_fingerprint")
        and handoff_raw.get("step1_fingerprint") != digest
    )

    allocs = db.list_allocations(plan["id"], phase="evening")
    locked_allocs = [a for a in allocs if int(a.get("locked", 0) or 0)]
    active_vote_map = {(s["play_date"], s["park_code"], s["slot_row"]): s["planned_votes"] for s in active_slots}
    locked_by_slot = {}
    for a in locked_allocs:
        k = (a["play_date"], a["park_code"], int(a["slot_row"]))
        locked_by_slot[k] = locked_by_slot.get(k, 0) + 1
    locked_impacts = []
    for (pd, pk, sr), cnt in locked_by_slot.items():
        planned_for_slot = active_vote_map.get((pd, pk, sr), 0)
        p_name = park_display_name(parks_by_code[pk]) if pk in parks_by_code else pk
        if planned_for_slot == 0:
            locked_impacts.append(
                f"{format_md_weekday(pd)['full_label']} {TIME_SLOT_LABELS.get(sr, sr)} {p_name}: 固定済み割り振り {cnt}票の対象枠が現在の計画に含まれていません（自動削除はしません）。"
            )
        elif cnt > planned_for_slot:
            locked_impacts.append(
                f"{format_md_weekday(pd)['full_label']} {TIME_SLOT_LABELS.get(sr, sr)} {p_name}: 計画票（{planned_for_slot}票）が固定済み割り振り（{cnt}票）より少ないです。"
            )

    blockers = []
    if step1["stage"] != "ready_for_step2":
        if s1_counts["pending_recheck"] > 0:
            blockers.append(
                {
                    "type": "step1_incomplete",
                    "message": f"①で未確認・要確認が {s1_counts['pending_recheck']}人 残っています（全員確認が完了すると③へ進めます）。",
                }
            )
        elif s1_counts["available"] == 0:
            blockers.append({"type": "step1_zero", "message": "①で利用可能な名義が0人です。"})

    if not enriched_events:
        blockers.append({"type": "no_events", "message": "練習・試合の予定が登録されていません。"})
    if unselected_events:
        blockers.append(
            {
                "type": "unselected_park",
                "message": f"公園が未選択の予定が {len(unselected_events)}件 あります。",
                "items": [{"event_id": e["id"], "label": f"{e['full_label']} {e['event_type']}"} for e in unselected_events],
            }
        )
    if blank_slots:
        blockers.append(
            {
                "type": "blank_votes",
                "message": f"計画票が空欄のままの枠が {len(blank_slots)}枠 あります（見送る場合は 0 を入力してください）。",
                "items": blank_slots,
            }
        )
    if reconfirm_slots:
        blockers.append(
            {
                "type": "reconfirm_required",
                "message": f"条件変更や申込数再取得のあとに確認が必要な枠が {len(reconfirm_slots)}枠 あります。",
                "items": reconfirm_slots,
            }
        )
    if unverified_facility_slots:
        blockers.append(
            {
                "type": "unverified_facility",
                "message": f"施設設定（施設コード）が未確認の公園が計画に含まれています（設定タブの公園マスタを確認してください）。",
                "items": unverified_facility_slots,
            }
        )
    if month_diff < 0:
        cap_label = (
            f"月の夕方上限（{evening_capacity}票）"
            if night_reserved_capacity > 0
            else f"今月の持ち票（{evening_capacity}票）"
        )
        blockers.append(
            {
                "type": "month_deficit",
                "message": f"{cap_label}に対して {abs(month_diff)}票 不足しています。",
            }
        )
    for conf in time_slot_conflicts:
        blockers.append(
            {
                "type": "slot_conflict",
                "message": f"{conf['date_label']} {conf['slot_label']} の合計が {conf['planned_votes']}票（{ ' / '.join(conf['parks']) }）で、夕方上限 {conf['limit_accounts']}人 を {conf['deficit']}票 超えています。",
                "play_date": conf["play_date"],
                "slot_row": conf["slot_row"],
            }
        )
    if enriched_events and not unselected_events and not blank_slots and planned_total == 0:
        blockers.append({"type": "zero_total_votes", "message": "割り振る票がありません（全枠が0票です）。"})

    # 対象月の全日リストと水・金デフォルトリスト
    calendar_dates = []
    wed_fri_dates = []
    existing_normal_dates = {
        e["play_date"] for e in events if e.get("event_type", "通常練習") == "通常練習"
    }
    for dnum in range(1, month_days + 1):
        d_obj = datetime.date(year, month, dnum)
        iso = d_obj.isoformat()
        wd = WEEKDAY_JP[d_obj.weekday()]
        calendar_dates.append(
            {
                "date": iso,
                "label": f"{month}/{dnum}（{wd}）",
                "weekday": wd,
                "weekday_index": d_obj.weekday(),
                "is_wed_fri": d_obj.weekday() in (2, 4),
                "has_normal_practice": iso in existing_normal_dates,
            }
        )
        if d_obj.weekday() in (2, 4):
            wed_fri_dates.append(calendar_dates[-1])

    month_closed_at = str(plan.get("month_closed_at") or "").strip()
    return {
        "target_ym": ym,
        "plan": plan,
        "month_closed": bool(month_closed_at),
        "month_closed_at": month_closed_at,
        "step1_summary": {
            "stage": step1["stage"],
            "stage_label": step1["stage_label"],
            "is_provisional": step1["is_provisional"],
            "available_accounts": s1_counts["available"],
            "evening_accounts": evening_accounts,
            "reserved_night_accounts": s1_counts["reserved_night_accounts"],
            "evening_capacity": evening_capacity,
            "night_reserved_capacity": night_reserved_capacity,
            "pending_recheck": s1_counts["pending_recheck"],
            "unresolved_writebacks": step1["writeback_counts"]["unresolved"],
            "evening_user_ids": evening_user_ids,
            "reserved_night_user_ids": reserved_night_user_ids,
            "step1_fingerprint": digest,
        },
        "parks": comp_parks,
        "events": enriched_events,
        "existing_parks_by_date": existing_parks_by_date,
        "calendar_dates": calendar_dates,
        "wed_fri_dates": wed_fri_dates,
        "summary": {
            "available_accounts": s1_counts["available"],
            "total_available_votes": int(s1_counts["total_votes"]),
            "evening_capacity": evening_capacity,
            "planned_evening_votes": planned_total,
            "night_reserved_votes": night_reserved_capacity,
            "night_remaining_votes": max(0, int(s1_counts["total_votes"]) - planned_total) if month_diff >= 0 else 0,
            "month_remaining": month_diff,
            "month_deficit": abs(month_diff) if month_diff < 0 else 0,
            "evening_accounts": evening_accounts,
            "unselected_park_count": len(unselected_events),
            "blank_slot_count": len(blank_slots),
            "reconfirm_slot_count": len(reconfirm_slots),
            "time_slot_conflicts": time_slot_conflicts,
            "active_slot_count": len(active_slots),
            "positive_slot_count": sum(1 for s in active_slots if s["planned_votes"] > 0),
        },
        "handoff_validation": {
            "can_handoff": len(blockers) == 0,
            "blockers": blockers,
            "below_desired_warnings": below_desired_warnings,
            "step1_changed_since_handoff": step1_changed_since_handoff,
            "locked_impacts": locked_impacts,
            "last_handoff": handoff_raw or None,
        },
    }


def _month_closed_response(db, ym):
    plan = db.get_or_create_plan(ym)
    if str(plan.get("month_closed_at") or "").strip():
        return {
            "ok": False,
            "month_closed": True,
            "message": f"{ym} は月次締め完了済みのため計画を変更できません（翌月に切り替えて編集してください）。",
        }
    return None


def _validate_date_in_ym(play_date, target_ym):
    d = parse_play_date(play_date)
    if d is None:
        raise ValueError(f"日付の形式が不正です: {play_date}")
    year, month, _ = _ym_bounds(target_ym)
    if d.year != year or d.month != month:
        raise ValueError(f"{d.isoformat()} は対象利用月（{target_ym}）の範囲外です。")
    date_to_grid_position(d)
    return d.isoformat()


def bulk_add_wed_fri_events(
    db,
    target_ym,
    *,
    selected_dates=None,
    desired_courts_17=3,
    desired_courts_19=1,
    selected_park_code="",
):
    ym = str(target_ym or "").strip() or default_target_ym()
    closed_res = _month_closed_response(db, ym)
    if closed_res:
        return closed_res
    year, month, month_days = _ym_bounds(ym)
    plan = db.get_or_create_plan(ym)
    migrate_legacy_plan_days(db, plan["id"], ym)

    c17 = max(0, min(8, int(desired_courts_17 if desired_courts_17 is not None else 3)))
    c19 = max(0, min(8, int(desired_courts_19 if desired_courts_19 is not None else 1)))
    pk = str(selected_park_code or "").strip()

    all_wed_fri = [
        datetime.date(year, month, day_num).isoformat()
        for day_num in range(1, month_days + 1)
        if datetime.date(year, month, day_num).weekday() in (2, 4)
    ]
    if selected_dates is not None:
        wanted = {_validate_date_in_ym(d, ym) for d in selected_dates}
        target_dates = [d for d in all_wed_fri if d in wanted]
    else:
        target_dates = all_wed_fri

    existing = db.list_plan_events(plan["id"])
    existing_normal_dates = {
        e["play_date"] for e in existing if e.get("event_type", "通常練習") == "通常練習"
    }
    added = 0
    skipped = 0
    for iso in target_dates:
        if iso in existing_normal_dates:
            skipped += 1
            continue
        db.create_plan_event(
            plan["id"],
            iso,
            event_type="通常練習",
            selected_park_code=pk,
            desired_courts_17=c17,
            desired_courts_19=c19,
        )
        added += 1
    return {"ok": True, "added": added, "skipped": skipped}


def add_plan_event(
    db,
    target_ym,
    *,
    play_date,
    event_type="通常練習",
    selected_park_code="",
    desired_courts_17=3,
    desired_courts_19=1,
    confirm_merge=False,
):
    ym = str(target_ym or "").strip() or default_target_ym()
    closed_res = _month_closed_response(db, ym)
    if closed_res:
        return closed_res
    iso = _validate_date_in_ym(play_date, ym)
    ev_type = str(event_type or "通常練習").strip()
    if ev_type not in EVENT_TYPES:
        ev_type = "通常練習"
    pk = str(selected_park_code or "").strip()
    c17 = max(0, min(8, int(desired_courts_17 if desired_courts_17 is not None else 3)))
    c19 = max(0, min(8, int(desired_courts_19 if desired_courts_19 is not None else 1)))

    plan = db.get_or_create_plan(ym)
    migrate_legacy_plan_days(db, plan["id"], ym)
    existing = db.list_plan_events(plan["id"])
    same_park = [e for e in existing if e["play_date"] == iso and pk and e.get("selected_park_code") == pk]

    if same_park and not confirm_merge:
        parks_by_code = db.get_parks_by_code()
        p_name = park_display_name(parks_by_code.get(pk, {"code": pk, "name": pk}))
        cur17 = sum(int(e.get("desired_courts_17") or 0) for e in same_park)
        cur19 = sum(int(e.get("desired_courts_19") or 0) for e in same_park)
        return {
            "ok": False,
            "requires_merge_confirm": True,
            "message": (
                f"{format_md_weekday(iso)['full_label']} の「{p_name}」にはすでに予定があります。"
                f"\n合算すると 17〜19時は {cur17 + c17}面（現在 {cur17}＋今回 {c17}）、"
                f"19〜21時は {cur19 + c19}面（現在 {cur19}＋今回 {c19}）として推奨票と計画票を1回だけ管理します。合算して追加しますか？"
            ),
        }

    ev = db.create_plan_event(
        plan["id"],
        iso,
        event_type=ev_type,
        selected_park_code=pk,
        desired_courts_17=c17,
        desired_courts_19=c19,
    )
    if same_park:
        _mark_group_slots_reconfirm(
            db,
            plan["id"],
            iso,
            pk,
            [5, 6],
            "同日・同じ公園で合算したため計画票を再確認してください",
        )
    return {"ok": True, "event": ev}


def update_plan_event(
    db,
    target_ym,
    event_id,
    *,
    play_date=None,
    event_type=None,
    selected_park_code=None,
    desired_courts_17=None,
    desired_courts_19=None,
    confirm_merge=False,
):
    ym = str(target_ym or "").strip() or default_target_ym()
    closed_res = _month_closed_response(db, ym)
    if closed_res:
        return closed_res
    plan = db.get_or_create_plan(ym)
    ev = db.get_plan_event(event_id)
    if not ev or int(ev["plan_id"]) != int(plan["id"]):
        raise ValueError("対象の予定が見つかりません。")

    old_date = ev["play_date"]
    old_park = str(ev.get("selected_park_code") or "").strip()
    new_date = _validate_date_in_ym(play_date, ym) if play_date is not None else old_date
    new_type = str(event_type or ev.get("event_type") or "通常練習").strip()
    if new_type not in EVENT_TYPES:
        new_type = ev.get("event_type") or "通常練習"
    new_park = str(selected_park_code if selected_park_code is not None else old_park).strip()
    new_c17 = max(0, min(8, int(desired_courts_17 if desired_courts_17 is not None else ev["desired_courts_17"])))
    new_c19 = max(0, min(8, int(desired_courts_19 if desired_courts_19 is not None else ev["desired_courts_19"])))

    all_events = db.list_plan_events(plan["id"])
    others_same_target = [
        e for e in all_events
        if int(e["id"]) != int(ev["id"]) and e["play_date"] == new_date and new_park and e.get("selected_park_code") == new_park
    ]
    if (new_date != old_date or new_park != old_park) and others_same_target and not confirm_merge:
        parks_by_code = db.get_parks_by_code()
        p_name = park_display_name(parks_by_code.get(new_park, {"code": new_park, "name": new_park}))
        return {
            "ok": False,
            "requires_merge_confirm": True,
            "message": f"{format_md_weekday(new_date)['full_label']} にはすでに「{p_name}」の予定があります。同じ公園として合算しますか？",
        }

    db.update_plan_event(
        ev["id"],
        play_date=new_date,
        event_type=new_type,
        selected_park_code=new_park,
        desired_courts_17=new_c17,
        desired_courts_19=new_c19,
    )

    all_after = db.list_plan_events(plan["id"])

    # 公園または日付が変わった場合の計画票移行・分離
    if new_date != old_date or new_park != old_park:
        old_siblings = [
            e for e in all_after if e["play_date"] == old_date and old_park and e.get("selected_park_code") == old_park
        ]
        if old_park:
            if not old_siblings:
                # 元の (old_date, old_park) に他に予定がなければ新しい先へ移し（移先が空の時のみ）、要確認を付ける
                for sr in (5, 6):
                    old_v = db.get_plan_slot_vote(plan["id"], old_date, old_park, sr)
                    if old_v:
                        if new_park and db.get_plan_slot_vote(plan["id"], new_date, new_park, sr) is None and old_v.get("planned_votes") is not None:
                            db.upsert_plan_slot_vote(
                                plan["id"],
                                new_date,
                                new_park,
                                sr,
                                planned_votes=old_v["planned_votes"],
                                source=old_v.get("source") or "manual",
                                votes_updated_at=old_v.get("votes_updated_at") or "",
                                saved_votes=old_v.get("saved_votes"),
                                needs_reconfirm=1,
                                reconfirm_reason="公園または日付を変更したため計画票を確認してください",
                            )
                        db.delete_plan_slot_vote(plan["id"], old_date, old_park, sr)
            else:
                # 合算から1件を別公園へ解いた場合: 二重移送せず元のグループに要再確認のみ付ける
                _mark_group_slots_reconfirm(
                    db,
                    plan["id"],
                    old_date,
                    old_park,
                    [5, 6],
                    "同日同公園の予定構成が変わったため計画票を再確認してください",
                )
        if new_park and others_same_target:
            _mark_group_slots_reconfirm(
                db,
                plan["id"],
                new_date,
                new_park,
                [5, 6],
                "同日・同じ公園で合算したため計画票を再確認してください",
            )
    elif new_park:
        # 同じ (date, park) 上で希望面数が変わった場合の保存・復帰処理
        same_group = [
            e for e in all_after if e["play_date"] == new_date and e.get("selected_park_code") == new_park
        ]
        for sr, col, old_c, new_c in (
            (5, "desired_courts_17", int(ev["desired_courts_17"] or 0), new_c17),
            (6, "desired_courts_19", int(ev["desired_courts_19"] or 0), new_c19),
        ):
            eff_after = sum(int(e.get(col) or 0) for e in same_group)
            vote_row = db.get_plan_slot_vote(plan["id"], new_date, new_park, sr)
            if eff_after == 0 and vote_row and vote_row.get("planned_votes") is not None:
                db.upsert_plan_slot_vote(
                    plan["id"],
                    new_date,
                    new_park,
                    sr,
                    planned_votes=None,
                    saved_votes=vote_row["planned_votes"],
                    needs_reconfirm=0,
                    reconfirm_reason="",
                )
            elif eff_after > 0 and old_c == 0 and new_c > 0 and vote_row and vote_row.get("planned_votes") is None and vote_row.get("saved_votes") is not None:
                db.upsert_plan_slot_vote(
                    plan["id"],
                    new_date,
                    new_park,
                    sr,
                    planned_votes=vote_row["saved_votes"],
                    saved_votes=None,
                    needs_reconfirm=1,
                    reconfirm_reason="利用再開のため以前の計画票を戻しました。確認してください",
                )
            elif new_c != old_c and vote_row and vote_row.get("planned_votes") is not None:
                _mark_group_slots_reconfirm(
                    db,
                    plan["id"],
                    new_date,
                    new_park,
                    [sr],
                    "希望面数が変更されたため計画票を再確認してください",
                )

    return {"ok": True, "event": db.get_plan_event(ev["id"])}


def delete_plan_event(db, target_ym, event_id):
    ym = str(target_ym or "").strip() or default_target_ym()
    closed_res = _month_closed_response(db, ym)
    if closed_res:
        return closed_res
    plan = db.get_or_create_plan(ym)
    ev = db.get_plan_event(event_id)
    if not ev or int(ev["plan_id"]) != int(plan["id"]):
        return {"ok": True}
    pd = ev["play_date"]
    pk = str(ev.get("selected_park_code") or "").strip()
    legacy_id = ev.get("legacy_plan_day_id")
    db.delete_plan_event(ev["id"])
    if legacy_id is not None:
        remaining_same_legacy = [
            e for e in db.list_plan_events(plan["id"]) if e.get("legacy_plan_day_id") == legacy_id
        ]
        if not remaining_same_legacy:
            db.delete_plan_day(plan["id"], pd)

    if pk:
        siblings = [e for e in db.list_plan_events(plan["id"]) if e["play_date"] == pd and e.get("selected_park_code") == pk]
        if not siblings:
            db.delete_plan_slot_vote(plan["id"], pd, pk)
        else:
            _mark_group_slots_reconfirm(
                db,
                plan["id"],
                pd,
                pk,
                [5, 6],
                "同日同公園の予定が削除されたため計画票を再確認してください",
            )
    return {"ok": True}


def set_slot_planned_votes(
    db,
    target_ym,
    play_date,
    park_code,
    slot_row,
    votes_value=None,
    *,
    confirm_current=False,
):
    ym = str(target_ym or "").strip() or default_target_ym()
    closed_res = _month_closed_response(db, ym)
    if closed_res:
        return closed_res
    iso = _validate_date_in_ym(play_date, ym)
    pk = str(park_code or "").strip()
    if not pk:
        raise ValueError("先に公園を選択してください。")
    sr = int(slot_row)
    if sr not in (5, 6):
        raise ValueError(f"時間帯が不正です: {slot_row}")

    plan = db.get_or_create_plan(ym)
    existing = db.get_plan_slot_vote(plan["id"], iso, pk, sr)
    now = now_jst_iso()

    if confirm_current:
        if not existing or existing.get("planned_votes") is None:
            raise ValueError("確認対象の票数がありません。")
        row = db.upsert_plan_slot_vote(
            plan["id"],
            iso,
            pk,
            sr,
            needs_reconfirm=0,
            reconfirm_reason="",
            votes_updated_at=now,
        )
        return {"ok": True, "slot_vote": row}

    raw = "" if votes_value is None else str(votes_value).strip()
    if raw == "":
        row = db.upsert_plan_slot_vote(
            plan["id"],
            iso,
            pk,
            sr,
            planned_votes=None,
            source="",
            votes_updated_at=now,
            saved_votes=None,
            needs_reconfirm=0,
            reconfirm_reason="",
        )
        return {"ok": True, "slot_vote": row}

    try:
        num = int(raw)
    except ValueError as exc:
        raise ValueError("計画票数は 0 以上の整数で入力してください。") from exc
    if num < 0:
        raise ValueError("計画票数は 0 以上の整数で入力してください。")

    row = db.upsert_plan_slot_vote(
        plan["id"],
        iso,
        pk,
        sr,
        planned_votes=num,
        source="manual",
        votes_updated_at=now,
        saved_votes=None,
        needs_reconfirm=0,
        reconfirm_reason="",
    )
    return {"ok": True, "slot_vote": row}


def fill_empty_recommended_votes(db, target_ym=None):
    """公園選択済み・有効な推奨値あり・計画票が空欄の枠だけに推奨票を入れる。"""
    ym = str(target_ym or "").strip() or default_target_ym()
    closed_res = _month_closed_response(db, ym)
    if closed_res:
        return closed_res
    state = get_step2_state(db, ym)
    plan_id = int(state["plan"]["id"])
    now = now_jst_iso()

    filled_count = 0
    skipped = []
    seen_groups = set()

    for ev in state["events"]:
        pk = str(ev.get("selected_park_code") or "").strip()
        for sr_str in ("5", "6"):
            slot = ev["slots"][sr_str]
            if slot["effective_desired_courts"] <= 0:
                continue
            if not pk:
                skipped.append(f"{ev['full_label']} {slot['slot_label']}: 公園未選択")
                continue
            gk = (ev["play_date"], pk, int(sr_str))
            if gk in seen_groups:
                continue
            seen_groups.add(gk)
            if slot["planned_votes"] is not None:
                skipped.append(f"{ev['full_label']} {slot['slot_label']}: 入力済み（{slot['planned_votes']}票）")
                continue
            comp = slot.get("selected_comparison")
            if not comp or comp["status"] != "ok" or comp["recommended_votes"] is None:
                reason = (comp or {}).get("reason") or (comp or {}).get("label") or "申込数未取得"
                skipped.append(f"{ev['full_label']} {slot['slot_label']}: {reason}")
                continue
            db.upsert_plan_slot_vote(
                plan_id,
                ev["play_date"],
                pk,
                int(sr_str),
                planned_votes=int(comp["recommended_votes"]),
                source="recommended",
                votes_updated_at=now,
                needs_reconfirm=0,
                reconfirm_reason="",
            )
            filled_count += 1

    return {"ok": True, "filled_count": filled_count, "skipped_reasons": skipped}


def save_park_counts_for_month(db, target_ym, phase, records):
    """対象月の申込数を公園・日付・時間帯単位で保存する。別月の日付は混ぜず、欠損は 0 にしない。"""
    ym = str(target_ym or "").strip() or default_target_ym()
    closed_res = _month_closed_response(db, ym)
    if closed_res:
        return closed_res
    year, month, _ = _ym_bounds(ym)
    plan = db.get_or_create_plan(ym)
    migrate_legacy_plan_days(db, plan["id"], ym)
    ph = "night" if phase == "night" else "evening"
    now = now_jst_iso()

    existing_events = db.list_plan_events(plan["id"])
    saved = 0
    ignored_other_month = 0
    reconfirmed_slots = 0

    for rec in records or []:
        pd_iso = _normalize_date_for_ym(rec.get("play_date"), ym)
        if not pd_iso:
            ignored_other_month += 1
            continue
        d_obj = parse_play_date(pd_iso)
        if not d_obj or d_obj.year != year or d_obj.month != month:
            ignored_other_month += 1
            continue
        pk = str(rec.get("park_code") or "").strip()
        sr = int(rec.get("slot_row") or 5)
        if not pk or sr not in (5, 6):
            continue

        status = str(rec.get("fetch_status") or ("ok" if rec.get("total_count") is not None else "failed"))
        total_val = rec.get("total_count") if status == "ok" else None
        site_courts = rec.get("site_total_courts")
        err_detail = str(rec.get("error_detail") or "").strip()
        fetched_at = str(rec.get("fetched_at") or now).strip()

        db.upsert_plan_park_count(
            plan["id"],
            ym,
            pd_iso,
            pk,
            sr,
            phase=ph,
            total_count=total_val,
            fetch_status=status,
            fetched_at=fetched_at,
            site_total_courts=site_courts,
            error_detail=err_detail,
        )
        saved += 1

        if ph == "evening":
            has_selected = any(
                e["play_date"] == pd_iso and e.get("selected_park_code") == pk
                for e in existing_events
            )
            vote_row = db.get_plan_slot_vote(plan["id"], pd_iso, pk, sr)
            if has_selected and vote_row and vote_row.get("planned_votes") is not None:
                db.upsert_plan_slot_vote(
                    plan["id"],
                    pd_iso,
                    pk,
                    sr,
                    needs_reconfirm=1,
                    reconfirm_reason="最新の申込数を取得したため計画票を確認してください",
                )
                reconfirmed_slots += 1

    return {
        "ok": True,
        "saved": saved,
        "ignored_other_month": ignored_other_month,
        "reconfirmed_slots": reconfirmed_slots,
    }


def build_allocation_demand_days(db, target_ym):
    """③ 割り振り・実行用: ②の複数予定（同日別公園を含む）を損失なく日別/公園別リクエスト一覧へ展開する。"""
    ym = str(target_ym or "").strip() or default_target_ym()
    plan = db.get_or_create_plan(ym)
    migrate_legacy_plan_days(db, plan["id"], ym)
    events = db.list_plan_events(plan["id"])
    legacy_days = db.list_plan_days(plan["id"])
    if not events and legacy_days:
        return legacy_days

    votes = {(v["play_date"], v["park_code"], int(v["slot_row"])): v for v in db.list_plan_slot_votes(plan["id"])}
    legacy_by_date = {d["play_date"]: d for d in legacy_days}
    groups = {}
    for ev in events:
        pk = str(ev.get("selected_park_code") or "").strip()
        if not pk:
            continue
        groups.setdefault((ev["play_date"], pk), []).append(ev)

    rows = []
    for (pd, pk), ev_list in sorted(groups.items(), key=lambda x: (x[0][0], x[0][1])):
        v17 = votes.get((pd, pk, 5))
        v19 = votes.get((pd, pk, 6))
        c17 = sum(int(e.get("desired_courts_17") or 0) for e in ev_list)
        c19 = sum(int(e.get("desired_courts_19") or 0) for e in ev_list)
        ev17 = int(v17["planned_votes"]) if (v17 and v17.get("planned_votes") is not None and c17 > 0) else 0
        ev19 = int(v19["planned_votes"]) if (v19 and v19.get("planned_votes") is not None and c19 > 0) else 0
        leg = legacy_by_date.get(pd, {})
        nt17 = int(leg.get("night_extra_votes_17") or 0) if leg.get("selected_park_code") == pk else 0
        nt19 = int(leg.get("night_extra_votes_19") or 0) if leg.get("selected_park_code") == pk else 0
        rows.append(
            {
                "play_date": pd,
                "selected_park_code": pk,
                "desired_courts_17": c17,
                "desired_courts_19": c19,
                "evening_votes_17": ev17,
                "evening_votes_19": ev19,
                "night_extra_votes_17": nt17,
                "night_extra_votes_19": nt19,
                "event_types": [e.get("event_type", "通常練習") for e in ev_list],
            }
        )
    return rows


def commit_step2_handoff(db, target_ym=None, *, today=None):
    """②から③へ渡す計画内容・バージョン・対象者を検証して保存する。"""
    ym = str(target_ym or "").strip() or default_target_ym()
    closed_res = _month_closed_response(db, ym)
    if closed_res:
        return closed_res
    state = get_step2_state(db, ym, today=today)
    validation = state["handoff_validation"]
    if not validation["can_handoff"]:
        first_msg = (validation["blockers"][0]["message"] if validation["blockers"] else "③へ渡す条件を満たしていません。")
        return {
            "ok": False,
            "message": first_msg,
            "validation": validation,
            "state": state,
        }

    plan = state["plan"]
    next_version = int(plan.get("plan_version") or 0) + 1
    now = now_jst_iso()
    active_slots = build_allocation_demand_days(db, ym)
    handoff = {
        "target_ym": ym,
        "plan_version": next_version,
        "committed_at": now,
        "step1_fingerprint": state["step1_summary"]["step1_fingerprint"],
        "evening_user_ids": state["step1_summary"]["evening_user_ids"],
        "reserved_night_user_ids": state["step1_summary"]["reserved_night_user_ids"],
        "evening_capacity": state["summary"]["evening_capacity"],
        "planned_evening_votes": state["summary"]["planned_evening_votes"],
        "slots": active_slots,
    }
    db.update_plan(
        ym,
        plan_version=next_version,
        step2_handoff_json=json.dumps(handoff, ensure_ascii=False),
    )
    return {
        "ok": True,
        "handoff": handoff,
        "state": get_step2_state(db, ym, today=today),
    }

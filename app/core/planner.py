"""月次コート予約計画・必要票数計算・制約付き自動割り振りエンジン。"""

import calendar
import datetime
import math
import re

from core.local_db import JST


TIME_SLOT_LABELS = {
    5: "17:00-19:00",
    6: "19:00-21:00",
}


def parse_play_date(value):
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    text = str(value or "").strip()
    if not text:
        return None
    m = re.match(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$", text)
    if not m:
        return None
    try:
        return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def date_to_grid_position(play_date):
    """翌月抽選カレンダー上の (week_offset, col_index) を返す。

    LotteryBrowser.expected_day_from_grid_position(week_offset, col_index, month_days)
    の厳密な逆関数:
    - 1〜28日: week_offset = (day - 1) // 7, col_index = ((day - 1) % 7) + 1
    - 29日〜月末: week_offset = 4, col_index = day - (month_days - 7)
    """
    d = parse_play_date(play_date)
    if d is None:
        raise ValueError(f"日付の形式が不正です: {play_date}")
    month_days = calendar.monthrange(d.year, d.month)[1]
    if d.day <= 28:
        return (d.day - 1) // 7, ((d.day - 1) % 7) + 1
    return 4, d.day - (month_days - 7)


def calculate_required_votes(
    other_votes,
    desired_courts,
    total_courts,
    min_votes=0,
    extra_buffer=0,
):
    desired = max(0, int(desired_courts or 0))
    minimum = max(0, int(min_votes or 0))
    buffer_votes = max(0, int(extra_buffer or 0))
    total = max(1, int(total_courts or 8))

    if desired == 0:
        return {
            "raw_votes": 0.0,
            "base_votes": 0,
            "recommended_votes": 0,
        }

    if other_votes is None:
        return {
            "raw_votes": None,
            "base_votes": minimum,
            "recommended_votes": minimum + buffer_votes,
        }

    others = max(0, int(other_votes))
    denom = total - desired
    raw = float(others) if denom <= 0 else (float(others) * float(desired)) / float(denom)
    ceil_votes = math.ceil(raw)
    base_votes = max(ceil_votes, minimum)
    return {
        "raw_votes": round(raw, 2),
        "base_votes": base_votes,
        "recommended_votes": base_votes + buffer_votes,
    }


def is_account_eligible(account, reference_date=None):
    if not int(account.get("active", 1) or 0):
        return False, "無効"
    penalty = str(account.get("penalty_status", "") or "").strip()
    if "一時停止" in penalty or penalty == "ログイン不可":
        return False, penalty
    expiry_raw = str(account.get("expiry_date", "") or "").strip()
    if expiry_raw:
        ref = reference_date or datetime.datetime.now(JST).date()
        normalized = expiry_raw.replace("年", "/").replace("月", "/").replace("日", "")
        m = re.search(r"(\d{4})[/-](\d{1,2})[/-](\d{1,2})", normalized)
        if m:
            try:
                exp_date = datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
                if exp_date < ref:
                    return False, f"期限切れ({expiry_raw})"
            except ValueError:
                pass
    return True, ""


def evaluate_plan(plan, days, parks_by_code, accounts, reference_date=None):
    extra_buffer = int(plan.get("extra_votes_buffer", 0) or 0)
    reserve_count = max(0, int(plan.get("night_reserve_accounts", 0) or 0))
    target_limit = max(0, int(plan.get("target_vote_limit", 250) or 250))

    sarue = parks_by_code.get("sarue", {"total_courts": 8, "name": "猿江"})
    hikari = parks_by_code.get("hikari", {"total_courts": 8, "name": "光"})

    eligible_accounts = []
    ineligible_accounts = []
    for acc in accounts:
        ok, reason = is_account_eligible(acc, reference_date=reference_date)
        if ok:
            eligible_accounts.append(acc)
        else:
            ineligible_accounts.append({"user_id": acc["user_id"], "reason": reason})

    flagged_reserve = sum(1 for a in eligible_accounts if int(a.get("reserve_for_night", 0) or 0))
    effective_reserved = min(len(eligible_accounts), max(reserve_count, flagged_reserve))
    total_capacity = len(eligible_accounts) * 2
    evening_capacity = max(0, (len(eligible_accounts) - effective_reserved) * 2)
    night_reserved_capacity = effective_reserved * 2

    evaluated_days = []
    planned_evening_total = 0
    planned_night_extra_total = 0

    for day in days:
        c17 = int(day.get("desired_courts_17", 0) or 0)
        c19 = int(day.get("desired_courts_19", 0) or 0)
        m17 = int(day.get("min_votes_17", 0) or 0)
        m19 = int(day.get("min_votes_19", 0) or 0)
        park_code = str(day.get("selected_park_code", "sarue") or "sarue")
        selected_park = parks_by_code.get(park_code, sarue)

        ev_sarue_17 = calculate_required_votes(day.get("evening_sarue_17"), c17, sarue["total_courts"], m17, extra_buffer)
        ev_sarue_19 = calculate_required_votes(day.get("evening_sarue_19"), c19, sarue["total_courts"], m19, extra_buffer)
        ev_hikari_17 = calculate_required_votes(day.get("evening_hikari_17"), c17, hikari["total_courts"], m17, extra_buffer)
        ev_hikari_19 = calculate_required_votes(day.get("evening_hikari_19"), c19, hikari["total_courts"], m19, extra_buffer)

        if park_code == "sarue":
            sel_ev_17 = ev_sarue_17
            sel_ev_19 = ev_sarue_19
        elif park_code == "hikari":
            sel_ev_17 = ev_hikari_17
            sel_ev_19 = ev_hikari_19
        else:
            sel_ev_17 = calculate_required_votes(None, c17, selected_park["total_courts"], m17, extra_buffer)
            sel_ev_19 = calculate_required_votes(None, c19, selected_park["total_courts"], m19, extra_buffer)

        ev_votes_17 = int(day.get("evening_votes_17", 0) or 0)
        ev_votes_19 = int(day.get("evening_votes_19", 0) or 0)
        night_ex_17 = int(day.get("night_extra_votes_17", 0) or 0)
        night_ex_19 = int(day.get("night_extra_votes_19", 0) or 0)

        planned_evening_total += ev_votes_17 + ev_votes_19
        planned_night_extra_total += night_ex_17 + night_ex_19

        def _night_slot(park_key, slot_suffix, desired_courts, min_v, total_c, ev_votes_slot):
            raw_total = day.get(f"night_{park_key}_{slot_suffix}")
            if raw_total is None:
                return {
                    "other_votes": None,
                    "required_total": None,
                    "additional_needed": None,
                    "recommended_extra": 0,
                    "negative_warning": False,
                }
            others = max(0, int(raw_total) - ev_votes_slot)
            calc = calculate_required_votes(others, desired_courts, total_c, min_v, extra_buffer)
            diff = calc["recommended_votes"] - ev_votes_slot
            return {
                "other_votes": others,
                "required_total": calc["recommended_votes"],
                "additional_needed": diff,
                "recommended_extra": max(0, diff),
                "negative_warning": diff < 0,
            }

        nt_sarue_17 = _night_slot("sarue", "17", c17, m17, sarue["total_courts"], ev_votes_17)
        nt_sarue_19 = _night_slot("sarue", "19", c19, m19, sarue["total_courts"], ev_votes_19)
        nt_hikari_17 = _night_slot("hikari", "17", c17, m17, hikari["total_courts"], ev_votes_17)
        nt_hikari_19 = _night_slot("hikari", "19", c19, m19, hikari["total_courts"], ev_votes_19)

        if park_code == "sarue":
            sel_nt_17, sel_nt_19 = nt_sarue_17, nt_sarue_19
        elif park_code == "hikari":
            sel_nt_17, sel_nt_19 = nt_hikari_17, nt_hikari_19
        else:
            sel_nt_17 = _night_slot(park_code, "17", c17, m17, selected_park["total_courts"], ev_votes_17)
            sel_nt_19 = _night_slot(park_code, "19", c19, m19, selected_park["total_courts"], ev_votes_19)

        evaluated_days.append(
            {
                **day,
                "selected_park_name": selected_park.get("name", park_code),
                "evening_calc": {
                    "sarue_17": ev_sarue_17,
                    "sarue_19": ev_sarue_19,
                    "hikari_17": ev_hikari_17,
                    "hikari_19": ev_hikari_19,
                    "selected_17": sel_ev_17,
                    "selected_19": sel_ev_19,
                },
                "night_calc": {
                    "sarue_17": nt_sarue_17,
                    "sarue_19": nt_sarue_19,
                    "hikari_17": nt_hikari_17,
                    "hikari_19": nt_hikari_19,
                    "selected_17": sel_nt_17,
                    "selected_19": sel_nt_19,
                },
            }
        )

    return {
        "target_ym": plan["target_ym"],
        "eligible_accounts": len(eligible_accounts),
        "ineligible_accounts": ineligible_accounts,
        "reserved_night_accounts": effective_reserved,
        "total_capacity": total_capacity,
        "evening_capacity": evening_capacity,
        "night_reserved_capacity": night_reserved_capacity,
        "target_vote_limit": target_limit,
        "planned_evening_votes": planned_evening_total,
        "planned_night_extra_votes": planned_night_extra_total,
        "planned_total_votes": planned_evening_total + planned_night_extra_total,
        "remaining_evening_capacity": evening_capacity - planned_evening_total,
        "remaining_total_capacity": total_capacity - (planned_evening_total + planned_night_extra_total),
        "days": evaluated_days,
    }


def auto_allocate_plan(
    plan,
    days,
    parks_by_code,
    accounts,
    existing_allocations,
    *,
    phase="evening",
    reference_date=None,
):
    """制約（1名義2票まで・同一名義同時間帯重複禁止・夜温存）を満たして割り振りを生成する。"""
    if phase not in {"evening", "night"}:
        raise ValueError(f"不正なフェーズです: {phase}")

    eligible = []
    for acc in accounts:
        ok, _ = is_account_eligible(acc, reference_date=reference_date)
        if ok:
            eligible.append(acc)

    eligible_ids = {acc["user_id"] for acc in eligible}
    reserve_count = max(0, int(plan.get("night_reserve_accounts", 0) or 0))

    # 保持すべき固定割り振りの抽出
    preserved = []
    for alloc in existing_allocations:
        if alloc["user_id"] not in eligible_ids:
            continue
        is_locked = bool(int(alloc.get("locked", 0) or 0))
        alloc_phase = str(alloc.get("phase", "evening"))
        if phase == "evening":
            if alloc_phase == "evening" and is_locked:
                preserved.append(dict(alloc))
        else:
            if alloc_phase == "evening" or (alloc_phase == "night" and is_locked):
                preserved.append(dict(alloc))

    used_prefs = {}
    used_time_slots = {}
    preserved_counts = {}
    for alloc in preserved:
        uid = alloc["user_id"]
        used_prefs.setdefault(uid, set()).add(int(alloc["pref_index"]))
        used_time_slots.setdefault(uid, set()).add((alloc["play_date"], int(alloc["slot_row"])))
        key = (alloc["play_date"], int(alloc["slot_row"]), alloc["park_code"])
        if phase == "evening" or alloc.get("phase") == "night":
            preserved_counts[key] = preserved_counts.get(key, 0) + 1

    # 候補アカウント順の組み立て
    if phase == "evening":
        non_flagged = [a for a in eligible if not int(a.get("reserve_for_night", 0) or 0)]
        flagged = [a for a in eligible if int(a.get("reserve_for_night", 0) or 0)]
        ordered = non_flagged + flagged
        if reserve_count > 0 and len(ordered) > reserve_count:
            pool_accounts = ordered[:-reserve_count]
            reserved_tail_ids = {a["user_id"] for a in ordered[-reserve_count:]}
        elif reserve_count > 0:
            pool_accounts = []
            reserved_tail_ids = {a["user_id"] for a in ordered}
        else:
            pool_accounts = ordered
            reserved_tail_ids = set()
        # ロック済みが含まれていた温存アカウントは候補から外さない
        candidate_accounts = [
            a for a in ordered
            if (a["user_id"] not in reserved_tail_ids) or (a["user_id"] in used_prefs)
        ]
    else:
        flagged = [a for a in eligible if int(a.get("reserve_for_night", 0) or 0)]
        non_flagged = [a for a in eligible if not int(a.get("reserve_for_night", 0) or 0)]
        # 夜の最終調整では温存枠・未使用アカウントから優先的に割り当てる
        candidate_accounts = flagged + list(reversed(non_flagged))

    # 必要票リスト作成
    requests = []
    warnings = []
    for day in days:
        play_date = str(day["play_date"]).strip()
        park_code = str(day.get("selected_park_code", "sarue") or "sarue")
        park = parks_by_code.get(park_code)
        if not park:
            warnings.append(f"{play_date}: 公園コード {park_code} が未登録のためスキップしました。")
            continue
        if not str(park.get("iname", "")).strip():
            warnings.append(f"{play_date}: {park['name']} は施設コード(iname)が未設定のため自動割り振りできません。")
            continue

        week_offset, col_index = date_to_grid_position(play_date)
        for slot_row, field_name in ((5, "evening_votes_17" if phase == "evening" else "night_extra_votes_17"),
                                      (6, "evening_votes_19" if phase == "evening" else "night_extra_votes_19")):
            target_votes = max(0, int(day.get(field_name, 0) or 0))
            already = preserved_counts.get((play_date, slot_row, park_code), 0)
            remaining_needed = max(0, target_votes - already)
            for _ in range(remaining_needed):
                requests.append(
                    {
                        "play_date": play_date,
                        "slot_row": slot_row,
                        "park_code": park_code,
                        "bname": park["bname"],
                        "iname": park["iname"],
                        "week_offset": week_offset,
                        "col_index": col_index,
                    }
                )

    created = []
    shortages = {}
    for req in requests:
        slot_key = (req["play_date"], req["slot_row"])
        assigned = False
        for acc in candidate_accounts:
            uid = acc["user_id"]
            prefs = used_prefs.setdefault(uid, set())
            if len(prefs) >= 2:
                continue
            times = used_time_slots.setdefault(uid, set())
            if slot_key in times:
                continue
            pref_index = 1 if 1 not in prefs else 2
            prefs.add(pref_index)
            times.add(slot_key)
            created.append(
                {
                    "user_id": uid,
                    "pref_index": pref_index,
                    "phase": phase,
                    "play_date": req["play_date"],
                    "slot_row": req["slot_row"],
                    "park_code": req["park_code"],
                    "bname": req["bname"],
                    "iname": req["iname"],
                    "week_offset": req["week_offset"],
                    "col_index": req["col_index"],
                    "locked": 0,
                }
            )
            assigned = True
            break
        if not assigned:
            short_key = (req["play_date"], req["slot_row"], req["park_code"])
            shortages[short_key] = shortages.get(short_key, 0) + 1

    for (play_date, slot_row, park_code), count in sorted(shortages.items()):
        park_name = parks_by_code.get(park_code, {}).get("name", park_code)
        slot_label = TIME_SLOT_LABELS.get(slot_row, str(slot_row))
        warnings.append(
            f"{play_date} {slot_label} ({park_name}): 名義/空き枠不足により {count} 票未割り当て"
        )

    if phase == "evening":
        final_rows = [r for r in preserved if r.get("phase") == "evening"] + created
    else:
        final_rows = [r for r in preserved if r.get("phase") == "night"] + created

    return {
        "phase": phase,
        "allocations": final_rows,
        "preserved_count": len(final_rows) - len(created),
        "created_count": len(created),
        "warnings": warnings,
    }

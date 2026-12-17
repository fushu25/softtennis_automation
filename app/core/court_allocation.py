"""月次③（申込先の割り振り）最大流ソルバー・個別編集・固定競合診断・④引き渡しモジュール。"""

import datetime
import heapq
import json
import math

from core.account_management import get_monthly_step1_state
from core.court_planning import build_allocation_demand_days, format_md_weekday, get_step2_state, park_display_name
from core.local_db import default_target_ym, now_jst_tz_iso
from core.planner import TIME_SLOT_LABELS, date_to_grid_position


class _Edge:
    __slots__ = ("to", "rev", "cap", "cost")

    def __init__(self, to, rev, cap, cost):
        self.to = to
        self.rev = rev
        self.cap = cap
        self.cost = cost


def _min_cost_max_flow(num_nodes, edges_spec, source, sink):
    """純 Python の Min-Cost Max-Flow（SPFA / ポテンシャル法不要の小〜中規模厳密解）。"""
    adj = [[] for _ in range(num_nodes)]
    record_edges = []

    def add_edge(u, v, cap, cost, meta=None):
        fwd = _Edge(v, len(adj[v]), cap, cost)
        rev = _Edge(u, len(adj[u]), 0, -cost)
        adj[u].append(fwd)
        adj[v].append(rev)
        if meta is not None:
            record_edges.append((u, fwd, meta))

    for u, v, cap, cost, meta in edges_spec:
        add_edge(u, v, cap, cost, meta)

    INF = 10**15
    total_flow = 0
    while True:
        dist = [INF] * num_nodes
        parent_v = [-1] * num_nodes
        parent_e = [-1] * num_nodes
        in_queue = [False] * num_nodes
        dist[source] = 0
        # 小規模 DAG/準DAG グラフ向けに高速キュー SPFA
        queue = [source]
        in_queue[source] = True
        head = 0
        while head < len(queue):
            u = queue[head]
            head += 1
            in_queue[u] = False
            du = dist[u]
            for idx, e in enumerate(adj[u]):
                if e.cap > 0 and du + e.cost < dist[e.to]:
                    dist[e.to] = du + e.cost
                    parent_v[e.to] = u
                    parent_e[e.to] = idx
                    if not in_queue[e.to]:
                        queue.append(e.to)
                        in_queue[e.to] = True
        if parent_v[sink] == -1:
            break

        # 1単位ずつ流して単位エッジ構造 (Person->Sink の1本目/2本目) を正確に分離する
        total_flow += 1
        cur = sink
        while cur != source:
            p = parent_v[cur]
            e = adj[p][parent_e[cur]]
            e.cap -= 1
            adj[cur][e.rev].cap += 1
            cur = p

    chosen = []
    for _u, fwd, meta in record_edges:
        if fwd.cap == 0:
            chosen.append(meta)
    return total_flow, chosen


def _name_display_map(accounts):
    """同姓同名の場合に会員番号末尾4桁（衝突時は全桁）を添えるマップを返す。"""
    by_name = {}
    for acc in accounts:
        uid = str(acc["user_id"]).strip()
        nm = str(acc.get("owner_name") or "").strip() or uid
        by_name.setdefault(nm, []).append(uid)

    labels = {}
    for nm, uids in by_name.items():
        if len(uids) <= 1:
            labels[uids[0]] = nm
            continue
        suffixes = [u[-4:] for u in uids]
        use_full = len(set(suffixes)) < len(uids)
        for u in uids:
            labels[u] = f"{nm} ({u if use_full else u[-4:]})"
    return labels


def _normalize_existing_fixed(allocations, eligible_ids, protected_keys):
    """保護すべき固定済み evening 票と、既存の他フェーズ（night 等）専有状況を集計する。"""
    fixed_evening = []
    used_prefs = {}
    used_time_slots = {}
    for a in allocations:
        uid = str(a["user_id"]).strip()
        ph = str(a.get("phase") or "evening")
        pd = str(a["play_date"]).strip()
        sr = int(a["slot_row"])
        pk = str(a["park_code"]).strip()
        pi = int(a["pref_index"])
        if ph != "evening":
            used_prefs.setdefault(uid, set()).add(pi)
            used_time_slots.setdefault(uid, set()).add((pd, sr))
            continue
        is_locked = bool(int(a.get("locked", 0) or 0))
        is_protected_op = (uid, pi) in protected_keys
        if is_locked or is_protected_op:
            if uid in eligible_ids or is_protected_op:
                fixed_evening.append({**dict(a), "locked": 1 if is_locked else int(a.get("locked", 0) or 0)})
                used_prefs.setdefault(uid, set()).add(pi)
                used_time_slots.setdefault(uid, set()).add((pd, sr))
    return fixed_evening, used_prefs, used_time_slots


def solve_optimal_evening_allocation(
    demand_days,
    parks_by_code,
    evening_candidates,
    existing_allocations,
    *,
    protected_keys=None,
    ignore_lock_keys=None,
):
    """月全体で最大流＋最少人数（1人2票まとめ）・既存安定を解き、新しい evening 割り振り案を返す。"""
    protected = set(protected_keys or set())
    ignore_locks = set(ignore_lock_keys or set())
    candidate_ids = {str(a["user_id"]).strip() for a in evening_candidates}
    roster_order = {str(a["user_id"]).strip(): idx for idx, a in enumerate(evening_candidates)}

    # existing_allocations のロックを一時解除シミュレートする場合に対応
    adjusted_existing = []
    unlocked_prev_slots = set()
    for a in existing_allocations:
        item = dict(a)
        key = (str(item["user_id"]).strip(), int(item["pref_index"]))
        if str(item.get("phase") or "evening") == "evening" and key in ignore_locks:
            item["locked"] = 0
        adjusted_existing.append(item)
        if str(item.get("phase") or "evening") == "evening" and not bool(int(item.get("locked", 0) or 0)):
            unlocked_prev_slots.add((key[0], str(item["play_date"]).strip(), int(item["slot_row"]), str(item["park_code"]).strip()))

    fixed_evening, used_prefs, used_time_slots = _normalize_existing_fixed(
        adjusted_existing,
        candidate_ids,
        protected,
    )

    fixed_counts = {}
    for a in fixed_evening:
        k = (str(a["play_date"]).strip(), int(a["slot_row"]), str(a["park_code"]).strip())
        fixed_counts[k] = fixed_counts.get(k, 0) + 1

    # 需要スロット一覧
    slots = []
    warnings = []
    for day in demand_days:
        pd = str(day["play_date"]).strip()
        pk = str(day.get("selected_park_code") or "").strip()
        if not pk:
            continue
        park = parks_by_code.get(pk)
        if not park or not str(park.get("iname") or "").strip():
            warnings.append(f"{pd}: 公園 {pk} の施設コードが未設定のため割り振りできません。")
            continue
        for sr, col in ((5, "evening_votes_17"), (6, "evening_votes_19")):
            target = max(0, int(day.get(col, 0) or 0))
            already = fixed_counts.get((pd, sr, pk), 0)
            rem = max(0, target - already)
            if rem > 0:
                slots.append(
                    {
                        "play_date": pd,
                        "slot_row": sr,
                        "park_code": pk,
                        "bname": str(park["bname"]).strip(),
                        "iname": str(park["iname"]).strip(),
                        "remaining": rem,
                    }
                )

    if not slots:
        return {
            "allocations": fixed_evening,
            "warnings": warnings,
            "shortage_slots": [],
        }

    unique_dates_slots = sorted({(s["play_date"], s["slot_row"]) for s in slots})

    def _run_flow_for_pool(pool_cands):
        # 0 = source, 1 = sink
        node_id = 2
        slot_nodes = {}
        for idx in range(len(slots)):
            slot_nodes[idx] = node_id
            node_id += 1
        pt_nodes = {}
        person_nodes = {}
        for cand in pool_cands:
            uid = str(cand["user_id"]).strip()
            avail_prefs = [p for p in (1, 2) if p not in used_prefs.get(uid, set())]
            if not avail_prefs:
                continue
            person_nodes[uid] = node_id
            node_id += 1
            for pd, sr in unique_dates_slots:
                if (pd, sr) in used_time_slots.get(uid, set()):
                    continue
                pt_nodes[(uid, pd, sr)] = node_id
                node_id += 1

        edges_spec = []
        for s_idx, s in enumerate(slots):
            s_node = slot_nodes[s_idx]
            edges_spec.append((0, s_node, s["remaining"], 0, None))
            for uid in person_nodes:
                pt_node = pt_nodes.get((uid, s["play_date"], s["slot_row"]))
                if pt_node is None:
                    continue
                stab_cost = -10 if (uid, s["play_date"], s["slot_row"], s["park_code"]) in unlocked_prev_slots else 0
                edges_spec.append((s_node, pt_node, 1, stab_cost, (s_idx, uid)))

        for (uid, pd, sr), pt_node in pt_nodes.items():
            edges_spec.append((pt_node, person_nodes[uid], 1, 0, None))

        for uid, p_node in person_nodes.items():
            avail_cnt = sum(1 for p in (1, 2) if p not in used_prefs.get(uid, set()))
            u_ord = roster_order.get(uid, 0)
            edges_spec.append((p_node, 1, avail_cnt, u_ord, None))

        return _min_cost_max_flow(node_id, edges_spec, 0, 1)

    max_flow, chosen_pairs = _run_flow_for_pool(evening_candidates)

    # 2. 最大票数 (max_flow) を落とさずに外せる追加要員を後ろから間引き、1人2票まとめ（最少人数）を厳密達成する
    if max_flow > 0:
        minimal_pool = list(evening_candidates)
        # 既に固定票を持つ人・既存割当がある人を残し、後ろの候補から試す
        cand_ids_rev = [
            str(c["user_id"]).strip()
            for c in reversed(evening_candidates)
            if not used_prefs.get(str(c["user_id"]).strip())
        ]
        for drop_uid in cand_ids_rev:
            trial = [c for c in minimal_pool if str(c["user_id"]).strip() != drop_uid]
            t_flow, t_pairs = _run_flow_for_pool(trial)
            if t_flow == max_flow:
                minimal_pool = trial
                chosen_pairs = t_pairs

    # chosen_pairs -> user ごとのソート済みリクエストを希望番号 (第1 -> 第2) へ割り当て
    by_user_picks = {}
    for s_idx, uid in chosen_pairs:
        s = slots[s_idx]
        by_user_picks.setdefault(uid, []).append(s)

    new_allocs = list(fixed_evening)
    for uid, picks in by_user_picks.items():
        picks.sort(key=lambda x: (x["play_date"], int(x["slot_row"]), x["park_code"]))
        free_prefs = [p for p in (1, 2) if p not in used_prefs.get(uid, set())]
        for s_item, pref_idx in zip(picks, free_prefs):
            w_off, c_idx = date_to_grid_position(s_item["play_date"])
            new_allocs.append(
                {
                    "user_id": uid,
                    "pref_index": pref_idx,
                    "phase": "evening",
                    "play_date": s_item["play_date"],
                    "slot_row": int(s_item["slot_row"]),
                    "park_code": s_item["park_code"],
                    "bname": s_item["bname"],
                    "iname": s_item["iname"],
                    "week_offset": w_off,
                    "col_index": c_idx,
                    "locked": 0,
                }
            )

    new_allocs.sort(key=lambda a: (a["play_date"], int(a["slot_row"]), a["park_code"], roster_order.get(a["user_id"], 9999), int(a["pref_index"])))
    return {
        "allocations": new_allocs,
        "warnings": warnings,
    }


def _protected_keys_for_plan(db, plan_id):
    """④・⑤で既に送信完了 / 一覧一致 / 結果不明となっている evening 票は勝手に動かさない。"""
    ops = db.list_workflow_ops(plan_id, phase="evening")
    protected = set()
    unknown_keys = set()
    matched_keys = set()
    for op in ops:
        st = str(op.get("status") or "")
        key = (str(op["user_id"]).strip(), int(op["pref_index"]))
        if st in {"completed_screen", "matched", "mismatch", "sending"}:
            protected.add(key)
            matched_keys.add(key)
        elif st == "unknown":
            protected.add(key)
            unknown_keys.add(key)
    return protected, matched_keys, unknown_keys


def diagnose_locked_conflicts(
    demand_days,
    parks_by_code,
    evening_candidates,
    allocations,
    *,
    protected_keys=None,
):
    """固定済み票のせいで不足が出ている場合、1件解除して解決できる候補だけを示す（自動解除しない）。"""
    protected = set(protected_keys or set())
    target_total = sum(max(0, int(d.get("evening_votes_17") or 0)) + max(0, int(d.get("evening_votes_19") or 0)) for d in demand_days)
    evening_allocs = [a for a in allocations if str(a.get("phase") or "evening") == "evening"]
    current_total = len(evening_allocs)
    if current_total >= target_total:
        return []

    candidates = []
    locked_evening = [
        a for a in evening_allocs
        if bool(int(a.get("locked", 0) or 0)) and (str(a["user_id"]).strip(), int(a["pref_index"])) not in protected
    ]
    for a in locked_evening:
        key = (str(a["user_id"]).strip(), int(a["pref_index"]))
        sim = solve_optimal_evening_allocation(
            demand_days,
            parks_by_code,
            evening_candidates,
            allocations,
            protected_keys=protected,
            ignore_lock_keys={key},
        )
        if len(sim["allocations"]) >= target_total or len(sim["allocations"]) > current_total:
            candidates.append(
                {
                    "user_id": key[0],
                    "pref_index": key[1],
                    "play_date": a["play_date"],
                    "slot_row": int(a["slot_row"]),
                    "park_code": a["park_code"],
                    "resolved_total": len(sim["allocations"]),
                    "target_total": target_total,
                    "resolves_fully": len(sim["allocations"]) >= target_total,
                }
            )
    candidates.sort(key=lambda c: (0 if c["resolves_fully"] else 1, -c["resolved_total"], c["play_date"], c["user_id"], c["pref_index"]))
    return candidates


def get_step3_state(db, target_ym=None, *, auto_init=True, today=None):
    ym = str(target_ym or "").strip() or default_target_ym()
    plan = db.get_or_create_plan(ym)
    step1 = get_monthly_step1_state(db, ym, today=today)
    step2 = get_step2_state(db, ym, today=today)
    parks_raw = db.list_parks()
    parks_by_code = {p["code"]: p for p in parks_raw}
    accounts = db.list_accounts()
    acc_by_id = {a["user_id"]: a for a in accounts}
    name_map = _name_display_map(accounts)

    s1_rows = step1.get("rows") or []
    evening_candidates = [
        {**acc_by_id.get(r["user_id"], {}), **r}
        for r in s1_rows
        if r.get("check_state") == "available" and not int(r.get("reserve_for_night", 0) or 0)
    ]
    reserved_night_accounts = [
        {
            "user_id": r["user_id"],
            "owner_name": r.get("owner_name") or r["user_id"],
            "display_name": name_map.get(r["user_id"], r.get("owner_name") or r["user_id"]),
        }
        for r in s1_rows
        if r.get("check_state") == "available" and int(r.get("reserve_for_night", 0) or 0)
    ]
    evening_candidate_ids = {c["user_id"] for c in evening_candidates}
    evening_order = {c["user_id"]: idx for idx, c in enumerate(evening_candidates)}

    demand_days = build_allocation_demand_days(db, ym)
    demand_total = sum(max(0, int(d.get("evening_votes_17") or 0)) + max(0, int(d.get("evening_votes_19") or 0)) for d in demand_days)

    protected_keys, matched_keys, unknown_keys = _protected_keys_for_plan(db, plan["id"])
    all_allocs = db.list_allocations(plan["id"])
    evening_allocs = [a for a in all_allocs if str(a.get("phase") or "evening") == "evening"]
    night_allocs = [a for a in all_allocs if str(a.get("phase") or "evening") == "night"]
    month_closed_at = str(plan.get("month_closed_at") or "").strip()
    month_closed = bool(month_closed_at)

    # 初回のみ: evening 下書きがまだ 0 件かつ ② の計画が存在するとき自動作成する
    if auto_init and not month_closed and not evening_allocs and demand_total > 0 and evening_candidates:
        solved = solve_optimal_evening_allocation(
            demand_days,
            parks_by_code,
            evening_candidates,
            all_allocs,
            protected_keys=protected_keys,
        )
        if solved["allocations"]:
            db.replace_evening_allocations_transactional(plan["id"], solved["allocations"])
            all_allocs = db.list_allocations(plan["id"])
            evening_allocs = [a for a in all_allocs if str(a.get("phase") or "evening") == "evening"]

    # スロット一覧構築（計画にある枠 + 変更/削除で残った孤立割り振り）
    planned_map = {}
    for d in demand_days:
        pd = d["play_date"]
        pk = d.get("selected_park_code", "")
        if not pk:
            continue
        for sr, col in ((5, "evening_votes_17"), (6, "evening_votes_19")):
            tgt = max(0, int(d.get(col, 0) or 0))
            if tgt > 0:
                planned_map[(pd, sr, pk)] = tgt

    assigned_by_slot = {}
    for a in evening_allocs:
        k = (a["play_date"], int(a["slot_row"]), a["park_code"])
        assigned_by_slot.setdefault(k, []).append(a)

    all_slot_keys = sorted(set(planned_map.keys()) | set(assigned_by_slot.keys()))
    slot_rows = []
    shortage_total = 0
    surplus_total = 0
    orphaned_slot_count = 0

    for pd, sr, pk in all_slot_keys:
        target = planned_map.get((pd, sr, pk), 0)
        tickets = assigned_by_slot.get((pd, sr, pk), [])
        tickets.sort(key=lambda x: (evening_order.get(x["user_id"], 9999), int(x["pref_index"])))
        assigned_count = len(tickets)
        diff = assigned_count - target
        is_orphaned = target == 0 and assigned_count > 0
        if is_orphaned:
            orphaned_slot_count += 1
        if diff < 0:
            shortage_total += abs(diff)
        elif diff > 0:
            surplus_total += diff

        dmeta = format_md_weekday(pd)
        p_obj = parks_by_code.get(pk, {"code": pk, "name": pk})
        enriched_tickets = []
        for t in tickets:
            uid = t["user_id"]
            pi = int(t["pref_index"])
            enriched_tickets.append(
                {
                    **t,
                    "display_name": name_map.get(uid, acc_by_id.get(uid, {}).get("owner_name") or uid),
                    "is_locked": bool(int(t.get("locked", 0) or 0)),
                    "is_protected": (uid, pi) in protected_keys,
                    "is_matched": (uid, pi) in matched_keys,
                    "is_unknown": (uid, pi) in unknown_keys,
                    "is_eligible_evening": uid in evening_candidate_ids,
                }
            )

        slot_rows.append(
            {
                "play_date": pd,
                "date_label": dmeta["full_label"],
                "slot_row": sr,
                "slot_label": "17〜19時" if sr == 5 else "19〜21時",
                "park_code": pk,
                "park_name": park_display_name(p_obj),
                "target": target,
                "assigned": assigned_count,
                "diff": diff,
                "is_orphaned": is_orphaned,
                "tickets": enriched_tickets,
            }
        )

    # アカウント別一覧（夕方対象者＋もし対象外なのに割り振られた人がいれば別途明記）
    ev_by_user = {}
    for a in evening_allocs:
        ev_by_user.setdefault(a["user_id"], {})[int(a["pref_index"])] = a

    account_rows = []
    assigned_people_count = 0
    unused_people_count = 0
    all_acc_ids_to_show = [c["user_id"] for c in evening_candidates]
    for uid in ev_by_user:
        if uid not in evening_candidate_ids:
            all_acc_ids_to_show.append(uid)

    for uid in all_acc_ids_to_show:
        u_allocs = ev_by_user.get(uid, {})
        has_any = bool(u_allocs)
        is_ev_cand = uid in evening_candidate_ids
        if is_ev_cand:
            if has_any:
                assigned_people_count += 1
            else:
                unused_people_count += 1

        def _fmt_pref(pref_i):
            t = u_allocs.get(pref_i)
            if not t:
                return None
            dm = format_md_weekday(t["play_date"])
            p_obj = parks_by_code.get(t["park_code"], {"code": t["park_code"], "name": t["park_code"]})
            return {
                **t,
                "date_label": dm["full_label"],
                "slot_label": "17〜19時" if int(t["slot_row"]) == 5 else "19〜21時",
                "park_name": park_display_name(p_obj),
                "is_locked": bool(int(t.get("locked", 0) or 0)),
                "is_protected": (uid, pref_i) in protected_keys,
            }

        account_rows.append(
            {
                "user_id": uid,
                "owner_name": acc_by_id.get(uid, {}).get("owner_name") or uid,
                "display_name": name_map.get(uid, acc_by_id.get(uid, {}).get("owner_name") or uid),
                "is_eligible_evening": is_ev_cand,
                "pref1": _fmt_pref(1),
                "pref2": _fmt_pref(2),
                "ticket_count": len(u_allocs),
            }
        )

    # 制約違反・固定競合診断
    constraint_issues = []
    ineligible_evening_users = []
    duplicate_slot_issues = []
    pref2_only_issues = []
    slot_conflicts = {}
    for a in evening_allocs + night_allocs:
        uid = a["user_id"]
        slot_conflicts.setdefault((uid, a["play_date"], int(a["slot_row"])), []).append(a)
        if str(a.get("phase") or "evening") == "evening" and uid not in evening_candidate_ids:
            u_label = name_map.get(uid, uid)
            constraint_issues.append(f"{u_label}: 現在の①対象者（夕方）に含まれていません。")
            ineligible_evening_users.append(u_label)
    for (uid, pd, sr), grp in slot_conflicts.items():
        if len(grp) > 1:
            dup_msg = f"{name_map.get(uid, uid)}: {format_md_weekday(pd)['full_label']} {'17〜19時' if sr==5 else '19〜21時'} に重複割り振りがあります。"
            constraint_issues.append(dup_msg)
            duplicate_slot_issues.append(dup_msg)
    for uid, prefs in ev_by_user.items():
        if 2 in prefs and 1 not in prefs and (uid, 1) not in protected_keys:
            p2_msg = f"{name_map.get(uid, uid)}: 第1希望が空のまま第2希望だけが割り振られています。"
            constraint_issues.append(p2_msg)
            pref2_only_issues.append(p2_msg)

    ineligible_evening_users = list(dict.fromkeys(ineligible_evening_users))
    duplicate_slot_issues = list(dict.fromkeys(duplicate_slot_issues))
    pref2_only_issues = list(dict.fromkeys(pref2_only_issues))

    conflict_candidates = []
    if shortage_total > 0:
        conflict_candidates = diagnose_locked_conflicts(
            demand_days,
            parks_by_code,
            evening_candidates,
            all_allocs,
            protected_keys=protected_keys,
        )

    # ④引き渡し可否チェック
    blockers = []
    blocker_groups = []
    is_step1_zero_provisional = bool(step1["stage"] != "ready_for_step2" and len(evening_candidates) == 0)
    if step1["stage"] != "ready_for_step2":
        msg = "① 有効アカウント確認で全員確認・夜の温存分決定が完了していません。"
        blockers.append(msg)
        blocker_groups.append({
            "code": "step1_incomplete",
            "message": msg,
            "count": 1,
            "derived": False,
            "details": [],
        })
    s2_blockers = [b for b in step2["handoff_validation"]["blockers"] if b["type"] not in {"step1_incomplete", "step1_zero", "step1_reserve"}]
    for b in s2_blockers:
        blockers.append(b["message"])
    slot_confs = [b for b in s2_blockers if b.get("type") == "slot_conflict"]
    month_defs = [b for b in s2_blockers if b.get("type") == "month_deficit"]
    other_s2 = [b for b in s2_blockers if b.get("type") not in {"slot_conflict", "month_deficit"}]
    for b in other_s2:
        blocker_groups.append({
            "code": b.get("type", "step2"),
            "message": b["message"],
            "count": 1,
            "derived": False,
            "details": [],
        })
    for b in month_defs:
        blocker_groups.append({
            "code": "month_deficit",
            "message": b["message"],
            "count": 1,
            "derived": is_step1_zero_provisional,
            "details": [],
        })
    if slot_confs:
        blocker_groups.append({
            "code": "slot_conflict",
            "message": slot_confs[0]["message"] if len(slot_confs) == 1 else f"同時刻の人数上限を超えている枠が {len(slot_confs)}件 あります（② 計画で調整が必要です）。",
            "count": len(slot_confs),
            "derived": is_step1_zero_provisional,
            "details": [b["message"] for b in slot_confs],
        })
    if demand_total == 0:
        msg = "② で確定した夕方の計画票が1票以上ありません。"
        blockers.append(msg)
        blocker_groups.append({
            "code": "no_demand",
            "message": msg,
            "count": 1,
            "derived": False,
            "details": [],
        })
    if shortage_total > 0 or surplus_total > 0 or orphaned_slot_count > 0:
        msg = "日時・公園ごとの割当と計画票に過不足または無効な枠が残っています。"
        blockers.append(msg)
        blocker_groups.append({
            "code": "slot_mismatch",
            "message": msg,
            "count": 1,
            "derived": False,
            "details": [],
        })
    if constraint_issues:
        blockers.extend(list(dict.fromkeys(constraint_issues)))
    if ineligible_evening_users:
        blocker_groups.append({
            "code": "ineligible_evening_users",
            "message": (
                f"{ineligible_evening_users[0]}: 現在の①対象者（夕方）に含まれていません。"
                if len(ineligible_evening_users) == 1
                else f"現在の①対象者（夕方）に含まれていない名義の割り振りが {len(ineligible_evening_users)}人分 あります。"
            ),
            "count": len(ineligible_evening_users),
            "derived": is_step1_zero_provisional,
            "details": ineligible_evening_users,
        })
    if duplicate_slot_issues:
        blocker_groups.append({
            "code": "duplicate_slot",
            "message": (
                duplicate_slot_issues[0]
                if len(duplicate_slot_issues) == 1
                else f"同じ日時への重複割り振りが {len(duplicate_slot_issues)}件 あります。"
            ),
            "count": len(duplicate_slot_issues),
            "derived": False,
            "details": duplicate_slot_issues,
        })
    if pref2_only_issues:
        blocker_groups.append({
            "code": "pref2_without_pref1",
            "message": (
                pref2_only_issues[0]
                if len(pref2_only_issues) == 1
                else f"第1希望が空のまま第2希望だけが割り振られている名義が {len(pref2_only_issues)}人 あります。"
            ),
            "count": len(pref2_only_issues),
            "derived": False,
            "details": pref2_only_issues,
        })
    if unknown_keys:
        msg = "送信結果不明の票が残っているため、先に⑤で申込一覧を再照合してください。"
        blockers.append(msg)
        blocker_groups.append({
            "code": "unknown_ops",
            "message": msg,
            "count": 1,
            "derived": False,
            "details": [],
        })

    locked_count = sum(1 for a in evening_allocs if bool(int(a.get("locked", 0) or 0)))
    delta_votes = demand_total - len(evening_allocs)
    needs_recalc_action = bool(
        len(evening_allocs) > 0
        and (shortage_total > 0 or surplus_total > 0 or orphaned_slot_count > 0 or bool(ineligible_evening_users))
    )
    if needs_recalc_action:
        if delta_votes > 0:
            recalc_msg = f"計画が {delta_votes}票 増えました（目標 {demand_total}票 / 割当 {len(evening_allocs)}票）。再計算で変更を確認してください。"
        elif delta_votes < 0:
            recalc_msg = f"計画が {abs(delta_votes)}票 減りました（目標 {demand_total}票 / 割当 {len(evening_allocs)}票）。再計算で変更を確認してください。"
        else:
            recalc_msg = f"計画の枠または対象名義が変わりました（目標 {demand_total}票 / 割当 {len(evening_allocs)}票）。再計算で変更を確認してください。"
    else:
        recalc_msg = ""
    handoff_raw = {}
    try:
        handoff_raw = json.loads(plan.get("step3_handoff_json") or "{}")
    except Exception:
        handoff_raw = {}

    return {
        "target_ym": ym,
        "plan": plan,
        "month_closed": month_closed,
        "month_closed_at": month_closed_at,
        "step1_summary": step2["step1_summary"],
        "step2_plan_version": int(plan.get("plan_version") or 1),
        "demand_total": demand_total,
        "assigned_total": len(evening_allocs),
        "shortage_total": shortage_total,
        "surplus_total": surplus_total,
        "locked_count": locked_count,
        "assigned_people_count": assigned_people_count,
        "unused_people_count": unused_people_count,
        "slot_rows": slot_rows,
        "account_rows": account_rows,
        "reserved_night_accounts": reserved_night_accounts,
        "locked_conflicts": conflict_candidates,
        "constraint_issues": list(dict.fromkeys(constraint_issues)),
        "recalc_guidance": {
            "needs_recalc_action": needs_recalc_action,
            "delta_votes": delta_votes,
            "demand_total": demand_total,
            "assigned_total": len(evening_allocs),
            "locked_count": locked_count,
            "message": recalc_msg,
        },
        "handoff_validation": {
            "can_handoff": len(blockers) == 0,
            "blockers": blockers,
            "blocker_groups": blocker_groups,
            "step1_incomplete_zero_capacity": is_step1_zero_provisional,
            "committed_version": int(plan.get("alloc_version") or 0),
            "last_handoff": handoff_raw or None,
        },
    }


def get_ticket_edit_options(db, target_ym, *, user_id=None, pref_index=None, play_date=None, slot_row=None, park_code=None):
    """選択したチケットの移動先（空き枠・空き人）および交換候補を制約違反なしで列挙する。"""
    st = get_step3_state(db, target_ym, auto_init=False)
    ym = st["target_ym"]
    plan = db.get_or_create_plan(ym)
    all_allocs = db.list_allocations(plan["id"])
    evening_allocs = [a for a in all_allocs if str(a.get("phase") or "evening") == "evening"]
    night_allocs = [a for a in all_allocs if str(a.get("phase") or "evening") == "night"]
    protected_keys, _, _ = _protected_keys_for_plan(db, plan["id"])

    by_user_times = {}
    by_user_prefs = {}
    for a in evening_allocs + night_allocs:
        by_user_times.setdefault(a["user_id"], set()).add((a["play_date"], int(a["slot_row"])))
        by_user_prefs.setdefault(a["user_id"], set()).add(int(a["pref_index"]))

    # 空き枠不足に対して割り振れる人を探す場合 (assign)
    if user_id is None and play_date and slot_row is not None and park_code:
        pd = str(play_date).strip()
        sr = int(slot_row)
        assignable = []
        for acc in st["account_rows"]:
            if not acc["is_eligible_evening"]:
                continue
            uid = acc["user_id"]
            if (pd, sr) in by_user_times.get(uid, set()):
                continue
            avail_prefs = [p for p in (1, 2) if p not in by_user_prefs.get(uid, set())]
            if not avail_prefs:
                continue
            assignable.append(
                {
                    "user_id": uid,
                    "display_name": acc["display_name"],
                    "next_pref": avail_prefs[0],
                    "current_tickets": acc["ticket_count"],
                }
            )
        return {"ok": True, "mode": "assign", "candidates": assignable}

    # 既存チケットの移動・交換オプション
    uid = str(user_id).strip()
    pi = int(pref_index)
    target = next((a for a in evening_allocs if a["user_id"] == uid and int(a["pref_index"]) == pi), None)
    if not target:
        return {"ok": False, "message": "対象の割り振りが見つかりません。"}

    t_pd = target["play_date"]
    t_sr = int(target["slot_row"])
    t_pk = target["park_code"]

    empty_slot_targets = []
    for s in st["slot_rows"]:
        if s["play_date"] == t_pd and int(s["slot_row"]) == t_sr and s["park_code"] == t_pk:
            continue
        if (s["play_date"], int(s["slot_row"])) in by_user_times.get(uid, set()):
            continue
        empty_slot_targets.append(
            {
                "play_date": s["play_date"],
                "slot_row": int(s["slot_row"]),
                "park_code": s["park_code"],
                "label": f"{s['date_label']} {s['slot_label']} {s['park_name']} ({s['assigned']}/{s['target']}票)",
                "has_shortage": s["diff"] < 0,
            }
        )

    other_people_targets = []
    for acc in st["account_rows"]:
        if not acc["is_eligible_evening"] or acc["user_id"] == uid:
            continue
        ouid = acc["user_id"]
        if (t_pd, t_sr) in by_user_times.get(ouid, set()):
            continue
        avail_prefs = [p for p in (1, 2) if p not in by_user_prefs.get(ouid, set())]
        if avail_prefs:
            other_people_targets.append(
                {
                    "user_id": ouid,
                    "display_name": acc["display_name"],
                    "next_pref": avail_prefs[0],
                    "current_tickets": acc["ticket_count"],
                }
            )

    swap_targets = []
    for other in evening_allocs:
        ouid = other["user_id"]
        opi = int(other["pref_index"])
        if ouid == uid:
            continue
        if bool(int(other.get("locked", 0) or 0)) or (ouid, opi) in protected_keys:
            continue
        if other["play_date"] == t_pd and int(other["slot_row"]) == t_sr and other["park_code"] == t_pk:
            continue
        # 互いに相手の (play_date, slot_row) と重複しないこと（別の時間帯へ出す元は解放される）
        u_times_without = {
            (a["play_date"], int(a["slot_row"]))
            for a in (evening_allocs + night_allocs)
            if a["user_id"] == uid and not (str(a.get("phase") or "evening") == "evening" and int(a["pref_index"]) == pi)
        }
        o_times_without = {
            (a["play_date"], int(a["slot_row"]))
            for a in (evening_allocs + night_allocs)
            if a["user_id"] == ouid and not (str(a.get("phase") or "evening") == "evening" and int(a["pref_index"]) == opi)
        }
        if (other["play_date"], int(other["slot_row"])) in u_times_without:
            continue
        if (t_pd, t_sr) in o_times_without:
            continue
        dm = format_md_weekday(other["play_date"])
        swap_targets.append(
            {
                "user_id": ouid,
                "pref_index": opi,
                "display_name": st["account_rows"] and next((x["display_name"] for x in st["account_rows"] if x["user_id"] == ouid), ouid),
                "label": f"{next((x['display_name'] for x in st['account_rows'] if x['user_id'] == ouid), ouid)} 第{opi} ({dm['full_label']} {'17〜19時' if int(other['slot_row'])==5 else '19〜21時'})",
            }
        )

    return {
        "ok": True,
        "mode": "edit",
        "target": {
            "user_id": uid,
            "pref_index": pi,
            "is_locked": bool(int(target.get("locked", 0) or 0)),
            "is_protected": (uid, pi) in protected_keys,
        },
        "empty_slot_targets": empty_slot_targets,
        "other_people_targets": other_people_targets,
        "swap_targets": swap_targets,
    }


def mutate_step3_allocation(db, target_ym, payload):
    """単一操作（assign / move_slot / move_person / swap / remove / toggle_lock）を原子的に検証・保存する。"""
    ym = str(target_ym or "").strip() or default_target_ym()
    data = dict(payload or {})
    op = str(data.get("op") or "").strip()
    plan = db.get_or_create_plan(ym)
    if str(plan.get("month_closed_at") or "").strip():
        return {"ok": False, "month_closed": True, "message": f"{ym} は月次締め完了済みのため割り振りを変更できません。"}
    step1 = get_monthly_step1_state(db, ym)
    evening_ids = {
        r["user_id"]
        for r in (step1.get("rows") or [])
        if r.get("check_state") == "available" and not int(r.get("reserve_for_night", 0) or 0)
    }
    parks_by_code = db.get_parks_by_code()
    protected_keys, _, _ = _protected_keys_for_plan(db, plan["id"])

    all_allocs = [dict(a) for a in db.list_allocations(plan["id"])]
    evening_allocs = [a for a in all_allocs if str(a.get("phase") or "evening") == "evening"]
    night_allocs = [a for a in all_allocs if str(a.get("phase") or "evening") == "night"]

    def _find(uid, pi):
        return next((a for a in evening_allocs if a["user_id"] == uid and int(a["pref_index"]) == int(pi)), None)

    def _validate_and_commit(next_evening):
        # 全制約（同日時重複・2票以内・夕方候補・park iname・希望順序）を確認してから保存
        times = {}
        counts = {}
        prefs_by_u = {}
        for a in next_evening + night_allocs:
            u = str(a["user_id"]).strip()
            p = int(a["pref_index"])
            if p not in (1, 2):
                raise ValueError("希望番号が不正です。")
            tk = (u, a["play_date"], int(a["slot_row"]))
            if tk in times:
                raise ValueError(f"同一名義 ({u}) に同じ日時の重複割り振りはできません。")
            times[tk] = True
            counts[u] = counts.get(u, 0) + 1
            if counts[u] > 2:
                raise ValueError(f"同一名義 ({u}) は月内2票までです。")
            if str(a.get("phase") or "evening") == "evening":
                if u not in evening_ids and (u, p) not in protected_keys:
                    raise ValueError(f"会員 {u} は現在の夕方対象者に含まれていません。")
                prefs_by_u.setdefault(u, set()).add(p)
        for u, pset in prefs_by_u.items():
            if 2 in pset and 1 not in pset and (u, 1) not in protected_keys:
                raise ValueError("第1希望が空のまま第2希望だけを割り振ることはできません。")
        db.replace_evening_allocations_transactional(plan["id"], next_evening)

    try:
        return _execute_mutation(op, data, _find, _validate_and_commit, evening_allocs, night_allocs, parks_by_code, protected_keys, ym, db)
    except ValueError as exc:
        return {"ok": False, "message": str(exc)}


def _execute_mutation(op, data, _find, _validate_and_commit, evening_allocs, night_allocs, parks_by_code, protected_keys, ym, db):

    if op == "toggle_lock":
        uid = str(data.get("user_id") or "").strip()
        pi = int(data.get("pref_index") or 1)
        target = _find(uid, pi)
        if not target:
            return {"ok": False, "message": "対象の割り振りが見つかりません。"}
        target["locked"] = 1 if bool(data.get("locked")) else 0
        _validate_and_commit(evening_allocs)
        return {"ok": True, "state": get_step3_state(db, ym, auto_init=False)}

    if op == "remove":
        uid = str(data.get("user_id") or "").strip()
        pi = int(data.get("pref_index") or 1)
        target = _find(uid, pi)
        if not target:
            return {"ok": False, "message": "対象の割り振りが見つかりません。"}
        if bool(int(target.get("locked", 0) or 0)) or (uid, pi) in protected_keys:
            return {"ok": False, "message": "固定中または送信済みの票は外せません。先に固定を解除してください。"}
        remaining = [a for a in evening_allocs if not (a["user_id"] == uid and int(a["pref_index"]) == pi)]
        # もし第1希望を外し第2希望が未保護・未固定で残るなら、第2希望を第1希望に詰める（固定中は詰めない）
        rem_u = [a for a in remaining if a["user_id"] == uid]
        if len(rem_u) == 1 and int(rem_u[0]["pref_index"]) == 2:
            if not bool(int(rem_u[0].get("locked", 0) or 0)) and (uid, 2) not in protected_keys:
                rem_u[0]["pref_index"] = 1
            else:
                return {"ok": False, "message": "第2希望が固定されているため第1希望だけを外せません。"}
        _validate_and_commit(remaining)
        return {"ok": True, "state": get_step3_state(db, ym, auto_init=False)}

    if op == "assign":
        uid = str(data.get("user_id") or "").strip()
        pd = str(data.get("play_date") or "").strip()
        sr = int(data.get("slot_row") or 5)
        pk = str(data.get("park_code") or "").strip()
        park = parks_by_code.get(pk)
        if not park or not str(park.get("iname") or "").strip():
            return {"ok": False, "message": "指定された公園は施設コードが未設定です。"}
        used_p = {int(a["pref_index"]) for a in evening_allocs + night_allocs if a["user_id"] == uid}
        avail = [p for p in (1, 2) if p not in used_p]
        if not avail:
            return {"ok": False, "message": f"会員 {uid} には空き希望枠がありません。"}
        w_off, c_idx = date_to_grid_position(pd)
        evening_allocs.append(
            {
                "user_id": uid,
                "pref_index": avail[0],
                "phase": "evening",
                "play_date": pd,
                "slot_row": sr,
                "park_code": pk,
                "bname": str(park["bname"]).strip(),
                "iname": str(park["iname"]).strip(),
                "week_offset": w_off,
                "col_index": c_idx,
                "locked": 0,
            }
        )
        _validate_and_commit(evening_allocs)
        return {"ok": True, "state": get_step3_state(db, ym, auto_init=False)}

    if op == "move_slot":
        uid = str(data.get("user_id") or "").strip()
        pi = int(data.get("pref_index") or 1)
        pd = str(data.get("play_date") or "").strip()
        sr = int(data.get("slot_row") or 5)
        pk = str(data.get("park_code") or "").strip()
        target = _find(uid, pi)
        if not target:
            return {"ok": False, "message": "対象の割り振りが見つかりません。"}
        if bool(int(target.get("locked", 0) or 0)) or (uid, pi) in protected_keys:
            return {"ok": False, "message": "固定中または送信済みの票は移動できません。先に固定を解除してください。"}
        park = parks_by_code.get(pk)
        if not park or not str(park.get("iname") or "").strip():
            return {"ok": False, "message": "指定された公園は施設コードが未設定です。"}
        w_off, c_idx = date_to_grid_position(pd)
        target["play_date"] = pd
        target["slot_row"] = sr
        target["park_code"] = pk
        target["bname"] = str(park["bname"]).strip()
        target["iname"] = str(park["iname"]).strip()
        target["week_offset"] = w_off
        target["col_index"] = c_idx
        target["locked"] = 0  # 手で変えただけでは固定しない
        _validate_and_commit(evening_allocs)
        return {"ok": True, "state": get_step3_state(db, ym, auto_init=False)}

    if op == "move_person":
        uid = str(data.get("user_id") or "").strip()
        pi = int(data.get("pref_index") or 1)
        new_uid = str(data.get("to_user_id") or "").strip()
        target = _find(uid, pi)
        if not target:
            return {"ok": False, "message": "対象の割り振りが見つかりません。"}
        if bool(int(target.get("locked", 0) or 0)) or (uid, pi) in protected_keys:
            return {"ok": False, "message": "固定中または送信済みの票は変更できません。"}
        used_p = {int(a["pref_index"]) for a in evening_allocs + night_allocs if a["user_id"] == new_uid}
        avail = [p for p in (1, 2) if p not in used_p]
        if not avail:
            return {"ok": False, "message": f"変更先の会員 {new_uid} には空き希望枠がありません。"}
        # 元ユーザーから外した後に第2だけ残る場合の保護
        if pi == 1:
            u2 = _find(uid, 2)
            if u2 and (bool(int(u2.get("locked", 0) or 0)) or (uid, 2) in protected_keys):
                return {"ok": False, "message": "元の会員の第2希望が固定されているため第1希望を移せません。"}
            if u2:
                u2["pref_index"] = 1
        target["user_id"] = new_uid
        target["pref_index"] = avail[0]
        target["locked"] = 0
        _validate_and_commit(evening_allocs)
        return {"ok": True, "state": get_step3_state(db, ym, auto_init=False)}

    if op == "swap":
        uid1 = str(data.get("user_id") or "").strip()
        pi1 = int(data.get("pref_index") or 1)
        uid2 = str(data.get("other_user_id") or "").strip()
        pi2 = int(data.get("other_pref_index") or 1)
        t1 = _find(uid1, pi1)
        t2 = _find(uid2, pi2)
        if not t1 or not t2:
            return {"ok": False, "message": "交換対象の割り振りが見つかりません。"}
        if bool(int(t1.get("locked", 0) or 0)) or (uid1, pi1) in protected_keys:
            return {"ok": False, "message": "固定中または送信済みの票は交換できません。"}
        if bool(int(t2.get("locked", 0) or 0)) or (uid2, pi2) in protected_keys:
            return {"ok": False, "message": "相手の票が固定中または送信済みのため交換できません。"}
        for fld in ("play_date", "slot_row", "park_code", "bname", "iname", "week_offset", "col_index"):
            t1[fld], t2[fld] = t2[fld], t1[fld]
        t1["locked"] = 0
        t2["locked"] = 0
        _validate_and_commit(evening_allocs)
        return {"ok": True, "state": get_step3_state(db, ym, auto_init=False)}

    return {"ok": False, "message": f"未対応の操作です: {op}"}


def _compute_recalculation(db, target_ym, *, unlock_keys=None, today=None):
    ym = str(target_ym or "").strip() or default_target_ym()
    plan = db.get_or_create_plan(ym)
    step1 = get_monthly_step1_state(db, ym, today=today)
    parks_by_code = db.get_parks_by_code()
    accounts = db.list_accounts()
    name_map = _name_display_map(accounts)
    acc_by_id = {a["user_id"]: a for a in accounts}
    evening_candidates = [
        {**acc_by_id.get(r["user_id"], {}), **r}
        for r in (step1.get("rows") or [])
        if r.get("check_state") == "available" and not int(r.get("reserve_for_night", 0) or 0)
    ]
    demand_days = build_allocation_demand_days(db, ym)
    all_allocs = db.list_allocations(plan["id"])
    old_evening = [a for a in all_allocs if str(a.get("phase") or "evening") == "evening"]
    protected_keys, _, _ = _protected_keys_for_plan(db, plan["id"])

    solved = solve_optimal_evening_allocation(
        demand_days,
        parks_by_code,
        evening_candidates,
        all_allocs,
        protected_keys=protected_keys,
        ignore_lock_keys=unlock_keys,
    )
    new_evening = solved["allocations"]

    def _slot_txt(item):
        if not item:
            return "未使用"
        dm = format_md_weekday(item["play_date"])
        p_obj = parks_by_code.get(item["park_code"], {"code": item["park_code"], "name": item["park_code"]})
        return f"{dm['full_label']} {'17〜19時' if int(item['slot_row'])==5 else '19〜21時'} {park_display_name(p_obj)}"

    old_map = {(a["user_id"], int(a["pref_index"])): a for a in old_evening}
    new_map = {(a["user_id"], int(a["pref_index"])): a for a in new_evening}
    all_keys = sorted(set(old_map.keys()) | set(new_map.keys()))

    diffs = []
    for uid, pi in all_keys:
        o = old_map.get((uid, pi))
        n = new_map.get((uid, pi))
        o_sig = (o["play_date"], int(o["slot_row"]), o["park_code"]) if o else None
        n_sig = (n["play_date"], int(n["slot_row"]), n["park_code"]) if n else None
        if o_sig == n_sig:
            continue
        diffs.append(
            {
                "user_id": uid,
                "display_name": name_map.get(uid, uid),
                "pref_index": pi,
                "before_label": _slot_txt(o),
                "after_label": _slot_txt(n),
            }
        )

    demand_total = sum(max(0, int(d.get("evening_votes_17") or 0)) + max(0, int(d.get("evening_votes_19") or 0)) for d in demand_days)
    kept_locked = sum(1 for a in new_evening if bool(int(a.get("locked", 0) or 0)))

    return {
        "ok": True,
        "target_ym": ym,
        "plan": plan,
        "demand_total": demand_total,
        "new_assigned_total": len(new_evening),
        "kept_locked_count": kept_locked,
        "diffs": diffs,
        "has_changes": len(diffs) > 0,
        "new_allocations": new_evening,
        "warnings": solved.get("warnings", []),
    }


def preview_step3_recalculation(db, target_ym=None, *, unlock_keys=None, today=None):
    res = _compute_recalculation(db, target_ym, unlock_keys=unlock_keys, today=today)
    res_public = {k: v for k, v in res.items() if k != "new_allocations"}
    return res_public


def apply_step3_recalculation(db, target_ym=None, *, unlock_keys=None, today=None):
    ym = str(target_ym or "").strip() or default_target_ym()
    plan = db.get_or_create_plan(ym)
    if str(plan.get("month_closed_at") or "").strip():
        return {"ok": False, "month_closed": True, "message": f"{ym} は月次締め完了済みのため再計算を反映できません。"}
    res = _compute_recalculation(db, target_ym, unlock_keys=unlock_keys, today=today)
    db.replace_evening_allocations_transactional(res["plan"]["id"], res["new_allocations"])
    return {
        "ok": True,
        "diffs": res["diffs"],
        "state": get_step3_state(db, res["target_ym"], auto_init=False, today=today),
    }


def commit_step3_handoff(db, target_ym=None, *, today=None):
    """③の確認済み案を改訂不能な版として保存し、未送信の夕方操作だけを④用に準備する。"""
    ym = str(target_ym or "").strip() or default_target_ym()
    plan_check = db.get_or_create_plan(ym)
    if str(plan_check.get("month_closed_at") or "").strip():
        return {"ok": False, "month_closed": True, "message": f"{ym} は月次締め完了済みのため変更できません。"}
    st = get_step3_state(db, ym, auto_init=False, today=today)
    val = st["handoff_validation"]
    if not val["can_handoff"]:
        return {
            "ok": False,
            "message": val["blockers"][0] if val["blockers"] else "④へ渡せない条件があります。",
            "validation": val,
            "state": st,
        }

    plan = st["plan"]
    next_alloc_ver = int(plan.get("alloc_version") or 0) + 1
    all_allocs = db.list_allocations(plan["id"])
    evening_allocs = [a for a in all_allocs if str(a.get("phase") or "evening") == "evening"]
    demand_days = build_allocation_demand_days(db, ym)

    alloc_records = [
        {
            "user_id": a["user_id"],
            "pref_index": int(a["pref_index"]),
            "play_date": a["play_date"],
            "slot_row": int(a["slot_row"]),
            "park_code": a["park_code"],
            "bname": a["bname"],
            "iname": a["iname"],
            "week_offset": int(a["week_offset"]),
            "col_index": int(a["col_index"]),
            "locked": int(bool(int(a.get("locked", 0) or 0))),
        }
        for a in evening_allocs
    ]

    ver_row = db.create_allocation_version(
        plan["id"],
        next_alloc_ver,
        step1_fingerprint=st["step1_summary"]["step1_fingerprint"],
        plan_version=st["step2_plan_version"],
        evening_user_ids=st["step1_summary"]["evening_user_ids"],
        reserved_night_user_ids=st["step1_summary"]["reserved_night_user_ids"],
        slots=demand_days,
        allocations=alloc_records,
        status="committed",
    )

    handoff_meta = {
        "target_ym": ym,
        "alloc_version": next_alloc_ver,
        "plan_version": st["step2_plan_version"],
        "step1_fingerprint": st["step1_summary"]["step1_fingerprint"],
        "evening_user_ids": st["step1_summary"]["evening_user_ids"],
        "reserved_night_user_ids": st["step1_summary"]["reserved_night_user_ids"],
        "committed_at": ver_row["created_at"],
        "ticket_count": len(alloc_records),
    }
    db.update_plan(
        ym,
        alloc_version=next_alloc_ver,
        step3_handoff_json=json.dumps(handoff_meta, ensure_ascii=False),
    )

    # 既存の④/⑤結果 (matched / applied / completed_screen / unknown / sending) を守りつつ、未着手・停止分の旧版を置換する
    existing_ops = db.list_workflow_ops(plan["id"], phase="evening")
    protected_statuses = {"matched", "applied", "completed_screen", "unknown", "sending"}
    by_user_pref_protected = {}
    by_slot_protected = {}
    for op in existing_ops:
        if op.get("status") in protected_statuses:
            by_user_pref_protected[(op["user_id"], int(op["pref_index"]))] = op
            by_slot_protected[(op["user_id"], op["play_date"], int(op["slot_row"]), op["park_code"])] = op
    seen_op_uids = set()

    for rec in alloc_records:
        uid = rec["user_id"]
        pi = int(rec["pref_index"])
        cur_op = by_user_pref_protected.get((uid, pi)) or by_slot_protected.get(
            (uid, rec["play_date"], int(rec["slot_row"]), rec["park_code"])
        )
        if cur_op:
            # 送信中・送信済み・照合済み・不明は保護し、同じ票を重複発行しない
            seen_op_uids.add(cur_op["op_uid"])
            continue
        op_uid = f"ev:{ym}:v{next_alloc_ver}:{uid}:p{pi}"
        seen_op_uids.add(op_uid)
        db.upsert_workflow_op(
            op_uid,
            plan["id"],
            ym,
            phase="evening",
            alloc_version=next_alloc_ver,
            user_id=uid,
            pref_index=pi,
            play_date=rec["play_date"],
            slot_row=rec["slot_row"],
            park_code=rec["park_code"],
            bname=rec["bname"],
            iname=rec["iname"],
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
        "excluded",
        "skipped",
    ]
    for old_op in existing_ops:
        if old_op["op_uid"] not in seen_op_uids and old_op["status"] in supersede_from:
            db.transition_workflow_op_status(
                old_op["op_uid"],
                supersede_from,
                "superseded",
            )

    return {
        "ok": True,
        "handoff": handoff_meta,
        "state": get_step3_state(db, ym, auto_init=False, today=today),
    }

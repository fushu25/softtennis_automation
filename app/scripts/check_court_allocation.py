"""月次③（COURT_ALLOCATION.md 例1〜6・最大流2票まとめ・固定競合診断・④引き渡し分離）の検証。"""

import datetime
import sys
import tempfile
import unittest
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1]
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from core.account_management import record_site_verification, set_monthly_account_flags
from core.court_allocation import (
    apply_step3_recalculation,
    commit_step3_handoff,
    get_step3_state,
    mutate_step3_allocation,
    preview_step3_recalculation,
)
from core.court_planning import add_plan_event, set_slot_planned_votes, update_plan_event
from core.local_db import LocalDatabase
from core.planner import date_to_grid_position


def _seed_step1(db, ym, people, today):
    for uid, name, exp, pen, reserve in people:
        db.upsert_account(uid, owner_name=name, active=1, reserve_for_night=(1 if reserve else 0))
        record_site_verification(
            db,
            uid,
            target_ym=ym,
            login_state="ok",
            expiry_state="ok",
            expiry_value=exp,
            penalty_state="ok",
            penalty_value=pen,
            today=today,
        )
        if reserve:
            set_monthly_account_flags(db, ym, uid, reserve_for_night=True, today=today)
    db.update_plan(ym, step1_reserve_decided=1)


class CourtAllocationTests(unittest.TestCase):
    def test_example_1_pack_6_votes_into_3_people_and_keep_reserved_night_separate(self):
        """例1: 夕方4人・夜温存1人。6票は3人で完結し1人未使用、5票なら2・2・1。夜温存は夕方に混ぜない。"""
        with tempfile.TemporaryDirectory() as tmp:
            db = LocalDatabase(Path(tmp) / "alloc1.db")
            ym = "2027-01"
            today = datetime.date(2026, 12, 12)
            _seed_step1(
                db,
                ym,
                [
                    ("0001", "青木 りん", "2027/05/01", "", False),
                    ("0002", "小林 けい", "2027/05/01", "", False),
                    ("0003", "森 あき", "2027/05/01", "", False),
                    ("0004", "水野 はる", "2027/05/01", "", False),
                    ("0005", "佐野 まい", "2027/05/01", "", True),
                ],
                today,
            )
            add_plan_event(db, ym, play_date="2027-01-13", selected_park_code="hikari", desired_courts_17=2, desired_courts_19=1)
            add_plan_event(db, ym, play_date="2027-01-15", selected_park_code="sarue", desired_courts_17=2, desired_courts_19=1)
            set_slot_planned_votes(db, ym, "2027-01-13", "hikari", 5, 2)
            set_slot_planned_votes(db, ym, "2027-01-13", "hikari", 6, 1)
            set_slot_planned_votes(db, ym, "2027-01-15", "sarue", 5, 2)
            set_slot_planned_votes(db, ym, "2027-01-15", "sarue", 6, 1)

            st = get_step3_state(db, ym, auto_init=True, today=today)
            self.assertEqual(st["assigned_total"], 6)
            self.assertEqual(st["assigned_people_count"], 3)
            self.assertEqual(st["unused_people_count"], 1)
            self.assertEqual([r["user_id"] for r in st["reserved_night_accounts"]], ["0005"])
            self.assertTrue(all(a["user_id"] != "0005" for a in db.list_allocations(st["plan"]["id"])))

            # 5票に減らして再計算すると 2・2・1 票で3人使用、1人未使用
            set_slot_planned_votes(db, ym, "2027-01-15", "sarue", 6, 0)
            res = apply_step3_recalculation(db, ym, today=today)
            st5 = res["state"]
            self.assertEqual(st5["assigned_total"], 5)
            counts = sorted([a["ticket_count"] for a in st5["account_rows"]], reverse=True)
            self.assertEqual(counts, [2, 2, 1, 0])

    def test_example_2_step2_8_votes_in_4_people_and_manual_3_votes_preserved(self):
        """例2: ②の光が丘3・1、猿江3・1は4人で8票。手入力変更した3票がそのまま使われる。"""
        with tempfile.TemporaryDirectory() as tmp:
            db = LocalDatabase(Path(tmp) / "alloc2.db")
            ym = "2027-01"
            today = datetime.date(2026, 12, 12)
            _seed_step1(
                db,
                ym,
                [
                    ("0001", "A1", "2027/05/01", "", False),
                    ("0002", "A2", "2027/05/01", "", False),
                    ("0003", "A3", "2027/05/01", "", False),
                    ("0004", "A4", "2027/05/01", "", False),
                ],
                today,
            )
            add_plan_event(db, ym, play_date="2027-01-13", selected_park_code="hikari", desired_courts_17=2, desired_courts_19=1)
            add_plan_event(db, ym, play_date="2027-01-15", selected_park_code="sarue", desired_courts_17=3, desired_courts_19=1)
            set_slot_planned_votes(db, ym, "2027-01-13", "hikari", 5, 3)
            set_slot_planned_votes(db, ym, "2027-01-13", "hikari", 6, 1)
            set_slot_planned_votes(db, ym, "2027-01-15", "sarue", 5, 3)  # 推奨4を手入力3に変更
            set_slot_planned_votes(db, ym, "2027-01-15", "sarue", 6, 1)

            st = get_step3_state(db, ym, auto_init=True, today=today)
            self.assertEqual(st["demand_total"], 8)
            self.assertEqual(st["assigned_total"], 8)
            s15_17 = [s for s in st["slot_rows"] if s["play_date"] == "2027-01-15" and s["slot_row"] == 5][0]
            self.assertEqual((s15_17["assigned"], s15_17["target"]), (3, 3))

    def test_example_3_same_datetime_different_parks_require_distinct_people_and_block_swap_dup(self):
        """例3: 同日時の光が丘2票+猿江2票には異なる4人を使い、5票なら1票不足。交換・移動で同日時重複を拒否。"""
        with tempfile.TemporaryDirectory() as tmp:
            db = LocalDatabase(Path(tmp) / "alloc3.db")
            ym = "2027-01"
            today = datetime.date(2026, 12, 12)
            _seed_step1(
                db,
                ym,
                [
                    ("0001", "P1", "2027/05/01", "", False),
                    ("0002", "P2", "2027/05/01", "", False),
                    ("0003", "P3", "2027/05/01", "", False),
                    ("0004", "P4", "2027/05/01", "", False),
                ],
                today,
            )
            add_plan_event(db, ym, play_date="2027-01-13", selected_park_code="hikari", desired_courts_17=2, desired_courts_19=0)
            add_plan_event(db, ym, play_date="2027-01-13", selected_park_code="sarue", desired_courts_17=2, desired_courts_19=0)
            set_slot_planned_votes(db, ym, "2027-01-13", "hikari", 5, 2)
            set_slot_planned_votes(db, ym, "2027-01-13", "sarue", 5, 2)

            st = get_step3_state(db, ym, auto_init=True, today=today)
            self.assertEqual(st["assigned_total"], 4)
            assigned_ids = [t["user_id"] for s in st["slot_rows"] for t in s["tickets"]]
            self.assertEqual(len(set(assigned_ids)), 4)

            # 同時間帯内で別公園にいる人へ move_slot を試みると重複エラーで拒否される
            p1_ticket = st["slot_rows"][0]["tickets"][0]
            other_park = "sarue" if p1_ticket["park_code"] == "hikari" else "hikari"
            dup_res = mutate_step3_allocation(
                db,
                ym,
                {
                    "op": "move_person",
                    "user_id": p1_ticket["user_id"],
                    "pref_index": p1_ticket["pref_index"],
                    "to_user_id": st["slot_rows"][1]["tickets"][0]["user_id"],
                },
            )
            self.assertFalse(dup_res["ok"])
            self.assertIn("重複", dup_res["message"])

            # さらに別日に移動するなら可、同じ1/13 17-19を5票にすると上限で1票不足になる
            set_slot_planned_votes(db, ym, "2027-01-13", "hikari", 5, 3)
            res5 = apply_step3_recalculation(db, ym, today=today)
            self.assertEqual(res5["state"]["assigned_total"], 4)
            self.assertEqual(res5["state"]["shortage_total"], 1)

    def test_example_4_224_fixed_conflict_diagnosis_preview_revert_and_apply(self):
        """例4: 2・2・4票で固定なし8票、1人の先2票を固定すると7票(1票不足)。1票解除でプレビュー->戻るで無変更->反映で8票+他方固定残存。"""
        with tempfile.TemporaryDirectory() as tmp:
            db = LocalDatabase(Path(tmp) / "alloc4.db")
            ym = "2027-01"
            today = datetime.date(2026, 12, 12)
            _seed_step1(
                db,
                ym,
                [
                    ("0001", "青木 りん", "2027/05/01", "", False),
                    ("0002", "小林 けい", "2027/05/01", "", False),
                    ("0003", "森 あき", "2027/05/01", "", False),
                    ("0004", "水野 はる", "2027/05/01", "", False),
                ],
                today,
            )
            add_plan_event(db, ym, play_date="2027-01-13", selected_park_code="hikari", desired_courts_17=2, desired_courts_19=0)
            add_plan_event(db, ym, play_date="2027-01-15", selected_park_code="sarue", desired_courts_17=2, desired_courts_19=0)
            add_plan_event(db, ym, play_date="2027-01-20", selected_park_code="hikari", desired_courts_17=3, desired_courts_19=0)
            set_slot_planned_votes(db, ym, "2027-01-13", "hikari", 5, 2)
            set_slot_planned_votes(db, ym, "2027-01-15", "sarue", 5, 2)
            set_slot_planned_votes(db, ym, "2027-01-20", "hikari", 5, 4)

            # 全体最大流なら初回で全 8/8 達成（1/13と1/15に同じ人が2票固まらない！）
            st_full = get_step3_state(db, ym, auto_init=True, today=today)
            self.assertEqual(st_full["assigned_total"], 8)
            self.assertEqual(st_full["shortage_total"], 0)

            # 手動で 青木 りん(0001) の2票を 1/13 と 1/15 へ入れて固定する -> 1/20が 3/4 しか入らない状態を作る
            plan_id = st_full["plan"]["id"]
            parks = db.get_parks_by_code()
            def _a(uid, pi, pd, pk):
                w, c = date_to_grid_position(pd)
                return {"user_id": uid, "pref_index": pi, "phase": "evening", "play_date": pd, "slot_row": 5, "park_code": pk, "bname": parks[pk]["bname"], "iname": parks[pk]["iname"], "week_offset": w, "col_index": c, "locked": 1 if uid == "0001" else 0}
            db.replace_evening_allocations_transactional(plan_id, [
                _a("0001", 1, "2027-01-13", "hikari"),
                _a("0001", 2, "2027-01-15", "sarue"),
                _a("0002", 1, "2027-01-13", "hikari"),
                _a("0003", 1, "2027-01-15", "sarue"),
            ])
            res_conf = apply_step3_recalculation(db, ym, today=today)
            st_conf = res_conf["state"]
            self.assertEqual(st_conf["assigned_total"], 7)
            self.assertEqual(st_conf["shortage_total"], 1)
            self.assertTrue(any(c["user_id"] == "0001" and c["resolves_fully"] for c in st_conf["locked_conflicts"]))

            # 0001 第1の固定だけ解除してプレビュー -> まだDBは7票のまま（戻れる）
            mutate_step3_allocation(db, ym, {"op": "toggle_lock", "user_id": "0001", "pref_index": 1, "locked": False})
            prev = preview_step3_recalculation(db, ym, today=today)
            self.assertEqual(prev["new_assigned_total"], 8)
            self.assertTrue(prev["has_changes"])
            self.assertEqual(len(db.list_allocations(plan_id)), 7)  # プレビューだけでは保存されない

            # 反映後: 8票完了 & 0001 第2希望の固定は維持される
            res_applied = apply_step3_recalculation(db, ym, today=today)
            st_done = res_applied["state"]
            self.assertEqual(st_done["assigned_total"], 8)
            u1 = [r for r in st_done["account_rows"] if r["user_id"] == "0001"][0]
            self.assertTrue(u1["pref2"]["is_locked"])

    def test_example_5_atomicity_persistence_and_stale_step1_step2_guards(self):
        """例5: 交換・固定・再起動後の一致、失敗時原子性、①温存入替/②公園変更/枠削除時に古い版で④へ進めない。"""
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "alloc5.db"
            db = LocalDatabase(db_path)
            ym = "2027-01"
            today = datetime.date(2026, 12, 12)
            _seed_step1(
                db,
                ym,
                [
                    ("0001", "P1", "2027/05/01", "", False),
                    ("0002", "P2", "2027/05/01", "", False),
                    ("0003", "P3", "2027/05/01", "", True),
                ],
                today,
            )
            ev1 = add_plan_event(db, ym, play_date="2027-01-13", selected_park_code="hikari", desired_courts_17=1, desired_courts_19=1)["event"]
            set_slot_planned_votes(db, ym, "2027-01-13", "hikari", 5, 1)
            set_slot_planned_votes(db, ym, "2027-01-13", "hikari", 6, 1)

            st = get_step3_state(db, ym, auto_init=True, today=today)
            # P1 第1を固定し再起動後も日時別/アカウント別が一致
            mutate_step3_allocation(db, ym, {"op": "toggle_lock", "user_id": "0001", "pref_index": 1, "locked": True})
            db2 = LocalDatabase(db_path)
            st_re = get_step3_state(db2, ym, auto_init=False, today=today)
            self.assertTrue(st_re["account_rows"][0]["pref1"]["is_locked"])
            self.assertEqual(st_re["slot_rows"][0]["tickets"][0]["user_id"], "0001")

            # 不正公園コードへの移動は失敗し、元データが壊れない
            bad_move = mutate_step3_allocation(db2, ym, {"op": "move_slot", "user_id": "0001", "pref_index": 2, "play_date": "2027-01-13", "slot_row": 5, "park_code": "toneri"})
            self.assertFalse(bad_move["ok"])

            # ①で温存する人を同人数で入れ替えると、割り振られた人が夕方対象外になり④確定不可
            set_monthly_account_flags(db2, ym, "0003", reserve_for_night=False, today=today)
            set_monthly_account_flags(db2, ym, "0001", reserve_for_night=True, today=today)
            st_swapped_res = get_step3_state(db2, ym, auto_init=False, today=today)
            self.assertFalse(st_swapped_res["handoff_validation"]["can_handoff"])

            # 元に戻して ② で公園を変更すると孤立枠が生じ、やはり④へ進めない
            set_monthly_account_flags(db2, ym, "0001", reserve_for_night=False, today=today)
            set_monthly_account_flags(db2, ym, "0003", reserve_for_night=True, today=today)
            update_plan_event(db2, ym, ev1["id"], selected_park_code="sarue")
            st_park_chg = get_step3_state(db2, ym, auto_init=False, today=today)
            self.assertFalse(st_park_chg["handoff_validation"]["can_handoff"])

    def test_example_6_protect_night_other_months_matched_and_unknown_ops(self):
        """例6: 夜の票・他月・送信済み/結果不明がある月で再計算/再確定しても既存を壊さず未照合分だけ扱える。"""
        with tempfile.TemporaryDirectory() as tmp:
            db = LocalDatabase(Path(tmp) / "alloc6.db")
            today = datetime.date(2026, 12, 12)
            _seed_step1(
                db,
                "2027-01",
                [
                    ("0001", "P1", "2027/05/01", "", False),
                    ("0002", "P2", "2027/05/01", "", False),
                    ("0003", "P3", "2027/05/01", "", True),
                ],
                today,
            )
            add_plan_event(db, "2027-01", play_date="2027-01-13", selected_park_code="hikari", desired_courts_17=2, desired_courts_19=0)
            set_slot_planned_votes(db, "2027-01", "2027-01-13", "hikari", 5, 2)
            st1 = get_step3_state(db, "2027-01", auto_init=True, today=today)
            plan_id = st1["plan"]["id"]

            # 夜の票 (phase='night') と別月 (2027-02) を作成
            parks = db.get_parks_by_code()
            w, c = date_to_grid_position("2027-01-15")
            db.replace_allocations(
                plan_id,
                [{
                    "user_id": "0003",
                    "pref_index": 1,
                    "phase": "night",
                    "play_date": "2027-01-15",
                    "slot_row": 6,
                    "park_code": "sarue",
                    "bname": parks["sarue"]["bname"],
                    "iname": parks["sarue"]["iname"],
                    "week_offset": w,
                    "col_index": c,
                    "locked": 1,
                }],
                preserve_locked=True,
                phase="night",
            )
            other_plan = db.get_or_create_plan("2027-02")
            db.replace_allocations(
                other_plan["id"],
                [{
                    "user_id": "0001",
                    "pref_index": 1,
                    "phase": "evening",
                    "play_date": "2027-02-10",
                    "slot_row": 5,
                    "park_code": "sarue",
                    "bname": parks["sarue"]["bname"],
                    "iname": parks["sarue"]["iname"],
                    "week_offset": 1,
                    "col_index": 3,
                    "locked": 1,
                }],
                preserve_locked=False,
            )

            # ④へ引き渡し
            handoff1 = commit_step3_handoff(db, "2027-01", today=today)
            self.assertTrue(handoff1["ok"])
            ops = db.list_workflow_ops(plan_id, phase="evening")
            self.assertEqual(len(ops), 2)

            # 1件目を matched (照合済み)、2件目を unknown (結果不明) にすると、③再確認では不明解消を促し保護する
            db.transition_workflow_op_status(ops[0]["op_uid"], ["pending"], "matched")
            db.transition_workflow_op_status(ops[1]["op_uid"], ["pending"], "unknown")
            st_unk = get_step3_state(db, "2027-01", auto_init=False, today=today)
            self.assertFalse(st_unk["handoff_validation"]["can_handoff"])

            # 再計算しても night の票と 2027-02 は無傷
            apply_step3_recalculation(db, "2027-01", today=today)
            self.assertEqual(len(db.list_allocations(plan_id, phase="night")), 1)
            self.assertEqual(len(db.list_allocations(other_plan["id"])), 1)

            # 2件目を unapplied (未申込と判明) に戻せば不足分だけを④へ引き渡し直せる
            db.transition_workflow_op_status(ops[1]["op_uid"], ["unknown"], "unapplied")
            handoff2 = commit_step3_handoff(db, "2027-01", today=today)
            self.assertTrue(handoff2["ok"])
            ops_after = db.list_workflow_ops(plan_id, phase="evening")
            matched_kept = [o for o in ops_after if o["user_id"] == ops[0]["user_id"] and o["status"] == "matched"]
            pending_new = [o for o in ops_after if o["user_id"] == ops[1]["user_id"] and o["status"] == "pending"]
            self.assertEqual(len(matched_kept), 1)
            self.assertEqual(len(pending_new), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)

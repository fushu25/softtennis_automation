"""月次②（COURT_PLANNING.md の例1〜6・非破壊移行・③引継ぎ保護）のオフライン検証。"""

import datetime
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

APP_DIR = Path(__file__).resolve().parents[1]
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from core.account_management import record_site_verification, set_monthly_account_flags
from core.court_planning import (
    add_plan_event,
    build_allocation_demand_days,
    bulk_add_wed_fri_events,
    commit_step2_handoff,
    delete_plan_event,
    fill_empty_recommended_votes,
    get_step2_state,
    save_park_counts_for_month,
    set_slot_planned_votes,
    update_plan_event,
)
from core.local_db import LocalDatabase
from core.planner import auto_allocate_plan, date_to_grid_position
from core.storage import LocalCountsStorageClient


def _seed_step1_accounts(db, ym, items, today):
    for uid, name, state_kind, exp, pen, reserve in items:
        db.upsert_account(uid, owner_name=name, active=1, reserve_for_night=(1 if reserve else 0))
        if state_kind == "available":
            record_site_verification(
                db,
                uid,
                target_ym=ym,
                login_state="ok",
                expiry_state="ok",
                expiry_value=exp,
                penalty_state="ok",
                penalty_value="",
                today=today,
            )
            if reserve:
                set_monthly_account_flags(db, ym, uid, reserve_for_night=True, today=today)
        elif state_kind == "suspended":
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
        elif state_kind == "expired":
            record_site_verification(
                db,
                uid,
                target_ym=ym,
                login_state="ok",
                expiry_state="ok",
                expiry_value=exp,
                penalty_state="ok",
                penalty_value="",
                today=today,
            )


class CourtPlanningTests(unittest.TestCase):
    def test_example_1_wed_fri_bulk_exclude_and_idempotent(self):
        """例1: 2027年1月の水・金9日のうち1/1を外して8日追加、面数変更後に再実行しても重複・上書きなし。"""
        with tempfile.TemporaryDirectory() as tmp:
            db = LocalDatabase(Path(tmp) / "ex1.db")
            ym = "2027-01"
            st = get_step2_state(db, ym)
            wed_fri = st["wed_fri_dates"]
            self.assertEqual(len(wed_fri), 9)
            selected = [d["date"] for d in wed_fri if d["date"] != "2027-01-01"]
            self.assertEqual(len(selected), 8)

            res1 = bulk_add_wed_fri_events(
                db,
                ym,
                selected_dates=selected,
                desired_courts_17=2,
                desired_courts_19=1,
            )
            self.assertEqual(res1["added"], 8)
            st2 = get_step2_state(db, ym)
            self.assertEqual(len(st2["events"]), 8)
            self.assertTrue(all(e["play_date"] != "2027-01-01" for e in st2["events"]))
            self.assertEqual(st2["events"][0]["desired_courts_17"], 2)

            # 1件編集後に同じ選択で再実行しても重複せず上書きもしない
            update_plan_event(db, ym, st2["events"][0]["id"], desired_courts_17=4, selected_park_code="sarue")
            res2 = bulk_add_wed_fri_events(
                db,
                ym,
                selected_dates=selected,
                desired_courts_17=3,
                desired_courts_19=1,
            )
            self.assertEqual(res2["added"], 0)
            st3 = get_step2_state(db, ym)
            self.assertEqual(len(st3["events"]), 8)
            self.assertEqual(st3["events"][0]["desired_courts_17"], 4)
            self.assertEqual(st3["events"][0]["selected_park_code"], "sarue")

    def test_example_2_all_weekdays_same_day_different_parks_and_merge(self):
        """例2: 月〜日の各曜日追加、1/13に光が丘と猿江を独立管理、片方変更/削除でも他方不変、同公園合算確認、舎人接続。"""
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "ex2.db"
            db = LocalDatabase(db_path)
            ym = "2027-01"
            # 月〜日を各1日登録（2027/01/04月〜01/10日）
            for day_num in range(4, 11):
                iso = f"2027-01-{day_num:02d}"
                r = add_plan_event(db, ym, play_date=iso, selected_park_code="sarue")
                self.assertTrue(r["ok"])
            self.assertEqual(len(get_step2_state(db, ym)["events"]), 7)

            # 1/13 に光が丘と猿江の通常練習を別々に作成
            r_h = add_plan_event(db, ym, play_date="2027-01-13", selected_park_code="hikari", desired_courts_17=2, desired_courts_19=1)
            r_s = add_plan_event(db, ym, play_date="2027-01-13", selected_park_code="sarue", desired_courts_17=2, desired_courts_19=0)
            self.assertTrue(r_h["ok"] and r_s["ok"])
            ev_h = r_h["event"]
            ev_s = r_s["event"]

            set_slot_planned_votes(db, ym, "2027-01-13", "hikari", 5, 3)
            set_slot_planned_votes(db, ym, "2027-01-13", "sarue", 5, 4)

            # 再起動後も両方残る
            db2 = LocalDatabase(db_path)
            st_reloaded = get_step2_state(db2, ym)
            ev13 = [e for e in st_reloaded["events"] if e["play_date"] == "2027-01-13"]
            self.assertEqual({e["selected_park_code"] for e in ev13}, {"hikari", "sarue"})

            # 猿江側を練習試合に変えても光が丘の手入力3票は不変
            update_plan_event(db2, ym, ev_s["id"], event_type="練習試合")
            st_after_type = get_step2_state(db2, ym)
            ev_h_cur = [e for e in st_after_type["events"] if e["id"] == ev_h["id"]][0]
            self.assertEqual(ev_h_cur["slots"]["5"]["planned_votes"], 3)

            # 同日・同じ公園（光が丘）へまとめる場合は確認フラグ要求後に1回だけ計算
            merge_ask = update_plan_event(db2, ym, ev_s["id"], selected_park_code="hikari", confirm_merge=False)
            self.assertFalse(merge_ask["ok"])
            self.assertTrue(merge_ask["requires_merge_confirm"])

            save_park_counts_for_month(
                db2,
                ym,
                "evening",
                [{"play_date": "2027-01-13", "park_code": "hikari", "slot_row": 5, "total_count": 8, "fetch_status": "ok"}],
            )
            merge_ok = update_plan_event(db2, ym, ev_s["id"], selected_park_code="hikari", confirm_merge=True)
            self.assertTrue(merge_ok["ok"])
            st_merged = get_step2_state(db2, ym)
            ev_h_merged = [e for e in st_merged["events"] if e["id"] == ev_h["id"]][0]
            # 2面+2面=4面、他団体8 -> 8*4/(8-4)=8票を1回だけ計算
            self.assertTrue(ev_h_merged["is_merged"])
            self.assertEqual(ev_h_merged["slots"]["5"]["effective_desired_courts"], 4)
            self.assertEqual(ev_h_merged["slots"]["5"]["selected_comparison"]["recommended_votes"], 8)

            # 片方削除しても他方の手入力は保持される（通常へ別公園テストも含む）
            delete_plan_event(db2, ym, ev_s["id"])
            st_after_del = get_step2_state(db2, ym)
            ev_h_remain = [e for e in st_after_del["events"] if e["id"] == ev_h["id"]][0]
            self.assertFalse(ev_h_remain["is_merged"])
            self.assertEqual(ev_h_remain["slots"]["5"]["planned_votes"], 3)

            # 舎人は未確認のままでは③確定不可、iname設定後は手入力で接続可能
            r_t = add_plan_event(db2, ym, play_date="2027-01-16", selected_park_code="toneri", desired_courts_17=2, desired_courts_19=0)
            self.assertTrue(r_t["ok"])
            set_slot_planned_votes(db2, ym, "2027-01-16", "toneri", 5, 2)
            st_toneri = get_step2_state(db2, ym)
            blocker_types = {b["type"] for b in st_toneri["handoff_validation"]["blockers"]}
            self.assertIn("unverified_facility", blocker_types)

            # 模擬設定で舎人施設コードを接続
            db2.upsert_park("toneri", "舎人", "1301140", iname="11400099", total_courts=8, counts_enabled=0)
            st_toneri_ok = get_step2_state(db2, ym)
            blocker_types_ok = {b["type"] for b in st_toneri_ok["handoff_validation"]["blockers"]}
            self.assertNotIn("unverified_facility", blocker_types_ok)

    def test_example_3_partial_fill_manual_override_zero_and_missing(self):
        """例3: 9票->8票へ手動変更、0票/手入力/未選択/取得不可を推奨一括反映で上書きしない。"""
        with tempfile.TemporaryDirectory() as tmp:
            db = LocalDatabase(Path(tmp) / "ex3.db")
            ym = "2027-01"
            e13 = add_plan_event(db, ym, play_date="2027-01-13", selected_park_code="hikari", desired_courts_17=2, desired_courts_19=1)["event"]
            e15 = add_plan_event(db, ym, play_date="2027-01-15", selected_park_code="", desired_courts_17=3, desired_courts_19=1)["event"]
            add_plan_event(db, ym, play_date="2027-01-17", selected_park_code="sarue", desired_courts_17=1, desired_courts_19=0)
            add_plan_event(db, ym, play_date="2027-01-20", selected_park_code="sarue", desired_courts_17=2, desired_courts_19=0)

            save_park_counts_for_month(
                db,
                ym,
                "evening",
                [
                    {"play_date": "2027-01-13", "park_code": "hikari", "slot_row": 5, "total_count": 7, "fetch_status": "ok"},
                    {"play_date": "2027-01-13", "park_code": "hikari", "slot_row": 6, "total_count": 6, "fetch_status": "ok"},
                    {"play_date": "2027-01-15", "park_code": "sarue", "slot_row": 5, "total_count": 6, "fetch_status": "ok"},
                    {"play_date": "2027-01-15", "park_code": "sarue", "slot_row": 6, "total_count": 4, "fetch_status": "ok"},
                    # 1/17 は 0票見送り入力済み、1/20 は取得失敗
                    {"play_date": "2027-01-17", "park_code": "sarue", "slot_row": 5, "total_count": 12, "fetch_status": "ok"},
                    {"play_date": "2027-01-20", "park_code": "sarue", "slot_row": 5, "total_count": None, "fetch_status": "failed"},
                ],
            )
            # 1/13 17-19 に手入力5票、1/17 に手動 0票（見送り）
            set_slot_planned_votes(db, ym, "2027-01-13", "hikari", 5, 5)
            set_slot_planned_votes(db, ym, "2027-01-17", "sarue", 5, 0)

            # 1/15 に猿江を選択 -> 空欄のまま
            update_plan_event(db, ym, e15["id"], selected_park_code="sarue")
            st_before = get_step2_state(db, ym)
            ev15_b = [e for e in st_before["events"] if e["id"] == e15["id"]][0]
            self.assertIsNone(ev15_b["slots"]["5"]["planned_votes"])

            # 「未入力に推奨票を入れる」
            fill1 = fill_empty_recommended_votes(db, ym)
            self.assertEqual(fill1["filled_count"], 3)  # 1/13 night(1), 1/15 ev(4), 1/15 nt(1)
            st_after = get_step2_state(db, ym)
            by_id = {e["id"]: e for e in st_after["events"]}
            # 手入力 5票・手動 0票・取得不可空欄は維持される
            self.assertEqual(by_id[e13["id"]]["slots"]["5"]["planned_votes"], 5)
            self.assertEqual(by_id[e13["id"]]["slots"]["6"]["planned_votes"], 1)
            self.assertEqual(by_id[e15["id"]]["slots"]["5"]["planned_votes"], 4)
            self.assertEqual(by_id[e15["id"]]["slots"]["6"]["planned_votes"], 1)
            ev17 = [e for e in st_after["events"] if e["play_date"] == "2027-01-17"][0]
            ev20 = [e for e in st_after["events"] if e["play_date"] == "2027-01-20"][0]
            self.assertEqual(ev17["slots"]["5"]["planned_votes"], 0)
            self.assertIsNone(ev20["slots"]["5"]["planned_votes"])

            # 1/15 17-19 を 4 -> 3票へ手動調整後に再反映しても上書きしない
            set_slot_planned_votes(db, ym, "2027-01-15", "sarue", 5, 3)
            fill2 = fill_empty_recommended_votes(db, ym)
            self.assertEqual(fill2["filled_count"], 0)
            ev15_after = [e for e in get_step2_state(db, ym)["events"] if e["id"] == e15["id"]][0]
            self.assertEqual(ev15_after["slots"]["5"]["planned_votes"], 3)

    def test_example_4_step1_provisional_and_final_inheritance(self):
        """例4: 7人中 可5・停止1・未確認1(1人温存)->①②とも暫定8票。残り期限切れ->8票、利用可能->10票、夜2票。"""
        with tempfile.TemporaryDirectory() as tmp:
            db = LocalDatabase(Path(tmp) / "ex4.db")
            ym = "2027-01"
            today = datetime.date(2026, 12, 12)
            _seed_step1_accounts(
                db,
                ym,
                [
                    ("0001", "A1", "available", "2027/05/01", "", True),
                    ("0002", "A2", "available", "2027/05/01", "", False),
                    ("0003", "A3", "available", "2027/05/01", "", False),
                    ("0004", "A4", "available", "2027/05/01", "", False),
                    ("0005", "A5", "available", "2027/05/01", "", False),
                    ("0006", "A6", "suspended", "2027/05/01", "一時停止期間中：2026/12/01～2026/12/20", False),
                    ("0007", "A7", "unverified", "", "", False),
                ],
                today,
            )
            st2 = get_step2_state(db, ym, today=today)
            self.assertTrue(st2["step1_summary"]["is_provisional"])
            self.assertEqual(st2["summary"]["evening_capacity"], 8)
            self.assertEqual(st2["summary"]["night_reserved_votes"], 2)

            # 0007 を期限切れとして確認 -> 確定8票
            record_site_verification(db, "0007", target_ym=ym, login_state="ok", expiry_state="ok", expiry_value="2026/12/01", penalty_state="ok", penalty_value="", today=today)
            st2_exp = get_step2_state(db, ym, today=today)
            self.assertFalse(st2_exp["step1_summary"]["is_provisional"])
            self.assertEqual(st2_exp["summary"]["evening_capacity"], 8)
            self.assertEqual(st2_exp["summary"]["night_reserved_votes"], 2)

            # 0007 を延長で利用可能に更新 -> 夕方10票・夜2票
            record_site_verification(db, "0007", target_ym=ym, login_state="ok", expiry_state="ok", expiry_value="2027/05/01", penalty_state="ok", penalty_value="", today=today)
            st2_ok = get_step2_state(db, ym, today=today)
            self.assertEqual(st2_ok["summary"]["evening_capacity"], 10)
            self.assertEqual(st2_ok["summary"]["night_reserved_votes"], 2)

    def test_example_5_same_slot_capacity_conflict_across_parks(self):
        """例5: 夕方4人で同日時に2公園3票+2票 -> 月合計内でも該当時刻1票不足を表示、2+2なら解消。"""
        with tempfile.TemporaryDirectory() as tmp:
            db = LocalDatabase(Path(tmp) / "ex5.db")
            ym = "2027-01"
            today = datetime.date(2026, 12, 12)
            _seed_step1_accounts(
                db,
                ym,
                [
                    ("0001", "A1", "available", "2027/05/01", "", True),
                    ("0002", "A2", "available", "2027/05/01", "", False),
                    ("0003", "A3", "available", "2027/05/01", "", False),
                    ("0004", "A4", "available", "2027/05/01", "", False),
                    ("0005", "A5", "available", "2027/05/01", "", False),
                ],
                today,
            )
            # 利用可能5人のうち1人温存 -> 夕方4人(8票)
            db.update_plan(ym, step1_reserve_decided=1)
            add_plan_event(db, ym, play_date="2027-01-13", selected_park_code="hikari", desired_courts_17=2, desired_courts_19=0)
            add_plan_event(db, ym, play_date="2027-01-13", selected_park_code="sarue", desired_courts_17=2, desired_courts_19=0)
            set_slot_planned_votes(db, ym, "2027-01-13", "hikari", 5, 3)
            set_slot_planned_votes(db, ym, "2027-01-13", "sarue", 5, 2)

            st_conf = get_step2_state(db, ym, today=today)
            self.assertEqual(st_conf["summary"]["month_deficit"], 0)  # 月合計 5 <= 8
            self.assertEqual(len(st_conf["summary"]["time_slot_conflicts"]), 1)
            self.assertEqual(st_conf["summary"]["time_slot_conflicts"][0]["deficit"], 1)
            self.assertFalse(st_conf["handoff_validation"]["can_handoff"])

            # 2票 + 2票 に調整すると解消し ③ へ渡せる
            set_slot_planned_votes(db, ym, "2027-01-13", "hikari", 5, 2)
            st_ok = get_step2_state(db, ym, today=today)
            self.assertEqual(len(st_ok["summary"]["time_slot_conflicts"]), 0)
            self.assertTrue(st_ok["handoff_validation"]["can_handoff"])

            handoff = commit_step2_handoff(db, ym, today=today)
            self.assertTrue(handoff["ok"])
            demand_days = build_allocation_demand_days(db, ym)
            self.assertEqual(len(demand_days), 2)

    def test_example_6_cross_year_missing_zero_other_step1_change_locked_and_migration(self):
        """例6: 取得不可時の前回参考値保持、他団体0票計算、年またぎ別月隔離、①変更・固定割り振り影響、移行冪等・全0保護。"""
        with tempfile.TemporaryDirectory() as tmp:
            db = LocalDatabase(Path(tmp) / "ex6.db")
            ym = "2026-12"
            today = datetime.date(2026, 11, 20)
            _seed_step1_accounts(
                db,
                ym,
                [
                    ("0001", "A1", "available", "2027/05/01", "", False),
                    ("0002", "A2", "available", "2027/05/01", "", False),
                    ("0003", "A3", "available", "2027/05/01", "", False),
                ],
                today,
            )
            db.update_plan(ym, step1_reserve_decided=1)

            # 旧 plan_days からの非破壊冪等移行 + 旧0票保護
            plan = db.get_or_create_plan(ym)
            db.upsert_plan_day(
                plan["id"],
                "2026-12-16",
                selected_park_code="sarue",
                desired_courts_17=2,
                desired_courts_19=1,
                evening_votes_17=2,
                evening_votes_19=0,
                evening_sarue_17=0,
            )
            st_m1 = get_step2_state(db, ym, today=today)
            st_m2 = get_step2_state(db, ym, today=today)
            self.assertEqual(len(st_m1["events"]), 1)
            self.assertEqual(len(st_m2["events"]), 1)
            self.assertEqual(st_m1["events"][0]["slots"]["5"]["planned_votes"], 2)
            self.assertEqual(st_m1["events"][0]["slots"]["6"]["planned_votes"], 0)
            # 他団体0票 -> max(2, 0) = 2票
            self.assertEqual(st_m1["events"][0]["slots"]["5"]["comparisons"]["sarue"]["recommended_votes"], 2)

            # 取得成功のあとに取得不可が来ても前回値と取得時刻を参考表示しつつ推奨は '—'
            save_park_counts_for_month(
                db,
                ym,
                "evening",
                [{"play_date": "2026-12-16", "park_code": "sarue", "slot_row": 5, "total_count": 9, "fetch_status": "ok", "fetched_at": "2026/11/20 18:00:00"}],
            )
            save_park_counts_for_month(
                db,
                ym,
                "evening",
                [{"play_date": "2026-12-16", "park_code": "sarue", "slot_row": 5, "total_count": None, "fetch_status": "failed"}],
            )
            st_fail = get_step2_state(db, ym, today=today)
            s_cmp = st_fail["events"][0]["slots"]["5"]["comparisons"]["sarue"]
            self.assertEqual(s_cmp["status"], "unavailable")
            self.assertEqual(s_cmp["label"], "—")
            self.assertEqual(s_cmp["prev_total_count"], 9)
            self.assertEqual(st_fail["events"][0]["slots"]["5"]["planned_votes"], 2)

            # 年またぎ別月 (2027-01) の取得結果が 2026-12 に混入しない
            res_cross = save_park_counts_for_month(
                db,
                ym,
                "evening",
                [{"play_date": "2027-01-13", "park_code": "sarue", "slot_row": 5, "total_count": 99, "fetch_status": "ok"}],
            )
            self.assertEqual(res_cross["ignored_other_month"], 1)

            # 一旦確定引継ぎした後に、固定割り振り + ①変更を発生させる
            set_slot_planned_votes(db, ym, "2026-12-16", "sarue", 5, 2, confirm_current=False)
            commit_step2_handoff(db, ym, today=today)
            w, c = date_to_grid_position("2026-12-16")
            parks = db.get_parks_by_code()
            db.replace_allocations(
                plan["id"],
                [
                    {
                        "user_id": "0001",
                        "pref_index": 1,
                        "phase": "evening",
                        "play_date": "2026-12-16",
                        "slot_row": 5,
                        "park_code": "sarue",
                        "bname": parks["sarue"]["bname"],
                        "iname": parks["sarue"]["iname"],
                        "week_offset": w,
                        "col_index": c,
                        "locked": 1,
                    },
                    {
                        "user_id": "0002",
                        "pref_index": 1,
                        "phase": "evening",
                        "play_date": "2026-12-16",
                        "slot_row": 5,
                        "park_code": "sarue",
                        "bname": parks["sarue"]["bname"],
                        "iname": parks["sarue"]["iname"],
                        "week_offset": w,
                        "col_index": c,
                        "locked": 1,
                    },
                ],
                preserve_locked=False,
            )
            set_monthly_account_flags(db, ym, "0001", reserve_for_night=True, today=today)
            # 計画を 1票に減らすと固定割り振り超過の通知が出る（ただし自動削除されない）
            set_slot_planned_votes(db, ym, "2026-12-16", "sarue", 5, 1)
            st_chg = get_step2_state(db, ym, today=today)
            self.assertTrue(st_chg["handoff_validation"]["step1_changed_since_handoff"])
            self.assertTrue(len(st_chg["handoff_validation"]["locked_impacts"]) >= 1)
            self.assertEqual(len(db.list_allocations(plan["id"])), 2)

            # 全枠0票では「割り振る票がありません」で③へ進めない
            set_slot_planned_votes(db, ym, "2026-12-16", "sarue", 5, 0)
            st_zero = get_step2_state(db, ym, today=today)
            self.assertFalse(st_zero["handoff_validation"]["can_handoff"])
            self.assertTrue(any("割り振る票がありません" in b["message"] for b in st_zero["handoff_validation"]["blockers"]))

    def test_example_7_night_remaining_votes_and_handoff_without_reserve_gate(self):
        """例7: 事前温存決定なしで、持ち票 - 夕方計画 = 夜に残る票 を確認して③へ引き継げる。"""
        with tempfile.TemporaryDirectory() as tmp:
            db = LocalDatabase(Path(tmp) / "ex7.db")
            ym = "2027-02"
            today = datetime.date(2027, 1, 10)
            _seed_step1_accounts(
                db,
                ym,
                [
                    ("0001", "A1", "available", "2027/06/01", "", False),
                    ("0002", "A2", "available", "2027/06/01", "", False),
                    ("0003", "A3", "available", "2027/06/01", "", False),
                    ("0004", "A4", "available", "2027/06/01", "", False),
                ],
                today,
            )
            add_plan_event(db, ym, play_date="2027-02-10", selected_park_code="sarue", desired_courts_17=2, desired_courts_19=1)
            set_slot_planned_votes(db, ym, "2027-02-10", "sarue", 5, 3)
            set_slot_planned_votes(db, ym, "2027-02-10", "sarue", 6, 2)

            st2 = get_step2_state(db, ym, today=today)
            self.assertEqual(st2["summary"]["total_available_votes"], 8)
            self.assertEqual(st2["summary"]["planned_evening_votes"], 5)
            self.assertEqual(st2["summary"]["night_remaining_votes"], 3)
            self.assertTrue(st2["handoff_validation"]["can_handoff"])

            handoff = commit_step2_handoff(db, ym, today=today)
            self.assertTrue(handoff["ok"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

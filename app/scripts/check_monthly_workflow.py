"""COURT_DELIVERY.md 境界値表（全10件）と COURT_WORKFLOW.md 月次①〜⑪フローの受入検証テスト。"""

import datetime
from pathlib import Path
import sys
import tempfile
import unittest

ROOT_DIR = Path(__file__).resolve().parents[2]
APP_DIR = ROOT_DIR / "app"
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from core.account_management import record_site_verification, set_monthly_account_flags
from core.court_allocation import commit_step3_handoff, get_step3_state
from core.court_execution import (
    adopt_observed_application,
    get_step4_state,
    get_step5_state,
    mark_evening_ops_stopped,
    reconcile_evening_applications,
    record_evening_op_outcome,
    record_unapplied_skip,
    save_site_observations,
    start_evening_submission,
)
from core.court_planning import add_plan_event, commit_step2_handoff, save_park_counts_for_month, set_slot_planned_votes
from core.court_readjustment import (
    approve_night_changes,
    create_or_toggle_night_proposal,
    get_step6_state,
    get_step7_state,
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
    get_step8_state,
    get_step9_state,
    get_step10_state,
    get_step11_state,
    reconcile_lottery_outcomes,
    reconcile_reservations,
    record_win_confirmation,
    toggle_win_selection,
    update_win_confirm_form,
)
from core.local_db import LocalDatabase


def _seed_jan2027_4evening_1night(db, ym="2027-01", today="2026-12-10", expiry="2027-06-30"):
    today_d = datetime.date.fromisoformat(today) if isinstance(today, str) else today
    users = [
        ("1001", "青木"),
        ("1002", "森"),
        ("1003", "小林"),
        ("1004", "水野"),
        ("1005", "佐野"),
    ]
    for uid, name in users:
        db.upsert_account(
            user_id=uid,
            owner_name=name,
            active=1,
            in_roster=1,
            reserve_for_night=(1 if uid == "1005" else 0),
        )
        record_site_verification(
            db,
            uid,
            target_ym=ym,
            login_state="ok",
            expiry_state="ok",
            expiry_value=expiry,
            penalty_state="ok",
            penalty_value="",
            checked_at=f"{today_d.isoformat()}T09:00:00+09:00",
            today=today_d,
        )
        set_monthly_account_flags(
            db,
            ym,
            uid,
            reserve_for_night=(1 if uid == "1005" else 0),
            manual_excluded=0,
            today=today_d,
        )

    d13 = f"{ym}-13"
    d15 = f"{ym}-15"
    add_plan_event(db, ym, play_date=d13, selected_park_code="hikari", desired_courts_17=2, desired_courts_19=1)
    add_plan_event(db, ym, play_date=d15, selected_park_code="sarue", desired_courts_17=3, desired_courts_19=1)
    set_slot_planned_votes(db, ym, d13, "hikari", 5, votes_value=3)
    set_slot_planned_votes(db, ym, d13, "hikari", 6, votes_value=1)
    set_slot_planned_votes(db, ym, d15, "sarue", 5, votes_value=3)
    set_slot_planned_votes(db, ym, d15, "sarue", 6, votes_value=1)
    db.update_plan(ym, step1_reserve_decided=1)
    commit_step2_handoff(db, ym, today=today_d)
    get_step3_state(db, ym, auto_init=True, today=today_d)
    handoff = commit_step3_handoff(db, ym, today=today_d)
    assert handoff["ok"], handoff
    return handoff


class MonthlyWorkflowBoundaryTests(unittest.TestCase):
    def test_01_cross_month_isolation_and_jst_dates(self):
        """境界1: 月またぎ。12月に翌年1月を開き、別月切替後に結果を返しても元の月だけ更新・JST隔離。"""
        with tempfile.TemporaryDirectory() as tmp:
            db = LocalDatabase(Path(tmp) / "test.db")
            d_nov10 = datetime.date(2026, 11, 10)
            d_dec10 = datetime.date(2026, 12, 10)
            db.upsert_account(user_id="2001", owner_name="高橋", active=1, in_roster=1)
            record_site_verification(db, "2001", target_ym="2026-12", login_state="ok", expiry_state="ok", expiry_value="2027-06-30", penalty_state="ok", penalty_value="", checked_at="2026-11-10T09:00:00+09:00", today=d_nov10)
            set_monthly_account_flags(db, "2026-12", "2001", manual_excluded=1, today=d_nov10)

            _seed_jan2027_4evening_1night(db, "2026-12", today="2026-11-10", expiry="2027-06-30")
            # 2027-01 は 1001..1005 + 2001 を検証して 1枠だけ計画を作る（2026-12 と完全独立）
            for uid in ("1001", "1002", "1003", "1004", "1005", "2001"):
                record_site_verification(db, uid, target_ym="2027-01", login_state="ok", expiry_state="ok", expiry_value="2027-06-30", penalty_state="ok", penalty_value="", checked_at="2026-12-10T09:00:00+09:00", today=d_dec10)
            db.update_plan("2027-01", step1_reserve_decided=1)
            add_plan_event(db, "2027-01", play_date="2027-01-13", selected_park_code="hikari", desired_courts_17=1, desired_courts_19=0)
            set_slot_planned_votes(db, "2027-01", "2027-01-13", "hikari", 5, votes_value=1)
            commit_step2_handoff(db, "2027-01", today=d_dec10)
            get_step3_state(db, "2027-01", auto_init=True, today=d_dec10)
            commit_step3_handoff(db, "2027-01", today=d_dec10)

            res_dec = start_evening_submission(db, "2026-12", today=d_nov10)
            self.assertTrue(res_dec["ok"], res_dec)
            # 2027-01 の未送信件数は 2026-12 実行で一切変わらない
            st_jan = get_step4_state(db, "2027-01", today=d_dec10)
            self.assertEqual(st_jan["summary"]["planned_count"], 1)
            self.assertEqual(st_jan["summary"]["sending_count"], 0)
            summary_jan = get_monthly_resume_summary(db, "2027-01", today=d_dec10)
            self.assertEqual(summary_jan["target_ym"], "2027-01")
            self.assertEqual(summary_jan["current_step"], 4)

    def test_02_double_run_cas_and_stale_plan_block(self):
        """境界2: 二重実行。同じ版を二度押しても最大1回のみ開始。①②更新後の古い版は送信0回。"""
        with tempfile.TemporaryDirectory() as tmp:
            db = LocalDatabase(Path(tmp) / "test.db")
            _seed_jan2027_4evening_1night(db, "2027-01")

            d_dec10 = datetime.date(2026, 12, 10)
            r1 = start_evening_submission(db, "2027-01", today=d_dec10)
            self.assertTrue(r1["ok"])
            self.assertEqual(len(r1["queued_ops"]), 8)

            # 2度目の連続クリックはすべて sending 済みのため 0件でブロック
            r2 = start_evening_submission(db, "2027-01", today=d_dec10)
            self.assertFalse(r2["ok"])
            self.assertEqual(len(r2["queued_ops"]), 0)

            # 送信前状態に戻したあと、②を変更すると古い版での実行が拒否される
            mark_evening_ops_stopped(db, "2027-01")
            set_slot_planned_votes(db, "2027-01", "2027-01-13", "hikari", 5, votes_value=4)
            r3 = start_evening_submission(db, "2027-01", today=d_dec10)
            self.assertFalse(r3["ok"])
            self.assertEqual(len(r3["queued_ops"]), 0)

    def test_03_evening_stop_unknown_recovery_and_two_restarts(self):
        """境界3: 8票中6票完了、7票目応答前に停止(unknown)、8票目未送信。2回再起動後、7票目を⑤一致で④は残り1票。"""
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.db"
            d_dec10 = datetime.date(2026, 12, 10)
            db1 = LocalDatabase(db_path)
            _seed_jan2027_4evening_1night(db1, "2027-01")
            run_res = start_evening_submission(db1, "2027-01", today=d_dec10)
            ops = run_res["queued_ops"]
            self.assertEqual(len(ops), 8)

            for op in ops[:6]:
                record_evening_op_outcome(db1, "2027-01", op["op_uid"], outcome="applied", execution_id=run_res["execution_id"])
            # 7票目: 応答前停止 -> unknown、8票目: 未送信へ安全戻し -> stopped/planned
            record_evening_op_outcome(db1, "2027-01", ops[6]["op_uid"], outcome="unknown", execution_id=run_res["execution_id"], error="応答前に停止")
            record_evening_op_outcome(db1, "2027-01", ops[7]["op_uid"], outcome="stopped", execution_id=run_res["execution_id"], error="停止により未送信")

            # 再起動1回目
            db2 = LocalDatabase(db_path)
            st4_r1 = get_step4_state(db2, "2027-01")
            self.assertEqual(st4_r1["summary"]["applied_count"], 6)
            self.assertEqual(st4_r1["summary"]["unknown_count"], 1)
            self.assertEqual(st4_r1["summary"]["sendable_count"], 1)
            self.assertTrue(st4_r1["is_partial_stopped"])

            # ⑤で1〜7票目がサイト申込一覧に載っていることを取得・照合
            obs = {}
            for op in ops[:7]:
                obs.setdefault(op["user_id"], {"fetch_status": "ok", "records": []})["records"].append(
                    {
                        "user_id": op["user_id"],
                        "play_date": op["play_date"],
                        "slot_row": op["slot_row"],
                        "park_code": op["park_code"],
                        "sport": "テニス",
                    }
                )
            save_site_observations(db2, "2027-01", "applied_list", obs)
            rec_res = reconcile_evening_applications(db2, "2027-01")
            self.assertEqual(rec_res["state"]["summary"]["matched_count"], 7)

            # 再起動2回目: ④に残る再送対象は8票目の1票だけ（7票目の unknown は自動再送に入らない）
            db3 = LocalDatabase(db_path)
            st4_r2 = get_step4_state(db3, "2027-01")
            self.assertEqual(st4_r2["summary"]["matched_count"], 7)
            self.assertEqual(st4_r2["summary"]["sendable_count"], 1)
            res_resume = start_evening_submission(db3, "2027-01", resume_only=True, today=d_dec10)
            self.assertTrue(res_resume["ok"])
            self.assertEqual(len(res_resume["queued_ops"]), 1)
            self.assertEqual(res_resume["queued_ops"][0]["op_uid"], ops[7]["op_uid"])
            # 試行履歴 (monthly_op_attempts) と結果行が混ざらないことを確認
            self.assertEqual(len(db3.list_op_attempts(ops[7]["op_uid"])), 2)

    def test_04_step5_other_sport_and_partial_fetch_missing(self):
        """境界4: 上に他種目・下にテニス2件 -> テニス2件のみ。途中欠落は未確認保持で自動再送しない。"""
        with tempfile.TemporaryDirectory() as tmp:
            db = LocalDatabase(Path(tmp) / "test.db")
            _seed_jan2027_4evening_1night(db, "2027-01")
            ops = get_step4_state(db, "2027-01")["ops"]
            u1_ops = [o for o in ops if o["user_id"] == "1001"]
            u2_ops = [o for o in ops if o["user_id"] == "1002"]

            start_evening_submission(db, "2027-01", today=datetime.date(2026, 12, 10))
            for o in ops:
                record_evening_op_outcome(db, "2027-01", o["op_uid"], outcome="applied")

            # 1001: 上に野球1件、下にテニス2件
            # 1002: 前回okのあと、今回 is_complete=False（途中欠落）
            save_site_observations(
                db,
                "2027-01",
                "applied_list",
                {
                    "1002": {
                        "fetch_status": "ok",
                        "records": [
                            {
                                "user_id": "1002",
                                "play_date": u2_ops[0]["play_date"],
                                "slot_row": u2_ops[0]["slot_row"],
                                "park_code": u2_ops[0]["park_code"],
                                "sport": "テニス",
                            }
                        ],
                    }
                },
            )
            save_site_observations(
                db,
                "2027-01",
                "applied_list",
                {
                    "1001": {
                        "fetch_status": "ok",
                        "records": [
                            {"user_id": "1001", "play_date": "2027-01-13", "slot_row": 5, "park_code": "hikari", "sport": "野球"},
                            {"user_id": "1001", "play_date": u1_ops[0]["play_date"], "slot_row": u1_ops[0]["slot_row"], "park_code": u1_ops[0]["park_code"], "sport": "テニス"},
                            {"user_id": "1001", "play_date": u1_ops[1]["play_date"], "slot_row": u1_ops[1]["slot_row"], "park_code": u1_ops[1]["park_code"], "sport": "テニス"},
                        ],
                    },
                    "1002": {
                        "fetch_status": "ok",
                        "is_complete": False,
                        "records": [],
                    },
                },
            )
            reconcile_evening_applications(db, "2027-01")
            st5 = get_step5_state(db, "2027-01")
            matched_u1 = [m for m in st5["matched_ops"] if m["user_id"] == "1001"]
            self.assertEqual(len(matched_u1), len(u1_ops))
            # 野球は other_scope_observations に分離され、この月の matched に混入しない
            self.assertEqual(len(st5["other_scope_observations"]), 1)
            self.assertEqual(st5["other_scope_observations"][0]["sport"], "野球")
            # 1002 は fetch_failed_ops に保持され、not_applied(再送対象) にならない & 前回okレコードが残る
            self.assertEqual(len(st5["fetch_failed_ops"]), len(u2_ops))
            self.assertEqual(len(st5["fetch_failed_users"]), 1)
            self.assertEqual(len(st5["fetch_failed_users"][0]["last_ok_records"]), 1)

    def test_05_step6_same_time_park_deduction_and_inconsistent_counts(self):
        """境界5: 同時刻2公園で片方からだけ3票引く。総数 < 実績の不整合は再取得扱いで推奨0票にしない。"""
        with tempfile.TemporaryDirectory() as tmp:
            db = LocalDatabase(Path(tmp) / "test.db")
            _seed_jan2027_4evening_1night(db, "2027-01")
            # 1/13 17時 は hikari に自分たち3票がある。同じ 1/13 17時に sarue の練習も追加
            add_plan_event(db, "2027-01", play_date="2027-01-13", selected_park_code="sarue", desired_courts_17=2, desired_courts_19=0)
            ops = get_step4_state(db, "2027-01")["ops"]
            for o in ops:
                db.upsert_workflow_op(o["op_uid"], o["plan_id"], "2027-01", phase="evening", op_type="apply", status="matched")

            # 1/13 17時: hikari 全体13票 (自分たち3票 -> 他団体10票), sarue 全体12票 (自分たち0票 -> 他団体12票)
            # 1/15 17時: sarue 全体2票 < 自分たち確認済み3票 (不整合!)
            save_park_counts_for_month(
                db,
                "2027-01",
                "night",
                [
                    {"play_date": "2027-01-13", "park_code": "hikari", "slot_row": 5, "total_count": 13, "fetch_status": "ok"},
                    {"play_date": "2027-01-13", "park_code": "sarue", "slot_row": 5, "total_count": 12, "fetch_status": "ok"},
                    {"play_date": "2027-01-15", "park_code": "sarue", "slot_row": 5, "total_count": 2, "fetch_status": "ok"},
                ],
            )
            st6 = get_step6_state(db, "2027-01")
            by_slot = {(r["play_date"], r["park_code"], r["slot_row"]): r for r in st6["slot_matrix"]}
            self.assertEqual(by_slot[("2027-01-13", "hikari", 5)]["other_orgs_count"], 10)
            self.assertEqual(by_slot[("2027-01-13", "sarue", 5)]["other_orgs_count"], 12)
            bad = by_slot[("2027-01-15", "sarue", 5)]
            self.assertTrue(bad["count_inconsistent"])
            self.assertTrue(bad["needs_refetch"])
            self.assertIsNone(bad["recommended_votes"])
            self.assertTrue(len(st6["count_warnings"]) >= 1)

    def test_06_step6_7_all_combinations_three_vote_rejection_and_keep_evening(self):
        """境界6: 移動・取消・追加の全組合せ検証、2票使用中で取消なしの3票目拒否、変更なしでは外部操作0回。"""
        with tempfile.TemporaryDirectory() as tmp:
            db = LocalDatabase(Path(tmp) / "test.db")
            _seed_jan2027_4evening_1night(db, "2027-01")
            ops = get_step4_state(db, "2027-01")["ops"]
            for o in ops:
                db.upsert_workflow_op(o["op_uid"], o["plan_id"], "2027-01", phase="evening", op_type="apply", status="matched")

            # ケースA: 変更なしで確定 -> 外部操作0回で Step 7 スキップ、Step 8へ進める
            keep_res = keep_evening_without_changes(db, "2027-01")
            self.assertTrue(keep_res["ok"])
            st7_keep = get_step7_state(db, "2027-01")
            self.assertTrue(st7_keep["skipped_entire_step7"])
            self.assertTrue(st7_keep["can_proceed_to_step8"])
            self.assertEqual(len(st7_keep["ops"]), 0)

            # ケースB: 既に2票使用中の青木 (1001) に取消なしで3票目を追加しようとすると拒否
            aoki_ops = [o for o in ops if o["user_id"] == "1001"]
            self.assertEqual(len(aoki_ops), 2)
            reject_res = create_or_toggle_night_proposal(
                db,
                "2027-01",
                action_type="add",
                user_id="1001",
                play_date="2027-01-13",
                slot_row=6,
                park_code="sarue",
            )
            self.assertFalse(reject_res["ok"])

            # ケースC: 3案の組合せ (1002 の1票を移動 + 1003 の1票を取消 + 夜温存 1005 の1票を追加)
            mori_op = [o for o in ops if o["user_id"] == "1002"][0]
            koba_op = [o for o in ops if o["user_id"] == "1003"][0]
            r_mod = create_or_toggle_night_proposal(
                db,
                "2027-01",
                action_type="modify",
                user_id="1002",
                target_op_uid=mori_op["op_uid"],
                play_date="2027-01-15",
                slot_row=6,
                park_code="sarue",
            )
            self.assertTrue(r_mod["ok"], r_mod)
            r_can = create_or_toggle_night_proposal(
                db,
                "2027-01",
                action_type="cancel",
                user_id="1003",
                target_op_uid=koba_op["op_uid"],
            )
            self.assertTrue(r_can["ok"], r_can)
            r_add = create_or_toggle_night_proposal(
                db,
                "2027-01",
                action_type="add",
                user_id="1005",
                play_date="2027-01-13",
                slot_row=6,
                park_code="hikari",
            )
            self.assertTrue(r_add["ok"], r_add)

            # 希望面数不足が出る場合は確認要求が返り、acknowledge_shortage=True で承認できる
            appr_warn = approve_night_changes(db, "2027-01", acknowledge_shortage=False)
            self.assertFalse(appr_warn["ok"])
            self.assertTrue(appr_warn.get("needs_confirm"))

            appr_ok = approve_night_changes(db, "2027-01", acknowledge_shortage=True)
            self.assertTrue(appr_ok["ok"], appr_ok)
            st7 = appr_ok["state"]
            # cancel/modify の手動取消2件 + night_add 2件
            self.assertEqual(st7["status_buckets"]["manual"], 2)
            self.assertEqual(st7["status_buckets"]["unsent"], 2)

    def test_07_step7_five_resume_states_and_force_stop(self):
        """境界7: 移動の5状態再開表（元あり先なし / 元なし先なし / 元なし先あり / 併存 / 取得不能）＋停止後非復活。"""
        with tempfile.TemporaryDirectory() as tmp:
            db = LocalDatabase(Path(tmp) / "test.db")
            _seed_jan2027_4evening_1night(db, "2027-01")
            ops = get_step4_state(db, "2027-01")["ops"]
            for o in ops:
                db.upsert_workflow_op(o["op_uid"], o["plan_id"], "2027-01", phase="evening", op_type="apply", status="matched")

            mori_op = [o for o in ops if o["user_id"] == "1002"][0]
            orig_rec = {
                "user_id": "1002",
                "play_date": mori_op["play_date"],
                "slot_row": mori_op["slot_row"],
                "park_code": mori_op["park_code"],
                "sport": "テニス",
            }
            dest_rec = {
                "user_id": "1002",
                "play_date": "2027-01-15",
                "slot_row": 6,
                "park_code": "sarue",
                "sport": "テニス",
            }
            create_or_toggle_night_proposal(
                db,
                "2027-01",
                action_type="modify",
                user_id="1002",
                target_op_uid=mori_op["op_uid"],
                play_date=dest_rec["play_date"],
                slot_row=dest_rec["slot_row"],
                park_code=dest_rec["park_code"],
            )
            approve_night_changes(db, "2027-01", acknowledge_shortage=True)

            # 1) 取得不能 -> unknown
            save_site_observations(db, "2027-01", "applied_list", {"1002": {"fetch_status": "failed", "error_detail": "通信断"}})
            self.assertEqual(get_step7_state(db, "2027-01")["move_resume_states"][0]["resume_state"], "unknown")

            # 2) 元あり・先なし -> before_change
            save_site_observations(db, "2027-01", "applied_list", {"1002": [orig_rec]})
            self.assertEqual(get_step7_state(db, "2027-01")["move_resume_states"][0]["resume_state"], "before_change")

            # 3) 元なし・先なし -> cancelled_waiting_add
            save_site_observations(db, "2027-01", "applied_list", {"1002": []})
            self.assertEqual(get_step7_state(db, "2027-01")["move_resume_states"][0]["resume_state"], "cancelled_waiting_add")

            # 4) 元あり・先あり -> unexpected_coexist (両方維持)
            save_site_observations(db, "2027-01", "applied_list", {"1002": [orig_rec, dest_rec]})
            self.assertEqual(get_step7_state(db, "2027-01")["move_resume_states"][0]["resume_state"], "unexpected_coexist")

            # 5) 元なし・先あり -> move_completed
            save_site_observations(db, "2027-01", "applied_list", {"1002": [dest_rec]})
            rec = reconcile_night_changes(db, "2027-01")
            self.assertEqual(rec["state"]["move_resume_states"][0]["resume_state"], "move_completed")
            self.assertEqual(rec["state"]["status_buckets"]["reflected"], 2)

            # 停止後の状態固定: sending を forced stop すると stopped になり、sending に戻らない
            add_op = [o for o in rec["state"]["ops"] if o["op_type"] == "night_add"][0]
            db.upsert_workflow_op(add_op["op_uid"], add_op["plan_id"], "2027-01", phase="night", op_type="night_add", status="sending")
            stop_res = mark_night_ops_stopped(db, "2027-01", reason="強制停止")
            self.assertEqual(stop_res["stopped_count"], 1)
            self.assertEqual(stop_res["state"]["status_buckets"]["sent"], 0)

    def test_08_step8_all_lost_unconfirmed_and_already_reserved(self):
        """境界8: 全件落選・未確認1件・既存予約済みを区別し、未確認ありでは全件落選にしない。"""
        with tempfile.TemporaryDirectory() as tmp:
            db = LocalDatabase(Path(tmp) / "test.db")
            _seed_jan2027_4evening_1night(db, "2027-01")
            ops = get_step4_state(db, "2027-01")["ops"]
            for o in ops:
                db.upsert_workflow_op(o["op_uid"], o["plan_id"], "2027-01", phase="evening", op_type="apply", status="matched")
            keep_evening_without_changes(db, "2027-01")

            # 1001 は取得失敗(未確認)、他は落選 -> all_lost は False
            elect_obs = {
                "1001": {"fetch_status": "failed", "error_detail": "タイムアウト"},
                "1002": {"fetch_status": "ok", "records": [], "loss_confirmed": True},
                "1003": {"fetch_status": "ok", "records": [], "loss_confirmed": True},
                "1004": {"fetch_status": "ok", "records": [], "loss_confirmed": True},
            }
            save_site_observations(db, "2027-01", "elect", elect_obs)
            st8_unconf = reconcile_lottery_outcomes(db, "2027-01")["state"]
            self.assertFalse(st8_unconf["summary"]["all_lost"])
            self.assertGreater(st8_unconf["summary"]["unconfirmed_count"], 0)

            # 1001 も ok (明示的な落選確認あり) になると初めて all_lost = True (0面終了候補)
            save_site_observations(db, "2027-01", "elect", {"1001": {"fetch_status": "ok", "records": [], "loss_confirmed": True}})
            st8_lost = reconcile_lottery_outcomes(db, "2027-01")["state"]
            self.assertTrue(st8_lost["summary"]["all_lost"])
            self.assertTrue(st8_lost["can_skip_to_step11"])

            # 1002 の1枠が既に reserve (予約確認済み) にある場合、再確定せず verified_reserved になる
            mori_op = [o for o in ops if o["user_id"] == "1002"][0]
            save_site_observations(
                db,
                "2027-01",
                "reserve",
                {
                    "1002": [
                        {
                            "user_id": "1002",
                            "play_date": mori_op["play_date"],
                            "slot_row": mori_op["slot_row"],
                            "park_code": mori_op["park_code"],
                            "sport": "テニス",
                        }
                    ]
                },
            )
            st8_res = reconcile_lottery_outcomes(db, "2027-01")["state"]
            self.assertEqual(st8_res["summary"]["already_reserved_count"], 1)
            self.assertEqual(st8_res["summary"]["won_count"], 1)

    def test_09_step9_10_same_user_two_wins_required_purpose_people_and_capture(self):
        """境界9: 同人2件当選の片方選択、目的/人数未入力ブロック、captureモードは確定完了にしない。"""
        with tempfile.TemporaryDirectory() as tmp:
            db = LocalDatabase(Path(tmp) / "test.db")
            _seed_jan2027_4evening_1night(db, "2027-01")
            ops = get_step4_state(db, "2027-01")["ops"]
            for o in ops:
                db.upsert_workflow_op(o["op_uid"], o["plan_id"], "2027-01", phase="evening", op_type="apply", status="matched")
            keep_evening_without_changes(db, "2027-01")

            aoki_ops = sorted([o for o in ops if o["user_id"] == "1001"], key=lambda r: (r["play_date"], r["slot_row"]))
            self.assertEqual(len(aoki_ops), 2)
            save_site_observations(
                db,
                "2027-01",
                "elect",
                {
                    "1001": [
                        {"user_id": "1001", "play_date": o["play_date"], "slot_row": o["slot_row"], "park_code": o["park_code"], "sport": "テニス"}
                        for o in aoki_ops
                    ],
                    "1002": [],
                    "1003": [],
                    "1004": [],
                },
            )
            st8 = reconcile_lottery_outcomes(db, "2027-01")["state"]
            self.assertEqual(st8["summary"]["won_count"], 2)

            # 青木の2件目だけ confirm、1件目は skip
            w_sorted = sorted(st8["won_outcomes"], key=lambda w: (w["play_date"], w["slot_row"]))
            toggle_win_selection(db, "2027-01", w_sorted[0]["outcome_uid"], "skip")
            toggle_win_selection(db, "2027-01", w_sorted[1]["outcome_uid"], "confirm")

            st9 = get_step9_state(db, "2027-01")
            self.assertEqual(st9["summary"]["selected_count"], 1)
            self.assertEqual(st9["summary"]["skipped_count"], 1)

            st10 = get_step10_state(db, "2027-01")
            self.assertEqual(len(st10["items"]), 1)
            target_uid = st10["items"][0]["outcome_uid"]
            self.assertEqual(target_uid, w_sorted[1]["outcome_uid"])

            # 利用目的・予定人数が空のまま confirmed にしようとすると拒否される
            bad_conf = record_win_confirmation(db, "2027-01", target_uid, status="confirmed", purpose="", people_count=None)
            self.assertFalse(bad_conf["ok"])

            # capture モードは安全記録のみであり、Step 11 完了条件を満たさない
            cap_res = record_win_confirmation(db, "2027-01", target_uid, status="captured")
            self.assertTrue(cap_res["ok"])
            self.assertEqual(cap_res["state"]["summary"]["captured_count"], 1)
            self.assertEqual(cap_res["state"]["summary"]["confirmed_count"], 0)
            self.assertFalse(cap_res["state"]["can_proceed_to_step11"])

            # 目的・人数を入力すると submitted_waiting_reserve / confirmed へ進める
            update_win_confirm_form(db, "2027-01", target_uid, purpose="硬式・軟式テニス", people_count=8, reservation_no="R-901")
            ok_conf = record_win_confirmation(db, "2027-01", target_uid, status="confirmed")
            self.assertTrue(ok_conf["ok"])
            self.assertTrue(ok_conf["state"]["can_proceed_to_step11"])

    def test_10_step11_pending_reflection_duplicate_row_and_no_cross_slot_offset(self):
        """境界10: 反映待ち保持、同一予約2行の1件計上、別公園・別時間帯での不足相殺禁止。"""
        with tempfile.TemporaryDirectory() as tmp:
            db = LocalDatabase(Path(tmp) / "test.db")
            _seed_jan2027_4evening_1night(db, "2027-01")
            # 計画の希望面数: 1/13 hikari 17:00 = 2面, 1/13 hikari 19:00 = 1面, 1/15 sarue 17:00 = 3面, 1/15 sarue 19:00 = 1面 (合計7面)
            ops = get_step4_state(db, "2027-01")["ops"]
            for o in ops:
                db.upsert_workflow_op(o["op_uid"], o["plan_id"], "2027-01", phase="evening", op_type="apply", status="matched")
            keep_evening_without_changes(db, "2027-01")

            # 青木 (1/13 hikari 17時), 佐野ではなく森等から 1/13 hikari 19時に2面当選して2面とも確保すると超過1面が出る構成を作る
            h17_op = [o for o in ops if o["play_date"] == "2027-01-13" and o["park_code"] == "hikari" and o["slot_row"] == 5][0]
            h19_op = [o for o in ops if o["play_date"] == "2027-01-13" and o["park_code"] == "hikari" and o["slot_row"] == 6][0]
            s19_op = [o for o in ops if o["play_date"] == "2027-01-15" and o["park_code"] == "sarue" and o["slot_row"] == 6][0]

            elect_by_u = {u: {"fetch_status": "ok", "records": [], "loss_confirmed": True} for u in ("1001", "1002", "1003", "1004")}
            for o in (h17_op, h19_op, s19_op):
                elect_by_u[o["user_id"]]["records"].append(
                    {"user_id": o["user_id"], "play_date": o["play_date"], "slot_row": o["slot_row"], "park_code": o["park_code"], "sport": "テニス"}
                )
            # 1/13 hikari 19時にもう1件予定外当選(1004)を加えて希望1面に対し2件選択(超過1面)にする
            elect_by_u["1004"]["records"].append(
                {"user_id": "1004", "play_date": "2027-01-13", "slot_row": 6, "park_code": "hikari", "sport": "テニス"}
            )
            save_site_observations(db, "2027-01", "elect", elect_by_u)
            st8 = reconcile_lottery_outcomes(db, "2027-01")["state"]
            for w in st8["won_outcomes"]:
                toggle_win_selection(db, "2027-01", w["outcome_uid"], "confirm")
                record_win_confirmation(
                    db,
                    "2027-01",
                    w["outcome_uid"],
                    status="confirmed",
                    purpose="部活練習",
                    people_count=6,
                    reservation_no=f"RES-{w['user_id']}",
                )

            # 直後はまだ予約一覧が未掲載 -> 反映待ち (pending_reflection) に留まり確定済みにしない
            save_site_observations(db, "2027-01", "reserve", {u: [] for u in ("1001", "1002", "1003", "1004")})
            rec1 = reconcile_reservations(db, "2027-01")
            self.assertEqual(rec1["state"]["summary"]["verified_count"], 0)
            self.assertEqual(rec1["state"]["summary"]["pending_reflection_count"], 4)
            # 反映待ちがある間の通常締めは拒否される
            self.assertFalse(close_monthly_workflow(db, "2027-01")["ok"])

            # その後サイト予約一覧へ反映。h17_op が誤って2行重複して返ってきても 1面として集計する
            res_by_u = {u: [] for u in ("1001", "1002", "1003", "1004")}
            res_by_u[h17_op["user_id"]].append({"user_id": h17_op["user_id"], "play_date": "2027-01-13", "slot_row": 5, "park_code": "hikari", "sport": "テニス", "application_no": "R-DUP"})
            res_by_u[h17_op["user_id"]].append({"user_id": h17_op["user_id"], "play_date": "2027-01-13", "slot_row": 5, "park_code": "hikari", "sport": "テニス", "application_no": "R-DUP"})
            res_by_u[h19_op["user_id"]].append({"user_id": h19_op["user_id"], "play_date": "2027-01-13", "slot_row": 6, "park_code": "hikari", "sport": "テニス", "application_no": "R-H19A"})
            res_by_u["1004"].append({"user_id": "1004", "play_date": "2027-01-13", "slot_row": 6, "park_code": "hikari", "sport": "テニス", "application_no": "R-H19B"})
            res_by_u[s19_op["user_id"]].append({"user_id": s19_op["user_id"], "play_date": "2027-01-15", "slot_row": 6, "park_code": "sarue", "sport": "テニス", "application_no": "R-S19"})
            # 他月・他種目の予約が混入しても無関係
            res_by_u["1001"].append({"user_id": "1001", "play_date": "2027-02-01", "slot_row": 5, "park_code": "hikari", "sport": "テニス"})

            save_site_observations(db, "2027-01", "reserve", res_by_u)
            st11 = reconcile_reservations(db, "2027-01")["state"]
            self.assertEqual(st11["summary"]["duplicate_rows_count"], 1)
            self.assertEqual(st11["summary"]["other_scope_count"], 1)
            self.assertEqual(st11["summary"]["verified_count"], 4)
            # 相殺なしチェック:
            # 1/13 hikari 17時: 希望2, 確定1 -> 不足1, 超過0
            # 1/13 hikari 19時: 希望1, 確定2 -> 不足0, 超過1
            # 1/15 sarue 17時: 希望3, 確定0 -> 不足3, 超過0
            # 1/15 sarue 19時: 希望1, 確定1 -> 不足0, 超過0
            # 合計: 不足 4面・超過 1面（19時の超過1面で17時の不足を相殺しない！）
            self.assertEqual(st11["summary"]["total_shortage"], 4)
            self.assertEqual(st11["summary"]["total_excess"], 1)
            close_ok = close_monthly_workflow(db, "2027-01")
            self.assertTrue(close_ok["ok"], close_ok)

    def test_11_strict_apply_handoff_outcome_sync_and_stale_exec_guard(self):
        """監査1: strict apply 入力読込(開始前0/開始後4人8票)・1引数date変換・進捗結果同期・古い実行ID拒否。"""
        import os
        from types import SimpleNamespace
        from unittest.mock import patch
        from core.storage import LocalDBStorageClient

        d_dec10 = datetime.date(2026, 12, 10)
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"LOTTERY_WORKFLOW_STRICT": "1"}), patch(
            "core.account_management.today_jst", return_value=d_dec10
        ):
            db = LocalDatabase(Path(tmp) / "test.db")
            _seed_jan2027_4evening_1night(db, "2027-01", today=d_dec10)
            client = LocalDBStorageClient(SimpleNamespace(target_ym="2027-01", alloc_phase="evening"), tool_key="apply", db=db)

            # 開始前は例外にならず0件（未開始票を送らない）
            self.assertEqual(len(client.read_input_rows()), 0)

            run1 = start_evening_submission(db, "2027-01", today=d_dec10)
            self.assertTrue(run1["ok"], run1)
            with patch.dict(os.environ, {"LOTTERY_EXECUTION_ID": run1["execution_id"]}):
                rows = client.read_input_rows()
                self.assertEqual(len(rows), 4)
                # 1名義につき2希望 -> 8票相当。append_progress_rows で結果を書き戻す
                op0 = run1["queued_ops"][0]
                client.append_progress_rows([[1, op0["user_id"], op0["pref_index"], "DONE", "entry", "ok", "2026/12/10 10:00:00"]])
                updated = db.get_workflow_op(op0["op_uid"])
                self.assertEqual(updated["status"], "completed_screen")

                # 別の古い実行IDからの更新は拒否される
                op1 = run1["queued_ops"][1]
                stale = record_evening_op_outcome(db, "2027-01", op1["op_uid"], outcome="retryable", execution_id="old-exec-id", error="stale")
                self.assertFalse(stale["ok"])
                self.assertTrue(stale.get("stale_execution"))
                self.assertEqual(db.get_workflow_op(op1["op_uid"])["status"], "sending")

    def test_12_application_window_cutoff_and_resume_only_pending(self):
        """監査2: JST申込期間(前月1〜10日)外ブロックと、resume_only=Trueでもpending枠が残らないバグ修正。"""
        with tempfile.TemporaryDirectory() as tmp:
            db = LocalDatabase(Path(tmp) / "test.db")
            _seed_jan2027_4evening_1night(db, "2027-01", today=datetime.date(2026, 12, 10))
            blocked = start_evening_submission(db, "2027-01", today=datetime.date(2026, 12, 11))
            self.assertFalse(blocked["ok"])
            self.assertTrue(len(get_step4_state(db, "2027-01", today=datetime.date(2026, 12, 11))["blockers"]) >= 1)

            ops = get_step4_state(db, "2027-01", today=datetime.date(2026, 12, 10))["ops"]
            for op in ops[:7]:
                db.upsert_workflow_op(op["op_uid"], op["plan_id"], "2027-01", phase="evening", status="applied")
            # 残り1件は未開始 (pending/planned) のまま resume_only=True を呼んでも対象に含まれること
            res = start_evening_submission(db, "2027-01", resume_only=True, today=datetime.date(2026, 12, 10))
            self.assertTrue(res["ok"], res)
            self.assertEqual(len(res["queued_ops"]), 1)
            self.assertEqual(res["queued_ops"][0]["op_uid"], ops[7]["op_uid"])

    def test_13_recommit_dedup_and_step5_one_to_one_match(self):
        """監査3: 停止後の③再確定で8票から16票へ倍増せず、⑤照合が実績1件につき1票だけ一致させること。"""
        d_dec10 = datetime.date(2026, 12, 10)
        with tempfile.TemporaryDirectory() as tmp:
            db = LocalDatabase(Path(tmp) / "test.db")
            _seed_jan2027_4evening_1night(db, "2027-01", today=d_dec10)
            run = start_evening_submission(db, "2027-01", today=d_dec10)
            self.assertTrue(run["ok"])
            mark_evening_ops_stopped(db, "2027-01")
            recommit = commit_step3_handoff(db, "2027-01", today=d_dec10)
            self.assertTrue(recommit["ok"], recommit)
            st4 = get_step4_state(db, "2027-01", today=d_dec10)
            self.assertEqual(st4["summary"]["total_ops"], 8)
            self.assertEqual(st4["summary"]["sendable_count"], 8)

            obs = {}
            for op in st4["ops"]:
                obs.setdefault(op["user_id"], []).append(
                    {"play_date": op["play_date"], "slot_row": op["slot_row"], "park_code": op["park_code"]}
                )
            save_site_observations(db, "2027-01", "applied_list", obs)
            rec = reconcile_evening_applications(db, "2027-01")
            self.assertEqual(rec["matched_count"], 8)

    def test_14_step6_cross_user_cancel_unresolved_capacity_and_night_count_fail(self):
        """監査4: 別名義取消拒否、未解決夕方枠の2枠上限占有、夜申込数取得失敗の夕方フォールバック禁止。"""
        d_dec10 = datetime.date(2026, 12, 10)
        with tempfile.TemporaryDirectory() as tmp:
            db = LocalDatabase(Path(tmp) / "test.db")
            _seed_jan2027_4evening_1night(db, "2027-01", today=d_dec10)
            ops = get_step4_state(db, "2027-01", today=d_dec10)["ops"]
            for op in ops[:7]:
                db.upsert_workflow_op(op["op_uid"], op["plan_id"], "2027-01", phase="evening", status="matched")
            # ops[7] を結果不明 (unknown) にする
            db.upsert_workflow_op(ops[7]["op_uid"], ops[7]["plan_id"], "2027-01", phase="evening", status="unknown")

            # 別名義 (1005) で ops[0] (1001) の取消を拒否
            bad = create_or_toggle_night_proposal(
                db, "2027-01", action_type="cancel", user_id="1005", target_op_uid=ops[0]["op_uid"]
            )
            self.assertFalse(bad["ok"])

            # ops[7] (unknown) の持ち主は既に 1 matched + 1 unknown = 2枠占有なので追加不可
            u_unk = ops[7]["user_id"]
            st6 = get_step6_state(db, "2027-01", today=d_dec10)
            pool_u = next(r for r in st6["account_pool"] if r["user_id"] == u_unk)
            self.assertEqual(pool_u["remaining_capacity"], 0)
            # Step ⑤未解決ありの「夕方通りで確定」は拒否
            self.assertFalse(keep_evening_without_changes(db, "2027-01")["ok"])

            # 夕方数は ok でも夜の申込数取得が failed なら needs_refetch=True で夕方数へフォールバックしない
            save_park_counts_for_month(
                db,
                "2027-01",
                "evening",
                [{"play_date": "2027-01-13", "park_code": "hikari", "slot_row": 5, "total_count": 10, "fetch_status": "ok"}],
            )
            save_park_counts_for_month(
                db,
                "2027-01",
                "night",
                [{"play_date": "2027-01-13", "park_code": "hikari", "slot_row": 5, "total_count": None, "fetch_status": "failed"}],
            )
            st6_fail = get_step6_state(db, "2027-01", today=d_dec10)
            row_h17 = next(
                r for r in st6_fail["slot_matrix"]
                if r["play_date"] == "2027-01-13" and r["park_code"] == "hikari" and r["slot_row"] == 5
            )
            self.assertTrue(row_h17["needs_refetch"])
            self.assertIsNone(row_h17["recommended_votes"])

    def test_15_fresh_fetch_and_protected_win_and_unsubmitted_closure_and_shadow_counts(self):
        """監査5: FRESH_FETCH再取得、確定済み当選保護、未送信月の通常締め拒否＆月締めロック、②resume判定、幽霊plan_events防止。"""
        import os
        from types import SimpleNamespace
        from unittest.mock import patch
        from core.court_results import skip_all_wins
        from core.lottery_progress import SimpleProgressTracker
        from core.storage import LocalCountsStorageClient, LocalDBStorageClient

        d_dec10 = datetime.date(2026, 12, 10)
        with tempfile.TemporaryDirectory() as tmp:
            db = LocalDatabase(Path(tmp) / "test.db")
            # 未送信の月で通常締めは拒否され resume_step が返る
            _seed_jan2027_4evening_1night(db, "2027-02", today=datetime.date(2027, 1, 5))
            unsub = close_monthly_workflow(db, "2027-02")
            self.assertFalse(unsub["ok"])
            self.assertTrue(unsub.get("needs_confirm"))
            self.assertIsNotNone(unsub.get("resume_step"))

            # resume summary が Step ② (events あり) を正しく判定し、全落選時は Step ⑪ へ進む
            resume2 = get_monthly_resume_summary(db, "2027-02", today=datetime.date(2027, 1, 5))
            self.assertEqual(resume2["step_statuses"]["2"], "done")

            # FRESH_FETCH=1 で完了済みアカウントを再取得対象にする
            res_client = LocalDBStorageClient(SimpleNamespace(target_ym="2027-02"), tool_key="reserve", db=db)
            res_client.replace_output_rows([["1001", "", "", ""]], ["会員番号", "日付", "時間帯", "公園"])
            tracker_normal = SimpleProgressTracker(res_client, ["会員番号", "日付", "時間帯", "公園"])
            self.assertIn("1001", tracker_normal.load_done_ids())
            with patch.dict(os.environ, {"LOTTERY_FRESH_FETCH": "1"}):
                tracker_fresh = SimpleProgressTracker(res_client, ["会員番号", "日付", "時間帯", "公園"])
                self.assertNotIn("1001", tracker_fresh.load_done_ids())

            # LocalCountsStorageClient.save_counts が plan_days 未登録日に影行を作らないこと
            cnt_client = LocalCountsStorageClient(SimpleNamespace(target_ym="2027-02"), db=db)
            cnt_client.save_counts("evening", ["2027-02-10"], [], {"0210_1700": 5, "0210_1900": 2}, {}, "読取不可")
            plan2 = db.get_or_create_plan("2027-02")
            self.assertEqual([d for d in db.list_plan_days(plan2["id"]) if d["play_date"] == "2027-02-10"], [])

            # 確定済み・予約済みの当選枠は toggle/skip_all で見送りに上書きされない
            _seed_jan2027_4evening_1night(db, "2027-01", today=d_dec10)
            ops1 = get_step4_state(db, "2027-01", today=d_dec10)["ops"]
            for op in ops1:
                db.upsert_workflow_op(op["op_uid"], op["plan_id"], "2027-01", phase="evening", status="matched")
            keep_evening_without_changes(db, "2027-01")

            # まず全件落選の場合は resume summary が Step 11 へ誘導することを確認
            elect_lost = {u: {"fetch_status": "ok", "records": [], "loss_confirmed": True} for u in ("1001", "1002", "1003", "1004")}
            save_site_observations(db, "2027-01", "elect", elect_lost)
            reconcile_lottery_outcomes(db, "2027-01")
            res_lost = get_monthly_resume_summary(db, "2027-01", today=d_dec10)
            self.assertEqual(res_lost["current_step"], 11)

            # 1件当選を確定→予約確認→保護→月締め
            elect_one_win = {u: {"fetch_status": "ok", "records": [], "loss_confirmed": True} for u in ("1001", "1002", "1003", "1004")}
            elect_one_win[ops1[0]["user_id"]]["records"].append(
                {"play_date": ops1[0]["play_date"], "slot_row": ops1[0]["slot_row"], "park_code": ops1[0]["park_code"]}
            )
            save_site_observations(db, "2027-01", "elect", elect_one_win)
            st8 = reconcile_lottery_outcomes(db, "2027-01")["state"]
            self.assertEqual(len(st8["won_outcomes"]), 1)
            w_uid = st8["won_outcomes"][0]["outcome_uid"]
            self.assertTrue(toggle_win_selection(db, "2027-01", w_uid, "confirm")["ok"])
            self.assertTrue(record_win_confirmation(db, "2027-01", w_uid, status="confirmed", purpose="練習", people_count=4)["ok"])
            self.assertFalse(toggle_win_selection(db, "2027-01", w_uid, "skip")["ok"])
            self.assertFalse(skip_all_wins(db, "2027-01")["ok"])
            save_site_observations(
                db,
                "2027-01",
                "reserve",
                {ops1[0]["user_id"]: [{"play_date": ops1[0]["play_date"], "slot_row": ops1[0]["slot_row"], "park_code": ops1[0]["park_code"]}]},
            )
            reconcile_reservations(db, "2027-01")
            closed = close_monthly_workflow(db, "2027-01")
            self.assertTrue(closed["ok"], closed)
            # 月締め後は更新操作がロックされる
            self.assertFalse(record_win_confirmation(db, "2027-01", w_uid, status="skipped")["ok"])
            self.assertFalse(record_evening_op_outcome(db, "2027-01", ops1[0]["op_uid"], outcome="stopped")["ok"])

    def test_16_priority_abc_incomplete_lists_protected_wins_and_stop_boundaries(self):
        """重要監査A/B/C: 不完全一覧の既存状態保護、当選保護・明示落選確認、送信開始直後停止のunknown保護。"""
        d_dec10 = datetime.date(2026, 12, 10)
        with tempfile.TemporaryDirectory() as tmp:
            db = LocalDatabase(Path(tmp) / "test.db")
            _seed_jan2027_4evening_1night(db, "2027-01", today=d_dec10)

            # Priority C: 送信開始後、op1だけ sendLotApply 直前(submitting)へ進めた状態で停止すると
            # op1 は unknown へ保護され、未送信の op2 は stopped になる。さらに同アカウントの再送も抑止される。
            run1 = start_evening_submission(db, "2027-01", today=d_dec10)
            self.assertTrue(run1["ok"], run1)
            exec_id = run1["execution_id"]
            aoki_ops = sorted(
                [o for o in run1["queued_ops"] if o["user_id"] == "1001"],
                key=lambda r: int(r["pref_index"]),
            )
            self.assertEqual(len(aoki_ops), 2)
            db.mark_op_attempt_submitting(aoki_ops[0]["op_uid"], exec_id, detail="sendLotApply 実行中")
            stop_res = mark_evening_ops_stopped(db, "2027-01", unresolved_as="stopped", execution_id=exec_id)
            self.assertTrue(stop_res["ok"])
            op0_after = db.get_workflow_op(aoki_ops[0]["op_uid"])
            op1_after = db.get_workflow_op(aoki_ops[1]["op_uid"])
            self.assertEqual(op0_after["status"], "unknown")
            self.assertEqual(op1_after["status"], "stopped")

            run2 = start_evening_submission(db, "2027-01", resume_only=True, today=d_dec10)
            queued_ids = {o["op_uid"] for o in run2.get("queued_ops", [])}
            self.assertNotIn(aoki_ops[0]["op_uid"], queued_ids)
            self.assertNotIn(aoki_ops[1]["op_uid"], queued_ids)

            # 全枠 matched にしたうえで Priority A を検証（再取得失敗でも matched を維持し見送り対象にしない）
            all_ops = get_step4_state(db, "2027-01", today=d_dec10)["ops"]
            for op in all_ops:
                db.upsert_workflow_op(op["op_uid"], op["plan_id"], "2027-01", phase="evening", status="matched")
            save_site_observations(
                db,
                "2027-01",
                "applied_list",
                {"1001": {"fetch_status": "failed", "records": [], "error_detail": "取得失敗"}},
            )
            st5 = reconcile_evening_applications(db, "2027-01")["state"]
            self.assertEqual(st5["summary"]["missing_count"], 0)
            aoki_matched = [o for o in st5["matched_ops"] if o["user_id"] == "1001"]
            self.assertEqual(len(aoki_matched), 2)
            self.assertTrue(all(o.get("recheck_fetch_failed") for o in aoki_matched))

            # Priority B: 当選表のみで 0件なら unconfirmed、明示的 confirm_lottery_loss で lose 化
            keep_evening_without_changes(db, "2027-01")
            save_site_observations(
                db,
                "2027-01",
                "elect",
                {
                    "1001": {"fetch_status": "ok", "records": [
                        {"play_date": aoki_ops[0]["play_date"], "slot_row": aoki_ops[0]["slot_row"], "park_code": aoki_ops[0]["park_code"]}
                    ]},
                    "1002": {"fetch_status": "ok", "records": []},
                    "1003": {"fetch_status": "ok", "records": []},
                    "1004": {"fetch_status": "ok", "records": []},
                },
            )
            st8 = reconcile_lottery_outcomes(db, "2027-01")["state"]
            self.assertEqual(st8["summary"]["won_count"], 1)
            self.assertEqual(st8["summary"]["lose_count"], 0)
            self.assertGreaterEqual(st8["summary"]["unconfirmed_count"], 7)

            # 非保護 unconfirmed 枠を手動で落選確認できる
            unconf_uid = st8["unconfirmed_outcomes"][0]["outcome_uid"]
            conf_loss = confirm_lottery_loss(db, "2027-01", unconf_uid)
            self.assertTrue(conf_loss["ok"], conf_loss)
            self.assertEqual(conf_loss["state"]["summary"]["lose_count"], 1)

            # 当選枠を確定(予約番号入力済み)にした後、当選一覧が空になっても confirm_status / reservation_no を保持して保護する
            win_uid = st8["won_outcomes"][0]["outcome_uid"]
            toggle_win_selection(db, "2027-01", win_uid, "confirm")
            record_win_confirmation(
                db,
                "2027-01",
                win_uid,
                status="confirmed",
                purpose="部活練習",
                people_count=6,
                reservation_no="R-PROTECT-1",
            )
            save_site_observations(db, "2027-01", "elect", {"1001": {"fetch_status": "ok", "records": []}})
            st8_after = reconcile_lottery_outcomes(db, "2027-01")["state"]
            protected_row = next(o for o in st8_after["outcomes"] if o["outcome_uid"] == win_uid)
            self.assertEqual(protected_row["outcome_status"], "unconfirmed")
            self.assertEqual(protected_row["confirm_status"], "confirmed")
            self.assertEqual(protected_row["reservation_no"], "R-PROTECT-1")
            self.assertFalse(confirm_lottery_loss(db, "2027-01", win_uid)["ok"])

            # 保護中でも Step 10/11 に残り、reserve 一致で won + verified_reserved へ戻る
            self.assertEqual(len(get_step10_state(db, "2027-01")["items"]), 1)
            save_site_observations(
                db,
                "2027-01",
                "reserve",
                {"1001": [{"play_date": aoki_ops[0]["play_date"], "slot_row": aoki_ops[0]["slot_row"], "park_code": aoki_ops[0]["park_code"], "application_no": "R-PROTECT-1"}]},
            )
            st11 = reconcile_reservations(db, "2027-01")["state"]
            self.assertEqual(st11["summary"]["verified_count"], 1)
            restored = next(o for o in get_step8_state(db, "2027-01")["outcomes"] if o["outcome_uid"] == win_uid)
            self.assertEqual(restored["outcome_status"], "won")

    def test_17_medium_audit_and_ux_fixes(self):
        """中優先4件(M1-M4)とUX7件(U1-U7)の回帰検証。"""
        import os
        from types import SimpleNamespace
        from unittest.mock import patch
        from core.court_allocation import apply_step3_recalculation, mutate_step3_allocation
        from core.court_planning import (
            bulk_add_wed_fri_events,
            delete_plan_event,
            fill_empty_recommended_votes,
            get_step2_state,
            update_plan_event,
        )
        from launcher_core.constants import SETTINGS_DEFAULTS
        from launcher_core.demo_mode import DemoWebLauncherAPI
        from launcher_core.run_context import build_run_confirmation, resolve_run_context
        from launcher_core.web_api import WebLauncherAPI

        d_dec10 = datetime.date(2026, 12, 10)
        d_dec17 = datetime.date(2026, 12, 17)

        # --- M1, M3, M4, U3, U4, U5, U6 ---
        with tempfile.TemporaryDirectory() as tmp, patch("core.account_management.today_jst", return_value=d_dec10):
            db_path = Path(tmp) / "test.db"
            db = LocalDatabase(db_path)
            _seed_jan2027_4evening_1night(db, "2027-01", today=d_dec10)

            # U4: 実行確認サマリーに「月・フェーズ・版 / 人数・票数」「N票を申し込む」と対象者一覧が出る
            settings = {**SETTINGS_DEFAULTS, "storage_mode": "sqlite", "db_path": str(db_path)}
            ctx4 = resolve_run_context(
                settings,
                "tools/抽選申し込み.py",
                3,
                target_ym="2027-01",
                alloc_phase="evening",
                workflow_strict=True,
                alloc_version="1",
                workflow_step="step4",
                today=d_dec10,
            )
            self.assertTrue(ctx4["ok"], ctx4)
            conf4 = build_run_confirmation("抽選申し込み", settings, ctx4, db=db)
            self.assertIn("2027年1月・夕方・第1版", conf4["summary"][0])
            self.assertIn("4人・8票", conf4["summary"][0])
            self.assertTrue(any("同時起動ブラウザ数" in line for line in conf4["summary"]))
            self.assertEqual(conf4["confirm_label"], "8票を申し込む")
            self.assertEqual(len(conf4["details"]), 8)

            # U5: 手動「開始記録のみ作成」中は自動実行を拒否し、手動実行IDを再利用しない
            man_res = start_evening_submission(db, "2027-01", mode="manual", today=d_dec10)
            self.assertTrue(man_res["ok"], man_res)
            self.assertTrue(man_res["execution_id"].startswith("evman-"))
            st4_man = get_step4_state(db, "2027-01", today=d_dec10)
            self.assertTrue(st4_man["has_manual_sending"])
            self.assertFalse(st4_man["can_run_auto_tool"])
            blocked_auto = resolve_run_context(
                settings,
                "tools/抽選申し込み.py",
                3,
                target_ym="2027-01",
                alloc_phase="evening",
                workflow_strict=True,
                today=d_dec10,
            )
            self.assertFalse(blocked_auto["ok"])
            self.assertIn("手動記録中", blocked_auto["title"])

            # 途中停止を挟んで元に戻し、全枠 matched 化する
            mark_evening_ops_stopped(db, "2027-01", unresolved_as="stopped", execution_id=man_res["execution_id"])
            ops = get_step4_state(db, "2027-01", today=d_dec10)["ops"]
            for o in ops:
                db.upsert_workflow_op(o["op_uid"], o["plan_id"], "2027-01", phase="evening", status="matched")

            # M1: matched の枠は通常変更・見送り不可、理由あり記録訂正のみ履歴付きで許可
            target_op = ops[0]
            self.assertFalse(record_evening_op_outcome(db, "2027-01", target_op["op_uid"], outcome="skipped")["ok"])
            self.assertFalse(record_unapplied_skip(db, "2027-01", target_op["op_uid"])["ok"])
            corr = record_evening_op_outcome(
                db,
                "2027-01",
                target_op["op_uid"],
                outcome="unknown",
                allow_matched_correction=True,
                correction_reason="一覧見間違いのため再照合へ戻す",
            )
            self.assertTrue(corr["ok"], corr)
            attempts = db.list_op_attempts(target_op["op_uid"])
            self.assertTrue(any(a["mode"] == "correction" for a in attempts))
            # テストのため matched へ戻す
            db.upsert_workflow_op(target_op["op_uid"], target_op["plan_id"], "2027-01", phase="evening", status="matched", last_error="")

            # M3: 1月分の夜追加を 12/10 に承認後、12/17 では期間外として開始・実行を拒否する（照合は許可）
            night_add_ok = create_or_toggle_night_proposal(
                db, "2027-01", action_type="add", user_id="1005", play_date="2027-01-13", slot_row=5, park_code="sarue"
            )
            self.assertTrue(night_add_ok["ok"], night_add_ok)
            app_res = approve_night_changes(db, "2027-01", acknowledge_shortage=True, acknowledge_low_votes=True)
            self.assertTrue(app_res["ok"], app_res)

            st7_dec17 = get_step7_state(db, "2027-01", today=d_dec17)
            self.assertFalse(st7_dec17["in_application_window"])
            self.assertFalse(st7_dec17["can_start_submission"])
            self.assertTrue(len(st7_dec17["blockers"]) >= 1)
            self.assertFalse(start_night_submission(db, "2027-01", today=d_dec17)["ok"])
            self.assertFalse(
                resolve_run_context(
                    settings,
                    "tools/抽選申し込み.py",
                    3,
                    target_ym="2027-01",
                    alloc_phase="night",
                    workflow_strict=True,
                    today=d_dec17,
                )["ok"]
            )
            # 照合だけは期間外でも動作する
            self.assertTrue(reconcile_night_changes(db, "2027-01")["ok"])

            # 12/10 に戻して Step 8〜11 まで進める
            u1_ops = [o for o in ops if o["user_id"] == "1001"]
            self.assertEqual(len(u1_ops), 2)
            night_op = [o for o in get_step7_state(db, "2027-01", today=d_dec10)["ops"] if o["op_type"] == "night_add"][0]
            db.upsert_workflow_op(night_op["op_uid"], night_op["plan_id"], "2027-01", phase="night", status="matched")
            save_site_observations(
                db,
                "2027-01",
                "elect",
                {
                    "1001": {
                        "fetch_status": "ok",
                        "records": [
                            {"play_date": u1_ops[0]["play_date"], "slot_row": u1_ops[0]["slot_row"], "park_code": u1_ops[0]["park_code"]},
                            {"play_date": u1_ops[1]["play_date"], "slot_row": u1_ops[1]["slot_row"], "park_code": u1_ops[1]["park_code"]},
                        ],
                    },
                    "1002": {"fetch_status": "ok", "records": [], "loss_confirmed": True},
                    "1003": {"fetch_status": "ok", "records": [], "loss_confirmed": True},
                    "1004": {"fetch_status": "ok", "records": [], "loss_confirmed": True},
                    "1005": {"fetch_status": "ok", "records": [], "loss_confirmed": True},
                },
            )
            st8 = reconcile_lottery_outcomes(db, "2027-01")["state"]
            self.assertEqual(len(st8["won_outcomes"]), 2)
            w0, w1 = st8["won_outcomes"][0], st8["won_outcomes"][1]
            toggle_win_selection(db, "2027-01", w0["outcome_uid"], "confirm")
            toggle_win_selection(db, "2027-01", w1["outcome_uid"], "confirm")
            record_win_confirmation(db, "2027-01", w0["outcome_uid"], status="confirmed", purpose="部活", people_count=6, reservation_no="R-1")
            save_site_observations(db, "2027-01", "reserve", {"1001": []})
            reconcile_reservations(db, "2027-01")

            # U6: 2件中1件だけ確定で残り1件が未記録なら resume summary は Step 10 の残り件数を優先案内する
            r_u6 = get_monthly_resume_summary(db, "2027-01", today=d_dec10)
            self.assertEqual(r_u6["current_step"], 10)
            self.assertIn("残り1件を記録", r_u6["cta_label"])
            self.assertFalse(close_monthly_workflow(db, "2027-01")["ok"])

            # 2件目も確定＋予約一致して月締め
            record_win_confirmation(db, "2027-01", w1["outcome_uid"], status="confirmed", purpose="部活", people_count=6, reservation_no="R-2")
            save_site_observations(
                db,
                "2027-01",
                "reserve",
                {
                    "1001": [
                        {"play_date": w0["play_date"], "slot_row": w0["slot_row"], "park_code": w0["park_code"], "application_no": "R-1"},
                        {"play_date": w1["play_date"], "slot_row": w1["slot_row"], "park_code": w1["park_code"], "application_no": "R-2"},
                    ]
                },
            )
            reconcile_reservations(db, "2027-01")
            self.assertTrue(close_monthly_workflow(db, "2027-01")["ok"])

            # M4: 月締め後は ①②③ すべての変更が拒否され、計画票は増えない（翌月 2027-02 は編集可能）
            ev2_before = get_step2_state(db, "2027-01", today=d_dec10)
            first_ev = ev2_before["events"][0]
            self.assertTrue(ev2_before["month_closed"])
            self.assertEqual(ev2_before["summary"]["planned_evening_votes"], 8)
            with self.assertRaises(ValueError):
                set_monthly_account_flags(db, "2027-01", "1001", reserve_for_night=True, today=d_dec10)
            self.assertFalse(set_slot_planned_votes(db, "2027-01", first_ev["play_date"], first_ev["selected_park_code"], 5, 5)["ok"])
            self.assertFalse(add_plan_event(db, "2027-01", play_date="2027-01-20", selected_park_code="sarue")["ok"])
            self.assertFalse(update_plan_event(db, "2027-01", first_ev["id"], desired_courts_17=2)["ok"])
            self.assertFalse(delete_plan_event(db, "2027-01", first_ev["id"])["ok"])
            self.assertFalse(bulk_add_wed_fri_events(db, "2027-01")["ok"])
            self.assertFalse(fill_empty_recommended_votes(db, "2027-01")["ok"])
            self.assertFalse(save_park_counts_for_month(db, "2027-01", "evening", [])["ok"])
            self.assertFalse(commit_step2_handoff(db, "2027-01", today=d_dec10)["ok"])
            self.assertFalse(mutate_step3_allocation(db, "2027-01", {"op": "remove", "user_id": "1001", "pref_index": 2})["ok"])
            self.assertFalse(apply_step3_recalculation(db, "2027-01", today=d_dec10)["ok"])
            self.assertFalse(commit_step3_handoff(db, "2027-01", today=d_dec10)["ok"])
            self.assertEqual(get_step2_state(db, "2027-01", today=d_dec10)["summary"]["planned_evening_votes"], 8)

            # 翌月 2027-02 はまだ編集できる
            self.assertTrue(add_plan_event(db, "2027-02", play_date="2027-02-03", selected_park_code="sarue")["ok"])

        # --- U2 & U3: Step ② 空欄判定・Step ③ 再計算増減案内 ---
        with tempfile.TemporaryDirectory() as tmp, patch("core.account_management.today_jst", return_value=d_dec10):
            db = LocalDatabase(Path(tmp) / "test_u23.db")
            _seed_jan2027_4evening_1night(db, "2027-01", today=d_dec10)
            # 光が丘 1/13 は既定で 4票(17時:2, 19時:2)。1/15 は空き枠を作って未入力を作る
            add_plan_event(db, "2027-01", play_date="2027-01-20", selected_park_code="hikari", desired_courts_17=1, desired_courts_19=1)
            res_u2 = get_monthly_resume_summary(db, "2027-01", today=d_dec10)
            self.assertEqual(res_u2["current_step"], 2)
            self.assertNotEqual(res_u2["step_statuses"]["2"], "done")
            self.assertIn("未入力", res_u2["cta_label"])

            # 計画を +2 票増やす（合計10票）と ③ に recalc_guidance が表示される
            set_slot_planned_votes(db, "2027-01", "2027-01-20", "hikari", 5, 1)
            set_slot_planned_votes(db, "2027-01", "2027-01-20", "hikari", 6, 1)
            commit_step2_handoff(db, "2027-01", today=d_dec10)
            st3_u3 = get_step3_state(db, "2027-01", auto_init=False, today=d_dec10)
            self.assertTrue(st3_u3["recalc_guidance"]["needs_recalc_action"])
            self.assertEqual(st3_u3["recalc_guidance"]["delta_votes"], 2)
            self.assertIn("2票 増えました", st3_u3["recalc_guidance"]["message"])

        # --- U1 & M2 & U7: 設定保持エラー区別 / 完了通知の実行元固定 / 仮データ両公園取得 ---
        with tempfile.TemporaryDirectory() as tmp:
            demo = DemoWebLauncherAPI(reset=True, demo_root=tmp)
            # U1: 未設定時と読込エラー時を区別し、後者では設定を保持する
            api = WebLauncherAPI()
            api.settings = {**SETTINGS_DEFAULTS, "storage_mode": "sqlite", "db_path": str(Path(tmp) / "wapi.db"), "roster_tab_name": ""}
            unconf = api.sync_fixed_roster("2027-01")
            self.assertFalse(unconf["ok"])
            self.assertEqual(unconf.get("error_code"), "not_configured")

            api._db().save_roster_sync_config(spreadsheet_id="sheet-1", tab_name="固定名簿", last_error="")
            with patch("launcher_core.web_api.sync_fixed_roster_sheet", side_effect=PermissionError("403 forbidden")):
                perm_err = api.sync_fixed_roster("2027-01")
            self.assertFalse(perm_err["ok"])
            self.assertEqual(perm_err.get("error_code"), "sync_error")
            self.assertTrue(perm_err.get("keep_config"))
            self.assertEqual(api._db().get_roster_sync_config()["tab_name"], "固定名簿")

            # M2: _on_tool_finished が起動時の workflowStep を返す
            dispatched = []
            api._dispatch_js = lambda js: dispatched.append(js)
            api._active_run_meta = {
                "filename": "tools/申し込み内容確認.py",
                "target_ym": "2027-01",
                "alloc_phase": "evening",
                "workflow_strict": True,
                "execution_id": "",
                "workflow_step": "step5",
            }
            api._on_tool_finished("申し込み内容確認", "tools/申し込み内容確認.py", 0)
            self.assertTrue(any('"workflowStep": "step5"' in js and '"allocPhase": "evening"' in js for js in dispatched))

            # U7: 仮データモードで公園未選択のまま申込数を取得しても、猿江・光が丘の両方に数値が入る
            demo.sync_fixed_roster("2027-01")
            demo.add_step2_event("2027-01", {"play_date": "2027-01-06"})
            demo._sim_fetch_counts("2027-01", "evening")
            st2_demo = demo.get_step2_state("2027-01")
            slot5 = st2_demo["events"][0]["slots"]["5"]
            self.assertEqual(slot5["comparisons"]["sarue"]["status"], "ok")
            self.assertEqual(slot5["comparisons"]["hikari"]["status"], "ok")
            self.assertEqual(slot5["comparisons"]["toneri"]["status"], "unavailable")


if __name__ == "__main__":
    unittest.main(verbosity=2)

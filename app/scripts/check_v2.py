"""v2 ローカルDB・計画計算・自動割り振り・I/O・当選確定安全ガード・アップデーターのオフライン検証。"""

import calendar
import datetime
import hashlib
import importlib
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace

APP_DIR = Path(__file__).resolve().parents[1]
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from core.import_export import (
    export_rows_to_csv,
    import_accounts_from_csv,
    import_accounts_from_xlsx,
    select_latest_roster_tab,
)
from core.local_db import LocalDatabase
from core.lottery_progress import LotteryProgressTracker, SimpleProgressTracker
from core.planner import (
    auto_allocate_plan,
    calculate_required_votes,
    date_to_grid_position,
    evaluate_plan,
)
from core.storage import LocalCountsStorageClient, LocalDBStorageClient
from launcher_core.updater import (
    is_newer_version,
    parse_release_payload,
    parse_version,
    verify_sha256,
)
from tool_registry import get_output_header


class LocalDatabaseChecks(unittest.TestCase):
    def test_schema_crud_and_backup_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.db"
            backup_path = Path(tmp) / "backup.db"
            db = LocalDatabase(db_path)

            info = db.check_integrity()
            self.assertTrue(info["ok"])
            self.assertGreaterEqual(len(db.list_parks()), 4)

            db.upsert_account("10000001", owner_name="田中", password="secret", active=1, reserve_for_night=0)
            db.upsert_account("10000002", owner_name="佐藤", active=1, reserve_for_night=1)
            self.assertEqual(len(db.list_accounts()), 2)
            self.assertEqual(db.get_password_map(), {"10000001": "secret"})

            db.backup_to(backup_path)
            db.delete_account("10000001")
            self.assertEqual(len(db.list_accounts()), 1)

            db.restore_from(backup_path)
            self.assertEqual(len(db.list_accounts()), 2)
            self.assertEqual(db.get_account("10000001")["owner_name"], "田中")

            db.clear_accounts()
            self.assertEqual(len(db.list_accounts()), 0)


class CalendarRoundTripChecks(unittest.TestCase):
    def test_grid_position_round_trips_all_days_normal_and_leap_year(self):
        apply_mod = importlib.import_module("tools.抽選申し込み")
        browser_cls = apply_mod.LotteryBrowser
        for year in (2026, 2028):
            for month in range(1, 13):
                month_days = calendar.monthrange(year, month)[1]
                for day in range(1, month_days + 1):
                    d = datetime.date(year, month, day)
                    week_offset, col_index = date_to_grid_position(d)
                    self.assertTrue(1 <= col_index <= 7, f"{d}: col={col_index}")
                    reconstructed = browser_cls.expected_day_from_grid_position(
                        week_offset, col_index, month_days
                    )
                    self.assertEqual(reconstructed, day, f"Mismatch on {d}")


class PlannerAndAllocationChecks(unittest.TestCase):
    def test_vote_calculations_evening_and_night(self):
        res1 = calculate_required_votes(11, 3, 8, min_votes=0, extra_buffer=0)
        self.assertEqual(res1["recommended_votes"], 7)

        res_floor3 = calculate_required_votes(0, 3, 8, min_votes=0, extra_buffer=0)
        self.assertEqual(res_floor3["base_votes"], 3)
        self.assertEqual(res_floor3["recommended_votes"], 3)

        res_floor1 = calculate_required_votes(0, 1, 8, min_votes=0, extra_buffer=0)
        self.assertEqual(res_floor1["recommended_votes"], 1)

        res_min = calculate_required_votes(2, 3, 8, min_votes=0, extra_buffer=1)
        self.assertEqual(res_min["base_votes"], 3)
        self.assertEqual(res_min["recommended_votes"], 4)

        res_zero = calculate_required_votes(20, 0, 8, min_votes=3, extra_buffer=2)
        self.assertEqual(res_zero["recommended_votes"], 0)

        with tempfile.TemporaryDirectory() as tmp:
            db = LocalDatabase(Path(tmp) / "p.db")
            plan = db.get_or_create_plan("2026-12")
            db.upsert_account("u1", active=1)
            db.upsert_plan_day(
                plan["id"],
                "2026-12-16",
                desired_courts_17=3,
                desired_courts_19=1,
                min_votes_17=3,
                min_votes_19=2,
                selected_park_code="sarue",
                evening_sarue_17=10,
                evening_sarue_19=14,
                evening_votes_17=10,
                evening_votes_19=2,
                night_sarue_17=12,
                night_sarue_19=25,
            )
            ev = evaluate_plan(
                plan,
                db.list_plan_days(plan["id"]),
                db.get_parks_by_code(),
                db.list_accounts(),
            )
            day = ev["days"][0]
            self.assertEqual(day["evening_calc"]["sarue_17"]["recommended_votes"], 6)
            # night_sarue_17=12, evening_votes_17=10 -> other=2 -> required=3 -> diff=-7 (negative warning)
            self.assertTrue(day["night_calc"]["selected_17"]["negative_warning"])
            self.assertEqual(day["night_calc"]["selected_17"]["recommended_extra"], 0)
            # night_sarue_19=25, evening_votes_19=2 -> other=23 -> 23*1/7=3.29 -> 4 -> diff=+2
            self.assertEqual(day["night_calc"]["selected_19"]["recommended_extra"], 2)

    def test_auto_allocate_constraints_locks_and_night_phase(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = LocalDatabase(Path(tmp) / "alloc.db")
            plan = db.update_plan("2026-12", night_reserve_accounts=2)
            # 6 eligible + 3 ineligible = 9 accounts
            for i in range(1, 7):
                db.upsert_account(f"1000000{i}", active=1, reserve_for_night=(1 if i >= 5 else 0))
            db.upsert_account("inactive1", active=0)
            db.upsert_account("penalty1", active=1, penalty_status="一時停止期間中：2026/12/01～2026/12/31")
            db.upsert_account("expired1", active=1, expiry_date="2020/01/01")

            db.upsert_plan_day(
                plan["id"],
                "2026-12-16",
                selected_park_code="sarue",
                evening_votes_17=3,
                evening_votes_19=2,
                night_extra_votes_17=2,
                night_extra_votes_19=0,
            )
            db.upsert_plan_day(
                plan["id"],
                "2026-12-18",
                selected_park_code="hikari",
                evening_votes_17=2,
                evening_votes_19=0,
                night_extra_votes_17=1,
                night_extra_votes_19=0,
            )

            parks = db.get_parks_by_code()
            days = db.list_plan_days(plan["id"])
            accounts = db.list_accounts()

            # Pre-lock 10000001 pref 1 on 2026-12-16 17-19
            w, c = date_to_grid_position("2026-12-16")
            locked_seed = [{
                "user_id": "10000001",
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
            }]
            db.replace_allocations(plan["id"], locked_seed, preserve_locked=False)

            ev_res = auto_allocate_plan(
                plan,
                days,
                parks,
                accounts,
                db.list_allocations(plan["id"]),
                phase="evening",
                reference_date=datetime.date(2026, 12, 9),
            )
            self.assertEqual(ev_res["warnings"], [])
            db.replace_allocations(plan["id"], ev_res["allocations"], preserve_locked=True, phase="evening")

            ev_allocs = db.list_allocations(plan["id"], phase="evening")
            self.assertEqual(len(ev_allocs), 7)
            # Ineligible never assigned, night-reserved 5 & 6 untouched in evening
            assigned_users = {a["user_id"] for a in ev_allocs}
            self.assertTrue(assigned_users.isdisjoint({"inactive1", "penalty1", "expired1", "10000005", "10000006"}))
            # No duplicate (user_id, play_date, slot_row)
            slot_pairs = [(a["user_id"], a["play_date"], a["slot_row"]) for a in ev_allocs]
            self.assertEqual(len(slot_pairs), len(set(slot_pairs)))
            # Locked allocation preserved
            u1_p1 = [a for a in ev_allocs if a["user_id"] == "10000001" and a["pref_index"] == 1][0]
            self.assertEqual(u1_p1["locked"], 1)

            # Night phase allocates 3 additional votes into reserved accounts
            nt_res = auto_allocate_plan(
                plan,
                days,
                parks,
                accounts,
                db.list_allocations(plan["id"]),
                phase="night",
                reference_date=datetime.date(2026, 12, 9),
            )
            self.assertEqual(nt_res["warnings"], [])
            db.replace_allocations(plan["id"], nt_res["allocations"], preserve_locked=True, phase="night")
            all_allocs = db.list_allocations(plan["id"])
            self.assertEqual(len(all_allocs), 10)
            all_slot_pairs = [(a["user_id"], a["play_date"], a["slot_row"]) for a in all_allocs]
            self.assertEqual(len(all_slot_pairs), len(set(all_slot_pairs)))


class StorageAdapterChecks(unittest.TestCase):
    def test_apply_and_limit_storage_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "storage.db"
            db = LocalDatabase(db_path)
            db.upsert_account("u1")
            db.upsert_account("u2")
            plan = db.get_or_create_plan("2026-12")
            db.replace_allocations(
                plan["id"],
                [
                    {
                        "user_id": "u1",
                        "pref_index": 1,
                        "phase": "evening",
                        "play_date": "2026-12-16",
                        "slot_row": 5,
                        "park_code": "sarue",
                        "bname": "1301040",
                        "iname": "10400030",
                        "week_offset": 2,
                        "col_index": 2,
                        "locked": 0,
                    },
                    {
                        "user_id": "u1",
                        "pref_index": 2,
                        "phase": "night",
                        "play_date": "2026-12-18",
                        "slot_row": 6,
                        "park_code": "hikari",
                        "bname": "1301190",
                        "iname": "11900050",
                        "week_offset": 2,
                        "col_index": 4,
                        "locked": 0,
                    },
                ],
                preserve_locked=False,
            )

            cfg_night = SimpleNamespace(
                db_path=db_path,
                target_ym="2026-12",
                alloc_phase="night",
                delete_progress_sheet=True,
            )
            client = LocalDBStorageClient(
                cfg_night,
                get_output_header("tools/抽選申し込み.py"),
                tool_key="apply",
                db=db,
            )
            rows = client.read_input_rows()
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0][:6], ["u1", "", "", "", "", ""])
            self.assertEqual(rows[0][6:], ["2", "4", "6", "1301190", "11900050"])

            tracker = LotteryProgressTracker(client, get_output_header("tools/抽選申し込み.py"), lambda e: e or "")
            tracker.append_progress("u1", 2, "DONE", "光 12/18 19:00-21:00", "", 1)
            tracker.flush_progress_to_output({"u1": 1})
            tracker.load_done_entries()
            self.assertTrue(tracker.is_done("u1", 2))

            # Limit tool syncs back to accounts table
            limit_client = LocalDBStorageClient(
                cfg_night,
                get_output_header("tools/アカウント期限確認.py"),
                tool_key="limit",
                db=db,
            )
            simple_tracker = SimpleProgressTracker(limit_client, get_output_header("tools/アカウント期限確認.py"))
            simple_tracker.append_progress(1, ["u1", "一時停止期間中：2026/12/01～2026/12/20", "2027/05/01"])
            simple_tracker.flush_progress_to_output({"u1": 1})
            acc = db.get_account("u1")
            self.assertEqual(acc["expiry_date"], "2027/05/01")
            self.assertIn("一時停止期間中", acc["penalty_status"])

    def test_counts_storage_client(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "counts.db"
            db = LocalDatabase(db_path)
            db.upsert_account("u1", password="pw1", active=1)
            plan = db.get_or_create_plan("2026-12")
            db.upsert_plan_day(plan["id"], "2026-12-16")
            cfg = SimpleNamespace(db_path=db_path, target_ym="2026-12", password="pw_common")
            counts_client = LocalCountsStorageClient(cfg, db=db)
            uid, pw = counts_client.get_login_info()
            self.assertEqual((uid, pw), ("u1", "pw1"))
            ev_dates, nt_dates = counts_client.get_target_dates("both")
            self.assertEqual(ev_dates, ["2026-12-16"])
            counts_client.save_counts(
                "evening",
                ev_dates,
                nt_dates,
                {"12/16_1700": 12, "12/16_1900": 20},
                {"12/16_1700": 4, "12/16_1900": 8},
                "取得不可",
            )
            day = db.list_plan_days(plan["id"])[0]
            self.assertEqual(day["evening_sarue_17"], 12)
            self.assertEqual(day["evening_hikari_19"], 8)


class ImportExportChecks(unittest.TestCase):
    def test_xlsx_csv_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            xlsx_path = tmp_dir / "accounts.xlsx"
            with zipfile.ZipFile(xlsx_path, "w") as zf:
                zf.writestr(
                    "xl/sharedStrings.xml",
                    '<?xml version="1.0" encoding="UTF-8"?>'
                    '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                    "<si><t>会員番号</t></si><si><t>名義人</t></si>"
                    "<si><t>10000010</t></si><si><t>山田</t></si>"
                    "</sst>",
                )
                zf.writestr(
                    "xl/worksheets/sheet1.xml",
                    '<?xml version="1.0" encoding="UTF-8"?>'
                    '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                    "<sheetData>"
                    '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>'
                    '<row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2" t="s"><v>3</v></c></row>'
                    "</sheetData></worksheet>",
                )

            db = LocalDatabase(tmp_dir / "ie.db")
            res = import_accounts_from_xlsx(db, xlsx_path)
            self.assertEqual(res["imported"], 1)
            self.assertEqual(db.get_account("10000010")["owner_name"], "山田")

            csv_path = tmp_dir / "out.csv"
            export_rows_to_csv(csv_path, ["会員番号", "名義人"], [["10000011", "鈴木"]])
            res2 = import_accounts_from_csv(db, csv_path)
            self.assertEqual(res2["imported"], 1)
            self.assertEqual(db.get_account("10000011")["owner_name"], "鈴木")

    def test_select_latest_roster_tab(self):
        self.assertEqual(
            select_latest_roster_tab(["2026.10", "2026.12", "2027.1", "4月確定2026"]),
            "2027.1",
        )
        self.assertIsNone(select_latest_roster_tab(["4月確定2026", "まとめ"]))


class ConfirmWinAndUpdaterChecks(unittest.TestCase):
    def test_confirm_win_safety_guard_and_capture(self):
        mod = importlib.import_module("tools.当選確定")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            mode, sel = mod.validate_confirm_win_runtime("capture")
            self.assertEqual((mode, sel), ("capture", None))

            missing = tmp_dir / "missing.json"
            with self.assertRaisesRegex(RuntimeError, "confirm_win_selectors.json"):
                mod.validate_confirm_win_runtime("execute", missing)

            unverified = tmp_dir / "unverified.json"
            unverified.write_text(json.dumps({"verified": False}), encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "未検証"):
                mod.validate_confirm_win_runtime("execute", unverified)

            verified = tmp_dir / "verified.json"
            verified.write_text(
                json.dumps({
                    "verified": True,
                    "confirm_button_selector": "button.confirm",
                    "completion_text": "予約が完了しました",
                }),
                encoding="utf-8",
            )
            mode2, sel2 = mod.validate_confirm_win_runtime("execute", verified)
            self.assertEqual(mode2, "execute")
            self.assertEqual(sel2["completion_text"], "予約が完了しました")

            browser = object.__new__(mod.ConfirmWinBrowser)
            browser.driver = SimpleNamespace(
                page_source='<table class="table sp-block-table"><tr><th>施設</th><th>日付</th><th>時間</th></tr>'
                '<tr><td>猿江恩賜公園</td><td>12月16日</td><td>17:00-19:00</td></tr></table>'
            )
            browser.go_elect_list_page = lambda: None
            browser.capture_dom_snapshot = lambda uid: tmp_dir / f"win_dom_{uid}.html"
            out = mod.process_confirm_win_account(browser, "u1", mode="capture")
            self.assertEqual(out[0][0], "u1")
            self.assertEqual(out[0][4], "CAPTURED")

    def test_updater_version_manifest_and_sha256(self):
        self.assertEqual(parse_version("v2.1.3"), (2, 1, 3))
        self.assertTrue(is_newer_version("v2.0.1", "2.0.0"))
        self.assertFalse(is_newer_version("2.0.0", "2.0.0"))

        release = {
            "tag_name": "v2.1.0",
            "body": "機能改善",
            "html_url": "https://github.com/fushu25/softtennis_automation/releases/tag/v2.1.0",
            "assets": [
                {"name": "chussen-tool-macos.zip", "url": "https://api.example/mac"},
                {"name": "chussen-tool-windows.zip", "url": "https://api.example/win"},
            ],
        }
        manifest = {
            "version": "2.1.0",
            "assets": {
                "macos": {"filename": "chussen-tool-macos.zip", "sha256": "abc123"},
                "windows": {"filename": "chussen-tool-windows.zip", "sha256": "def456"},
            },
        }
        mac_info = parse_release_payload(release, manifest, current_version="2.0.0", target_platform="macos")
        self.assertTrue(mac_info["has_update"])
        self.assertEqual(mac_info["download_url"], "https://api.example/mac")
        self.assertEqual(mac_info["sha256"], "abc123")

        with tempfile.TemporaryDirectory() as tmp:
            sample = Path(tmp) / "pkg.zip"
            sample.write_bytes(b"hello-v2")
            digest = hashlib.sha256(b"hello-v2").hexdigest()
            self.assertEqual(verify_sha256(sample, digest), digest)
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                verify_sha256(sample, "0" * 64)


if __name__ == "__main__":
    unittest.main(verbosity=2)

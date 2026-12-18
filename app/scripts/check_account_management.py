"""アカウント管理（固定名簿・紹介者別更新依頼・安全書き戻し）と月次①のオフライン検証。"""

import datetime
import re
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

APP_DIR = Path(__file__).resolve().parents[1]
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from core.account_management import (
    RosterPermissionError,
    RosterWriteUncertainError,
    cancel_renewal_request,
    classify_renewal_status,
    flush_writeback_queue,
    get_monthly_step1_state,
    get_renewal_dashboard,
    mark_renewal_requested,
    record_site_verification,
    set_monthly_account_flags,
    sync_fixed_roster,
)
from core.local_db import LocalDatabase
from core.storage import LocalDBStorageClient
from launcher_core.run_context import resolve_run_context
from launcher_core.settings_store import validate_settings


def _a1_to_rc(a1):
    m = re.fullmatch(r"([A-Za-z]+)(\d+)", str(a1).strip())
    if not m:
        raise ValueError(f"Invalid A1 cell: {a1}")
    col_str, row_str = m.group(1).upper(), m.group(2)
    col = 0
    for ch in col_str:
        col = col * 26 + (ord(ch) - ord("A") + 1)
    return int(row_str) - 1, col - 1


class FakeRosterGateway:
    """テスト用のインメモリ Google Sheets モック。"""

    def __init__(self, title="テスト名簿", tabs=None, permission_denied=False, fail_write_cells=None):
        self.title = title
        self.tabs = dict(tabs or {})
        self.formulas = {}
        self.permission_denied = permission_denied
        self.fail_write_cells = dict(fail_write_cells or {})
        self.writes = []

    def get_spreadsheet_meta(self, spreadsheet_id):
        return {
            "title": self.title,
            "tabs": list(self.tabs.keys()),
        }

    def read_sheet_values_and_formulas(self, spreadsheet_id, tab_name):
        values = [list(r) for r in self.tabs[tab_name]]
        formulas = [list(r) for r in self.formulas.get(tab_name, values)]
        return values, formulas

    def write_cell(self, spreadsheet_id, tab_name, a1_cell, value):
        if self.permission_denied:
            raise RosterPermissionError("HTTP 403 insufficientPermissions")
        mode = self.fail_write_cells.get(a1_cell)
        if mode == "uncertain_after_write":
            self._apply_cell(tab_name, a1_cell, value)
            raise RosterWriteUncertainError("socket timeout after commit")
        if mode == "uncertain_before_write":
            raise RosterWriteUncertainError("connection timeout before commit")
        self._apply_cell(tab_name, a1_cell, value)
        self.writes.append((tab_name, a1_cell, value))

    def _apply_cell(self, tab_name, a1_cell, value):
        r, c = _a1_to_rc(a1_cell)
        rows = self.tabs[tab_name]
        while len(rows) <= r:
            rows.append([])
        while len(rows[r]) <= c:
            rows[r].append("")
        rows[r][c] = str(value)


class AccountManagementTests(unittest.TestCase):
    def test_example_1_fixed_tab_reordered_columns_ignore_staff(self):
        """例1: 翌月タブが増えても固定タブを読み、列順変更と担当者列無視＋先頭0保持が動くこと。"""
        with tempfile.TemporaryDirectory() as tmp:
            db = LocalDatabase(Path(tmp) / "ex1.db")
            gateway = FakeRosterGateway(
                tabs={
                    "2027.2": [["名前", "会員番号", "ペナ", "有効期限"], ["別タブ人", "99999999", "", "2027/01/01"]],
                    "通年固定名簿": [
                        ["担当", "紹介者", "有効期限", "会員番号", "名前", "ペナルティ", "担当者"],
                        ["旧担当A", "紹介X", "2027/03/01", "00123456", "青木 花子", "", "旧担当B"],
                        ["旧担当C", "紹介Y", "2027/02/15", "09876543", "井上 太郎", "一時停止期間中：2026/12/01～2026/12/20", "旧担当D"],
                    ],
                }
            )
            res = sync_fixed_roster(
                db,
                gateway,
                spreadsheet_id="sheet1",
                tab_name="通年固定名簿",
                target_ym="2027-01",
            )
            self.assertEqual(res["tab_name"], "通年固定名簿")
            self.assertEqual(res["diff"]["added"], 2)

            # 列順を変更＋翌月タブ(2027.3)を追加しても設定済み固定タブを読み続け、先頭0と担当者列無視を守る。
            gateway.tabs["2027.3"] = [["名前", "会員番号"], ["別タブ人2", "88888888"]]
            gateway.tabs["通年固定名簿"] = [
                ["名前", "ペナ", "会員番号", "担当者", "紹介者", "期限"],
                ["青木 花子", "", "00123456", "絶対書き換えない", "紹介Z", "2027/03/01"],
            ]
            res2 = sync_fixed_roster(db, gateway, target_ym="2027-01")
            self.assertEqual(res2["tab_name"], "通年固定名簿")
            acc = db.get_account("00123456")
            self.assertEqual(acc["user_id"], "00123456")
            self.assertEqual(acc["referrer"], "紹介Z")
            self.assertEqual(gateway.tabs["通年固定名簿"][1][3], "絶対書き換えない")

    def test_example_2_idempotent_sync_preserves_allocations_and_flags_issues(self):
        """例2: 2回取込で重複せず既存割り振り・個別設定・レガシー移行データを保持し、重複/空欄/消失を区別すること。"""
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "ex2.db"
            # 旧バージョンのDB構造＋既存紹介メモ・割り振りを作成して非破壊マイグレーションを確認
            with sqlite3.connect(db_path) as conn:
                conn.executescript(
                    """
                    CREATE TABLE parks (id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT UNIQUE, name TEXT, bname TEXT, iname TEXT DEFAULT '', total_courts INTEGER DEFAULT 8, counts_enabled INTEGER DEFAULT 0);
                    CREATE TABLE accounts (user_id TEXT PRIMARY KEY, owner_name TEXT DEFAULT '', password TEXT DEFAULT '', active INTEGER DEFAULT 1, reserve_for_night INTEGER DEFAULT 0, penalty_status TEXT DEFAULT '', expiry_date TEXT DEFAULT '', last_checked_at TEXT DEFAULT '', sort_order INTEGER DEFAULT 0, notes TEXT DEFAULT '', updated_at TEXT DEFAULT '');
                    CREATE TABLE monthly_plans (id INTEGER PRIMARY KEY AUTOINCREMENT, target_ym TEXT UNIQUE, target_vote_limit INTEGER DEFAULT 250, night_reserve_accounts INTEGER DEFAULT 15, extra_votes_buffer INTEGER DEFAULT 0, counts_login_user_id TEXT DEFAULT '', counts_login_password TEXT DEFAULT '', created_at TEXT DEFAULT '', updated_at TEXT DEFAULT '');
                    CREATE TABLE plan_days (id INTEGER PRIMARY KEY AUTOINCREMENT, plan_id INTEGER, play_date TEXT, day_type TEXT DEFAULT '', desired_courts_17 INTEGER DEFAULT 3, desired_courts_19 INTEGER DEFAULT 1, min_votes_17 INTEGER DEFAULT 0, min_votes_19 INTEGER DEFAULT 0, selected_park_code TEXT DEFAULT 'sarue', evening_sarue_17 INTEGER, evening_sarue_19 INTEGER, evening_hikari_17 INTEGER, evening_hikari_19 INTEGER, night_sarue_17 INTEGER, night_sarue_19 INTEGER, night_hikari_17 INTEGER, night_hikari_19 INTEGER, evening_votes_17 INTEGER DEFAULT 0, evening_votes_19 INTEGER DEFAULT 0, night_extra_votes_17 INTEGER DEFAULT 0, night_extra_votes_19 INTEGER DEFAULT 0, memo TEXT DEFAULT '', UNIQUE(plan_id, play_date));
                    CREATE TABLE allocations (id INTEGER PRIMARY KEY AUTOINCREMENT, plan_id INTEGER, user_id TEXT REFERENCES accounts(user_id) ON DELETE CASCADE, pref_index INTEGER, phase TEXT DEFAULT 'evening', play_date TEXT, slot_row INTEGER, park_code TEXT, bname TEXT, iname TEXT, week_offset INTEGER, col_index INTEGER, locked INTEGER DEFAULT 0, UNIQUE(plan_id, user_id, pref_index));
                    CREATE TABLE tool_results (id INTEGER PRIMARY KEY AUTOINCREMENT, target_ym TEXT DEFAULT '', tool_key TEXT, user_id TEXT, pref_index INTEGER DEFAULT 0, status TEXT DEFAULT '', col1 TEXT DEFAULT '', col2 TEXT DEFAULT '', col3 TEXT DEFAULT '', col4 TEXT DEFAULT '', col5 TEXT DEFAULT '', col6 TEXT DEFAULT '', row_order INTEGER DEFAULT 0, recorded_at TEXT DEFAULT '');
                    CREATE TABLE tool_progress (id INTEGER PRIMARY KEY AUTOINCREMENT, progress_key TEXT, row_json TEXT);
                    INSERT INTO accounts (user_id, owner_name, password, reserve_for_night, notes) VALUES ('10000001', '佐藤 一郎', 'CustomPass1', 1, '紹介: 高橋 / 担当: 鈴木');
                    INSERT INTO accounts (user_id, owner_name) VALUES ('10000002', '退会 花子');
                    INSERT INTO monthly_plans (target_ym) VALUES ('2027-01');
                    INSERT INTO allocations (plan_id, user_id, pref_index, phase, play_date, slot_row, park_code, bname, iname, week_offset, col_index, locked)
                    VALUES (1, '10000001', 1, 'evening', '2027-01-13', 5, 'sarue', '1301040', '10400030', 1, 2, 1),
                           (1, '10000002', 1, 'evening', '2027-01-13', 5, 'sarue', '1301040', '10400030', 1, 2, 1);
                    """
                )

            db = LocalDatabase(db_path)
            migrated_1 = db.get_account("10000001")
            self.assertEqual(migrated_1["referrer"], "高橋")
            self.assertEqual(migrated_1["notes"], "紹介: 高橋 / 担当: 鈴木")

            gateway = FakeRosterGateway(
                tabs={
                    "固定名簿": [
                        ["名前", "会員番号", "有効期限", "ペナルティ", "紹介者"],
                        ["佐藤 一郎", "10000001", "2027/05/01", "", "高橋"],
                        ["佐藤 一郎(重複)", "10000001", "2027/05/01", "", "高橋"],
                        ["番号空欄さん", "", "2027/05/01", "", "高橋"],
                    ]
                }
            )
            res1 = sync_fixed_roster(db, gateway, spreadsheet_id="s", tab_name="固定名簿", target_ym="2027-01")
            res2 = sync_fixed_roster(db, gateway, target_ym="2027-01")

            self.assertEqual(res1["diff"]["total_loaded"], 1)
            self.assertEqual(res2["diff"]["total_loaded"], 1)
            self.assertEqual(len(db.list_accounts(in_roster_only=True)), 1)

            # 既存割り振り・パスワード・夜温存が両方残っていること（退会者も含め削除しない）
            allocs = db.list_allocations(1)
            self.assertEqual(len(allocs), 2)
            self.assertEqual(db.get_account("10000001")["password"], "CustomPass1")
            self.assertEqual(db.get_account("10000001")["reserve_for_night"], 1)

            # 課題種別の区別: 1回目で重複・空欄・名簿消失を検知し、2回目は新規消失0件で重複増なし
            issue_types_1 = {i["issue_type"] for i in res1["issues"]}
            self.assertEqual(issue_types_1, {"duplicate_id", "blank_id", "removed_from_roster"})
            self.assertEqual(res2["diff"]["removed"], 0)
            self.assertEqual(res2["diff"]["unchanged"], 1)
            self.assertEqual(db.get_account("10000002")["in_roster"], 0)
            self.assertEqual(len(res1["diff"]["affected_allocations"]), 1)
            self.assertEqual(res1["diff"]["affected_allocations"][0]["user_id"], "10000002")

    def test_example_3_renewal_boundaries_and_unregistered_referrer(self):
        """例3: 残り15日/14日/当日/期限切れ/期限不明の境界と紹介者未登録・一時停止中追跡。"""
        ref = datetime.date(2026, 12, 12)
        self.assertEqual(classify_renewal_status("2026/12/27", today=ref)["category"], "ok")
        self.assertEqual(classify_renewal_status("2026/12/26", today=ref)["category"], "due_soon")
        self.assertEqual(classify_renewal_status("2026/12/12", today=ref)["category"], "due_soon")
        self.assertEqual(classify_renewal_status("2026/12/11", today=ref)["category"], "expired")
        self.assertEqual(classify_renewal_status("", today=ref)["category"], "unknown")

        with tempfile.TemporaryDirectory() as tmp:
            db = LocalDatabase(Path(tmp) / "ex3.db")
            db.upsert_account("u15", owner_name="余裕者", expiry_date="2026/12/27", referrer="A")
            db.upsert_account("u14", owner_name="対象14日", expiry_date="2026/12/26", referrer="A", penalty_status="一時停止期間中：2026/12/01～2026/12/20")
            db.upsert_account("u0", owner_name="今日期限", expiry_date="2026/12/12", referrer="")
            db.upsert_account("u_exp", owner_name="昨日切れ", expiry_date="2026/12/11", referrer="B")
            db.upsert_account("u_unk", owner_name="期限不明", expiry_date="", referrer="")

            dash = get_renewal_dashboard(db, today=ref)
            self.assertEqual(dash["counts"]["due_soon"], 2)
            self.assertEqual(dash["counts"]["expired"], 1)
            self.assertEqual(dash["counts"]["unknown"], 1)

            groups = {g["referrer_name"]: g for g in dash["groups"]}
            self.assertIn("紹介者未登録", groups)
            self.assertEqual(groups["紹介者未登録"]["members"][0]["user_id"], "u0")
            self.assertTrue(groups["A"]["members"][0]["is_suspended"])
            self.assertEqual([u["user_id"] for u in dash["unknown_items"]], ["u_unk"])

    def test_example_4_per_person_renewal_request_lifecycle(self):
        """例4: 同じ紹介者の2人のうち片方だけ依頼済み、再起動・同期限再取得で保持、延長で完了。"""
        ref = datetime.date(2026, 12, 12)
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "ex4.db"
            db = LocalDatabase(db_path)
            db.upsert_account("u1", owner_name="会員1", expiry_date="2026/12/20", referrer="紹介X")
            db.upsert_account("u2", owner_name="会員2", expiry_date="2026/12/21", referrer="紹介X")

            mark_renewal_requested(db, "u1", "2026/12/20", note="LINE送信済")
            dash1 = get_renewal_dashboard(db, today=ref)
            grp1 = dash1["groups"][0]
            by_id = {m["user_id"]: m for m in grp1["members"]}
            self.assertEqual(by_id["u1"]["request_status"], "requested")
            self.assertEqual(by_id["u2"]["request_status"], "unrequested")

            # 再起動シミュレーション（新しい LocalDatabase インスタンスを開く）
            db_reopen = LocalDatabase(db_path)
            # 同じ期限のまま再確認しても依頼済みが消えないこと
            record_site_verification(
                db_reopen,
                "u1",
                target_ym="2027-01",
                login_state="ok",
                expiry_state="ok",
                expiry_value="2026/12/20",
                penalty_state="ok",
                penalty_value="",
                today=ref,
            )
            dash2 = get_renewal_dashboard(db_reopen, today=ref)
            by_id2 = {m["user_id"]: m for m in dash2["groups"][0]["members"]}
            self.assertEqual(by_id2["u1"]["request_status"], "requested")

            # 延長確認で自動完了すること
            record_site_verification(
                db_reopen,
                "u1",
                target_ym="2027-02",
                login_state="ok",
                expiry_state="ok",
                expiry_value="2027/06/20",
                penalty_state="ok",
                penalty_value="",
                today=ref,
            )
            reqs = db_reopen.list_renewal_requests(user_id="u1")
            self.assertEqual(reqs[0]["status"], "completed")
            self.assertEqual(reqs[0]["new_expiry_date"], "2027/06/20")

            # 次の更新時期に再度期限14日以内になった場合は新しい未依頼サイクルになる
            dash3 = get_renewal_dashboard(db_reopen, today=datetime.date(2027, 6, 10))
            by_id3 = {m["user_id"]: m for m in dash3["groups"][0]["members"]}
            self.assertEqual(by_id3["u1"]["request_status"], "unrequested")

    def test_example_5_safe_writeback_partial_reorder_conflict_formula_403_uncertain(self):
        """例5: 一部取得失敗、行並替、同時編集、数式保護、権限不足、書込後不明を安全に処理すること。"""
        with tempfile.TemporaryDirectory() as tmp:
            db = LocalDatabase(Path(tmp) / "ex5.db")
            gateway = FakeRosterGateway(
                tabs={
                    "固定名簿": [
                        ["名前", "会員番号", "有効期限", "ペナルティ", "紹介者"],
                        ["田中A", "1001", "2027/01/10", "一時停止中", "紹介1"],
                        ["鈴木B", "1002", "2027/01/10", "", "紹介1"],
                        ["高橋C", "1003", "2027/01/10", "", "紹介1"],
                        ["渡辺D", "1004", "2027/01/10", "", "紹介1"],
                        ["伊藤E", "1005", "2027/01/10", "", "紹介1"],
                    ]
                }
            )
            sync_fixed_roster(db, gateway, spreadsheet_id="s", tab_name="固定名簿", target_ym="2027-01")

            # 1) 1001: 期限だけ取得成功・ペナルティ失敗 -> 期限だけ更新し前回停止を維持
            r1 = record_site_verification(
                db, "1001", target_ym="2027-01",
                login_state="ok", expiry_state="ok", expiry_value="2027/06/01",
                penalty_state="failed", penalty_value="", error_detail="ペナ画面読取失敗",
            )
            self.assertEqual(r1["monthly_check"]["check_state"], "needs_review")
            self.assertEqual(db.get_account("1001")["penalty_status"], "一時停止中")
            self.assertEqual(len(r1["queued_writebacks"]), 1)
            self.assertEqual(r1["queued_writebacks"][0]["field_name"], "expiry_date")

            # 2) 1002: 停止確認・期限取得失敗 -> 停止のみ更新し前回期限を維持
            r2 = record_site_verification(
                db, "1002", target_ym="2027-01",
                login_state="ok", expiry_state="failed", expiry_value="",
                penalty_state="ok", penalty_value="一時停止期間中：2026/12/10～2026/12/24",
            )
            self.assertEqual(r2["monthly_check"]["check_state"], "excluded")
            self.assertEqual(db.get_account("1002")["expiry_date"], "2027/01/10")
            self.assertEqual(len(r2["queued_writebacks"]), 1)
            self.assertEqual(r2["queued_writebacks"][0]["field_name"], "penalty_status")

            # 3) 1003: ログイン不可 -> シートに書かず、前回期限・ペナを維持、失敗理由をペナにしない
            r3 = record_site_verification(
                db, "1003", target_ym="2027-01",
                login_state="login_failed", error_detail="パスワード誤り",
            )
            self.assertEqual(len(r3["queued_writebacks"]), 0)
            self.assertEqual(db.get_account("1003")["penalty_status"], "")

            # 4) 1004, 1005: 両方変更成功（1005 は停止でなく期限変更）
            record_site_verification(
                db, "1004", target_ym="2027-01",
                login_state="ok", expiry_state="ok", expiry_value="2027/07/01",
                penalty_state="ok", penalty_value="",
            )
            record_site_verification(
                db, "1005", target_ym="2027-01",
                login_state="ok", expiry_state="ok", expiry_value="2027/08/01",
                penalty_state="ok", penalty_value="",
            )

            # シート上で: 行を並べ替え + 1004を同時編集 + 1005に数式設定
            gateway.tabs["固定名簿"] = [
                ["名前", "会員番号", "有効期限", "ペナルティ", "紹介者"],
                ["伊藤E", "1005", "2027/01/10", "", "紹介1"],
                ["高橋C", "1003", "2027/01/10", "", "紹介1"],
                ["渡辺D", "1004", "2027/02/99", "", "紹介1"],  # 同時編集
                ["田中A", "1001", "2027/01/10", "一時停止中", "紹介1"],  # 行移動 (C5へ)
                ["鈴木B", "1002", "2027/01/10", "", "紹介1"],  # 行移動 (D6へ)
            ]
            gateway.formulas["固定名簿"] = [
                ["名前", "会員番号", "有効期限", "ペナルティ", "紹介者"],
                ["伊藤E", "1005", "=TODAY()+30", "", "紹介1"],  # 数式あり
                ["高橋C", "1003", "2027/01/10", "", "紹介1"],
                ["渡辺D", "1004", "2027/02/99", "", "紹介1"],
                ["田中A", "1001", "2027/01/10", "一時停止中", "紹介1"],
                ["鈴木B", "1002", "2027/01/10", "", "紹介1"],
            ]

            # まず権限不足で失敗させる
            gateway.permission_denied = True
            res_403 = flush_writeback_queue(db, gateway)
            self.assertEqual(res_403["conflict"], 2)  # 1004 同時編集, 1005 数式
            self.assertEqual(res_403["permission_denied"], 2)  # 1001, 1002

            # 権限復旧し、1001 (C5) を書込直後不明にする
            gateway.permission_denied = False
            gateway.fail_write_cells["C5"] = "uncertain_after_write"
            res_retry1 = flush_writeback_queue(db, gateway)
            self.assertEqual(res_retry1["uncertain"], 1)  # C5 は実際には書き込まれている
            self.assertEqual(res_retry1["synced"], 1)     # D6 (1002) は成功

            # 2回目再試行で、C5 は再読込照合により二重書込せず synced に回収される
            gateway.fail_write_cells.clear()
            writes_before = len(gateway.writes)
            res_retry2 = flush_writeback_queue(db, gateway)
            self.assertEqual(res_retry2["synced"], 1)
            self.assertEqual(len(gateway.writes), writes_before)  # 追加入力なし

            # 1004 の同時編集と 1005 の数式は上書きされていないこと
            self.assertEqual(gateway.tabs["固定名簿"][3][2], "2027/02/99")
            self.assertEqual(gateway.tabs["固定名簿"][1][2], "2027/01/10")
            self.assertEqual(gateway.formulas["固定名簿"][1][2], "=TODAY()+30")

    def test_example_6_seven_accounts_partial_resume_and_month_isolation(self):
        """例6: 7人中6人確認で中断→同月で残り1人再開、別月で全員未確認、旧自動化シートなしで完走。"""
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "ex6.db"
            db = LocalDatabase(db_path)
            ref = datetime.date(2026, 12, 12)
            for idx in range(1, 8):
                db.upsert_account(f"2000000{idx}", owner_name=f"検証{idx}号", referrer="紹介1")

            # 旧自動化シート設定なしでも validate_settings と resolve_run_context が通ること
            ok_set, _ = validate_settings({
                "storage_mode": "sqlite",
                "db_path": str(db_path),
                "sheets_input_id": "",
                "sheets_output_id": "",
            })
            self.assertTrue(ok_set)
            ctx = resolve_run_context(
                {"storage_mode": "sqlite", "db_path": str(db_path), "sheets_input_id": "", "sheets_output_id": ""},
                "tools/アカウント期限確認.py",
                3,
                target_ym="2027-01",
                limit_scope="monthly_step1",
            )
            self.assertTrue(ctx["ok"])

            # 7人中6人確認（1〜5利用可能、6停止、7未確認）
            for idx in range(1, 6):
                record_site_verification(
                    db, f"2000000{idx}", target_ym="2027-01",
                    login_state="ok", expiry_state="ok", expiry_value="2027/05/01",
                    penalty_state="ok", penalty_value="", today=ref,
                )
            record_site_verification(
                db, "20000006", target_ym="2027-01",
                login_state="ok", expiry_state="ok", expiry_value="2027/05/01",
                penalty_state="ok", penalty_value="一時停止期間中", today=ref,
            )

            set_monthly_account_flags(db, "2027-01", "20000001", reserve_for_night=True, today=ref)
            s1_partial = get_monthly_step1_state(db, "2027-01", today=ref)
            self.assertEqual(s1_partial["counts"]["checked"], 6)
            self.assertEqual(s1_partial["counts"]["unverified"], 1)
            self.assertTrue(s1_partial["is_provisional"])
            self.assertEqual(s1_partial["counts"]["available"], 5)
            self.assertEqual(s1_partial["counts"]["evening_votes"], 8)
            self.assertEqual(s1_partial["counts"]["night_reserved_votes"], 2)

            # 同月再開時: LocalDBStorageClient(monthly_step1) は残り1人 (20000007) だけを返すこと
            old_scope = os.environ.get("LOTTERY_LIMIT_SCOPE")
            os.environ["LOTTERY_LIMIT_SCOPE"] = "monthly_step1"
            try:
                cfg = SimpleNamespace(db_path=db_path, target_ym="2027-01")
                client = LocalDBStorageClient(cfg, tool_key="limit", db=db)
                remaining_rows = client.read_input_rows()
                self.assertEqual(remaining_rows, [["20000007"]])
            finally:
                if old_scope is None:
                    os.environ.pop("LOTTERY_LIMIT_SCOPE", None)
                else:
                    os.environ["LOTTERY_LIMIT_SCOPE"] = old_scope

            # 別月 (2027-02) では全員7人が未確認から始まること
            s1_other_month = get_monthly_step1_state(db, "2027-02", today=ref)
            self.assertEqual(s1_other_month["counts"]["total_roster"], 7)
            self.assertEqual(s1_other_month["counts"]["unverified"], 7)
            self.assertEqual(s1_other_month["counts"]["checked"], 0)
            self.assertTrue(s1_other_month["is_provisional"])

    def test_example_7_all_roster_year_round_closed_month_and_direct_ready_for_step2(self):
        """例7: 温存決定ゲートなしで即 ready_for_step2、all_roster は既確認者も全件確認・月締め保護。"""
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "ex7.db"
            db = LocalDatabase(db_path)
            ref = datetime.date(2026, 12, 12)
            for idx in range(1, 4):
                db.upsert_account(f"3000000{idx}", owner_name=f"通年{idx}号", referrer="紹介1", in_roster=1)
                record_site_verification(
                    db,
                    f"3000000{idx}",
                    target_ym="2027-01",
                    login_state="ok",
                    expiry_state="ok",
                    expiry_value="2027/05/01" if idx != 2 else "2026/12/20",
                    penalty_state="ok",
                    penalty_value="",
                    today=ref,
                )

            # step1_reserve_decided=0 のままでも全員確認済みなら即 ready_for_step2
            s1 = get_monthly_step1_state(db, "2027-01", today=ref)
            self.assertEqual(s1["stage"], "ready_for_step2")
            self.assertEqual(s1["counts"]["total_votes"], 6)

            # all_roster は fresh_fetch=True となり既確認済みでも全員を返す
            ctx = resolve_run_context(
                {"storage_mode": "sqlite", "db_path": str(db_path), "sheets_input_id": "", "sheets_output_id": ""},
                "tools/アカウント期限確認.py",
                3,
                target_ym="2027-01",
                limit_scope="all_roster",
            )
            self.assertTrue(ctx["ok"])
            self.assertTrue(ctx["fresh_fetch"])

            old_scope = os.environ.get("LOTTERY_LIMIT_SCOPE")
            os.environ["LOTTERY_LIMIT_SCOPE"] = "all_roster"
            try:
                cfg = SimpleNamespace(db_path=db_path, target_ym="2027-01")
                client = LocalDBStorageClient(cfg, tool_key="limit", db=db)
                self.assertEqual(len(client.read_input_rows()), 3)
            finally:
                if old_scope is None:
                    os.environ.pop("LOTTERY_LIMIT_SCOPE", None)
                else:
                    os.environ["LOTTERY_LIMIT_SCOPE"] = old_scope

            # 月締め済みの 2027-01 でも通年の更新確認（延長・依頼自動完了・台帳更新）は動き、monthly_checks は維持される
            mark_renewal_requested(db, "30000002", "2026/12/20")
            db.update_plan("2027-01", month_closed_at="2026-12-28T10:00:00+09:00")
            before_mc = db.get_monthly_check("2027-01", "30000002")
            record_site_verification(
                db,
                "30000002",
                target_ym="2027-01",
                login_state="ok",
                expiry_state="ok",
                expiry_value="2027/06/01",
                penalty_state="ok",
                penalty_value="",
                today=datetime.date(2026, 12, 29),
            )
            after_mc = db.get_monthly_check("2027-01", "30000002")
            acc_after = db.get_account("30000002")
            self.assertEqual(acc_after["expiry_date"], "2027/06/01")
            self.assertEqual(after_mc["expiry_date"], before_mc["expiry_date"])
            reqs = db.list_renewal_requests(user_id="30000002")
            self.assertEqual(reqs[0]["status"], "completed")


if __name__ == "__main__":
    import os

    unittest.main(verbosity=2)

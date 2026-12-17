"""テニス抽出と抽選結果の更新を、実サイト・実シートなしで検証する。"""

import copy
import importlib
import io
import os
import sys
import threading
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from bs4 import BeautifulSoup

APP_DIR = Path(__file__).resolve().parents[1]
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from core.lottery_progress import LotteryProgressTracker, result_timestamp
from core.lottery_sheets import SheetsClient
from core import tool_runtime
from scripts import recover_progress_from_log as recovery
from tool_registry import get_output_header, upgrade_lottery_output_range

HEADER = get_output_header("tools/抽選申し込み.py")
FIXTURE = APP_DIR / "scripts/fixtures/apply_list_mixed_sports.html"


class RecoveryChecks(unittest.TestCase):
    def test_resume_updates_only_the_configured_columns_and_row(self):
        for output_range, target in [
            ("結果!A:F", "結果!A2:F2"),
            ("結果", "結果!A2:F2"),
            ("'チーム! A''組'!$Y$8:$AD$40", "'チーム! A''組'!Y9:AD9"),
        ]:
            with self.subTest(output_range=output_range):
                sheets = Mock()
                sheets.read_values.return_value = [
                    HEADER, ["001", "1", "ERROR"], ["002", "1", "DONE"], ["002", "1", "ERROR"],
                ]
                config = SimpleNamespace(sheets_output_range=output_range, sheets_output_id="out")
                with patch.object(recovery, "load_config", return_value=config), \
                     patch.object(recovery, "SheetsClient", return_value=sheets), \
                     patch.object(recovery, "read_log_text", return_value=[
                         "PROGRESS 1/2 001 第1希望 DONE", "PROGRESS 2/2 002 第1希望 SKIP",
                     ]), \
                     patch.object(sys, "argv", ["recover"]):
                    recovery.main()
                sheets.update_values.assert_called_once_with("out", target, [["001", "1", "DONE", "", "ログ復元", ""]])
                sheets.append_output_rows.assert_not_called()

    def test_joined_progress_messages_preserve_both_preferences_and_done(self):
        lines = ["PROGRESS 1/3 001 第1希望 DONEPROGRESS 2/3 001 第2希望 ERROR",
                 "PROGRESS 3/3 001 第1希望 ERROR"]
        self.assertEqual(recovery.parse_progress(lines), {("001", 1): "DONE", ("001", 2): "ERROR"})


class ProgressSheetNameChecks(unittest.TestCase):
    def client(self, output_id, progress_title):
        config = SimpleNamespace(
            sheets_input_id="input", sheets_output_id=output_id,
            sheets_input_range="入力!A:K", sheets_output_range="'O''Brien!結果'!A:F",
            progress_sheet_title=progress_title,
        )
        with patch.object(SheetsClient, "_build_service"):
            return SheetsClient(config)

    def test_refuse_using_input_or_result_tab_as_progress_before_any_api_call(self):
        for output_id, progress_title in [("other", "O'Brien!結果"), ("input", "入力"), ("", "入力")]:
            for operation in ("ensure_progress_sheet", "delete_progress_sheet"):
                with self.subTest(output_id=output_id, title=progress_title, operation=operation):
                    client = self.client(output_id, progress_title)
                    with self.assertRaisesRegex(ValueError, "進捗シート"):
                        getattr(client, operation)()
                    self.assertEqual(client.service.mock_calls, [])

    def test_same_tab_name_in_another_document_is_valid(self):
        client = self.client("other", "入力")
        with patch.object(client, "ensure_sheet") as ensure:
            client.ensure_progress_sheet()
        ensure.assert_called_once_with("入力")


class ApplyListChecks(unittest.TestCase):
    def extract(self, html):
        module = importlib.import_module("tools.申し込み内容確認")
        browser = object.__new__(module.ApplyListBrowser)
        browser.driver = SimpleNamespace(page_source=html)
        return browser.extract_apply_list("test-user")

    def test_supplied_table_with_baseball_first(self):
        self.assertEqual(self.extract(FIXTURE.read_text()), [
            "test-user", "光", "10/2", "17:00-19:00", "光", "10/23", "17:00-19:00",
        ])

    def test_tennis_can_be_separated_by_other_sports(self):
        soup = BeautifulSoup(FIXTURE.read_text(), "html.parser")
        rows = soup.select("tbody tr")
        rows[0].insert_before(rows[2].extract())
        self.assertEqual(self.extract(str(soup)), self.extract(FIXTURE.read_text()))

    def test_no_tennis_keeps_account_and_empty_six_cells(self):
        html = FIXTURE.read_text().replace("テニス（人工芝）", "サッカー")
        self.assertEqual(self.extract(html), ["test-user"] + [""] * 6)

    def test_one_tennis_pads_second_entry(self):
        soup = BeautifulSoup(FIXTURE.read_text(), "html.parser")
        soup.select("tbody tr")[-1].decompose()
        self.assertEqual(self.extract(str(soup)), ["test-user", "光", "10/2", "17:00-19:00", "", "", ""])

    def test_category_variations_and_mobile_labels(self):
        for category in ("テニス", "テニス(人工芝)", "テニス（ハード）"):
            with self.subTest(category=category):
                html = FIXTURE.read_text().replace("テニス（人工芝）", category)
                self.assertEqual(self.extract(html)[1], "光")
        for category in ("ソフトテニス", "卓球", "テニス以外"):
            with self.subTest(category=category):
                self.assertEqual(self.extract(FIXTURE.read_text().replace("テニス（人工芝）", category)), ["test-user"] + [""] * 6)

    def test_unrelated_table_outside_application_is_ignored(self):
        html = '<table class="table sp-block-table"><tr><td>other</td></tr></table>'
        self.assertEqual(self.extract(html + FIXTURE.read_text()), self.extract(FIXTURE.read_text()))
        self.assertEqual(self.extract(html), ["test-user", "取得失敗", "", "", "", "", ""])

    def test_output_still_contains_at_most_two_tennis_entries(self):
        soup = BeautifulSoup(FIXTURE.read_text(), "html.parser")
        soup.select_one("tbody").append(copy.copy(soup.select("tbody tr")[-1]))
        self.assertEqual(len(self.extract(str(soup))), 7)

    def test_incomplete_or_header_only_tables_return_sentinel_errors(self):
        # 申し込み内容確認: メニューテーブルのみ / 見出しのみ / 列欠損 / 明示的0件文言
        self.assertEqual(
            self.extract('<table class="menu"><tr><td>メニュー</td></tr></table>'),
            ["test-user", "取得失敗", "", "", "", "", ""],
        )
        self.assertEqual(
            self.extract('<section id="lottery-application"><table class="table sp-block-table"><tr><th>競技</th></tr></table></section>'),
            ["test-user", "取得失敗", "", "", "", "", ""],
        )
        self.assertEqual(
            self.extract('<section id="lottery-application"><table class="table sp-block-table"><tr><th>競技</th></tr><tr><td>壊れ</td></tr></table></section>'),
            ["test-user", "取得失敗", "", "", "", "", ""],
        )
        self.assertEqual(
            self.extract('<p>該当する申込みはありません。</p>'),
            ["test-user"] + [""] * 6,
        )

        # 抽選当落: 見出しのみは読取失敗、明示文言のみ0件
        elect_mod = importlib.import_module("tools.抽選当落")
        elect_b = object.__new__(elect_mod.LotteryResultBrowser)
        elect_b.driver = SimpleNamespace(
            page_source='<table class="table sp-block-table"><tr><th>公園</th><th>日付</th><th>時間</th></tr></table>'
        )
        self.assertEqual(
            elect_b.extract_lottery("test-user"),
            ["test-user", "読取失敗", "", "", "", "", ""],
        )
        elect_b.driver.page_source = "<p>該当する抽選はありません。</p>"
        self.assertEqual(elect_b.extract_lottery("test-user"), ["test-user"] + [""] * 6)

        # 予約確認: 見出しのみは取得失敗、明示文言のみ0件
        res_mod = importlib.import_module("tools.予約確認")
        res_b = object.__new__(res_mod.ReservationBrowser)
        res_b.driver = SimpleNamespace(
            page_source='<table class="table sp-block-table"><thead><tr><th>A</th></tr></thead><tbody></tbody></table>'
        )
        self.assertEqual(res_b.extract_reservation("test-user"), [["test-user", "取得失敗", "", ""]])
        res_b.driver.page_source = "<p>該当する予約はありません。</p>"
        self.assertEqual(res_b.extract_reservation("test-user"), [["test-user", "", "", ""]])


class MemorySheets(SheetsClient):
    """外部I/Oだけを代替し、本番のreplace_output_rowsでAPI要求を組み立てる。"""

    def __init__(self, output=(), progress=(), output_range="抽選申し込み!A:F"):
        self.output = copy.deepcopy(list(output))
        self.progress = copy.deepcopy(list(progress))
        self.requests = []
        self.delete_count = 0
        self.fail_write = False
        self.fail_after_write = False
        self.fail_progress = False
        config = SimpleNamespace(sheets_output_id="test-sheet", sheets_input_id="test-input",
                                 sheets_output_range=output_range, progress_sheet_title="抽選申し込み_進捗",
                                 delete_progress_sheet=True)
        super().__init__(config, HEADER)

    def _build_service(self):
        service = Mock()
        service.spreadsheets().values().update.side_effect = self._update_request
        return service

    def _get_sheet_id(self, title):
        return 1

    def read_values(self, spreadsheet_id, range_name):
        rows = self.output if range_name == self.config.sheets_output_range else self.progress
        if range_name.endswith("!A1:Z1"):
            rows = rows[:1]
        # Googleの読取と同じく、末尾の空行・空セルを省略する。
        rows = copy.deepcopy(rows)
        for row in rows:
            while row and row[-1] == "":
                row.pop()
        while rows and not rows[-1]:
            rows.pop()
        return rows

    def _update_request(self, **request):
        self.requests.append(copy.deepcopy(request))

        def execute():
            if self.fail_write:
                raise RuntimeError("write failed")
            rows = copy.deepcopy(request["body"]["values"])
            # values.updateは送ったセルだけを変更し、残った古い行は自動消去しない。
            target = self.output if request["range"] == self.config.sheets_output_range else self.progress
            target[:len(rows)] = rows
            if self.fail_after_write:
                self.fail_after_write = False
                raise RuntimeError("response lost after write")
            return {}

        return SimpleNamespace(execute=execute)

    def append_output_rows(self, rows):
        raise AssertionError("抽選結果をappendで追記してはいけない")

    def append_values(self, spreadsheet_id, range_name, rows):
        target = self.output if range_name == self.config.sheets_output_range else self.progress
        target.extend(copy.deepcopy(rows))

    def append_progress_rows(self, rows, header=None):
        if self.fail_progress:
            raise RuntimeError("progress write failed")
        self.progress.extend(copy.deepcopy(rows))

    def delete_progress_sheet(self):
        self.delete_count += 1
        self.progress.clear()


class LotteryResultChecks(unittest.TestCase):
    def setUp(self):
        # 従来形式のケースは日時なしで確認する。日時ありは下の専用テストで検証。
        patcher = patch("core.lottery_progress.result_timestamp", return_value="")
        self.timestamp = patcher.start()
        self.addCleanup(patcher.stop)

    def tracker(self, sheets):
        return LotteryProgressTracker(sheets, HEADER, lambda entry: entry or "")

    def test_error_then_done_updates_same_preference_and_content(self):
        sheets = MemorySheets([HEADER, ["u", 1, "ERROR", "", "old"], ["u", 2, "DONE", "second", ""], ["other", 1, "DONE", "keep", ""]])
        tracker = self.tracker(sheets)
        tracker.append_progress("u", 1, "DONE", "光 10/2 17:00-19:00", "", 2)
        self.assertEqual(tracker.flush_progress_to_output({}), 1)
        self.assertEqual(sheets.load_output_rows(), [
            ["u", "1", "DONE", "光 10/2 17:00-19:00"], ["u", 2, "DONE", "second"], ["other", 1, "DONE", "keep"],
        ])

    def test_error_then_error_updates_note_without_extra_row(self):
        sheets = MemorySheets([HEADER, ["u", 1, "ERROR", "", "old"]])
        self.tracker(sheets).append_progress("u", 1, "ERROR", "", "new reason", 2)
        tracker = self.tracker(sheets)
        tracker.flush_progress_to_output({})
        self.assertEqual(sheets.load_output_rows(), [["u", "1", "ERROR", "", "new reason"]])

    def test_error_then_skip_updates_in_place(self):
        sheets = MemorySheets([HEADER, ["u", 1, "ERROR", "", "old"]], [[2, "u", 1, "SKIP", "", "ログイン不可"]])
        self.tracker(sheets).flush_progress_to_output({})
        self.assertEqual(sheets.load_output_rows(), [["u", "1", "SKIP", "", "ログイン不可"]])

    def test_new_accounts_sort_by_input_and_keep_existing_accounts(self):
        sheets = MemorySheets([HEADER, ["old", 1, "DONE", "existing", ""]], [
            [4, "b", 2, "ERROR", "", "b2"], [3, "a", 1, "DONE", "a1", ""], [4, "b", 1, "DONE", "b1", ""],
        ])
        self.tracker(sheets).flush_progress_to_output({})
        self.assertEqual([row[:2] for row in sheets.load_output_rows()], [["old", 1], ["a", "1"], ["b", "1"], ["b", "2"]])

    def test_existing_duplicates_are_compacted_even_without_pending_work(self):
        sheets = MemorySheets([HEADER, ["u", 1, "ERROR", "", "first"], ["u", 1, "DONE", "success", ""], ["u", 1, "ERROR", "", "last"]])
        self.tracker(sheets).flush_progress_to_output({})
        self.assertEqual(sheets.load_output_rows(), [["u", 1, "DONE", "success"]])
        self.assertEqual(sheets.output[2:], [[""] * 6, [""] * 6])

    def test_later_error_cannot_replace_done_or_skip(self):
        for status in ("DONE", "SKIP"):
            with self.subTest(status=status):
                sheets = MemorySheets([HEADER, ["u", "1", status, "keep", "memo"]], [[2, "u", 1, "ERROR", "", "stale"]])
                self.tracker(sheets).flush_progress_to_output({})
                self.assertEqual(sheets.load_output_rows(), [["u", "1", status, "keep", "memo"]])
                self.assertEqual(sheets.requests, [])

    def test_duplicate_progress_and_repeated_flush_are_idempotent(self):
        row = [2, "u", 1, "DONE", "success", ""]
        sheets = MemorySheets([], [row, row])
        tracker = self.tracker(sheets)
        self.assertEqual(tracker.flush_progress_to_output({}, delete_progress=False), 1)
        self.assertEqual(tracker.flush_progress_to_output({}, delete_progress=False), 0)
        self.assertEqual(len(sheets.load_output_rows()), 1)
        self.assertEqual(len(sheets.requests), 1)
        self.assertEqual(sheets.delete_count, 0)

    def test_failed_final_write_preserves_progress_and_buffer_for_retry(self):
        original = [HEADER, ["u", 1, "ERROR", "", "old"]]
        sheets = MemorySheets(original, [[2, "u", 1, "ERROR", "", "retry"]])
        tracker = self.tracker(sheets)
        sheets.fail_progress = True
        tracker.append_progress("u", 1, "DONE", "success", "", 2)
        sheets.fail_write = True
        with self.assertRaisesRegex(RuntimeError, "write failed"):
            tracker.flush_progress_to_output({})
        self.assertEqual(sheets.output, original)
        self.assertEqual(len(tracker._buffer), 1)
        self.assertEqual(sheets.delete_count, 0)
        self.assertTrue(sheets.progress)
        sheets.fail_write = False
        tracker.flush_progress_to_output({})
        self.assertEqual(sheets.load_output_rows(), [["u", "1", "DONE", "success"]])
        self.assertEqual(tracker._buffer, [])

    def test_write_succeeded_but_reply_lost_can_be_replayed(self):
        sheets = MemorySheets([], [[2, "u", 1, "DONE", "success", ""]])
        tracker = self.tracker(sheets)
        sheets.fail_after_write = True
        with self.assertRaisesRegex(RuntimeError, "response lost"):
            tracker.flush_progress_to_output({})
        self.assertTrue(sheets.progress)
        self.assertEqual(sheets.delete_count, 0)
        tracker.flush_progress_to_output({})
        self.assertEqual(sheets.load_output_rows(), [["u", "1", "DONE", "success"]])
        self.assertEqual(len(sheets.requests), 1)

    def test_old_buffered_error_cannot_overwrite_new_success(self):
        sheets = MemorySheets()
        tracker = self.tracker(sheets)
        sheets.fail_progress = True
        tracker.append_progress("u", 1, "ERROR", "", "old", 2)
        sheets.fail_progress = False
        tracker.append_progress("u", 1, "DONE", "success", "", 2)
        tracker.flush_progress_to_output({})
        self.assertEqual(sheets.load_output_rows(), [["u", "1", "DONE", "success"]])

    def test_headerless_output_and_manual_rows_are_preserved(self):
        sheets = MemorySheets([["memo", "manual"], ["u", 1, "ERROR", "", "old"]], [[2, "u", 1, "DONE", "success", ""]])
        self.tracker(sheets).flush_progress_to_output({})
        self.assertEqual(sheets.output[0], HEADER)
        self.assertEqual(sheets.load_output_rows(), [["memo", "manual"], ["u", "1", "DONE", "success"]])

    def test_member_number_leading_zero_and_numeric_preference_are_supported(self):
        sheets = MemorySheets([HEADER, ["00123456", 1, "ERROR", "", "old"]], [[2, "00123456", "1", "DONE", "success", ""]])
        self.tracker(sheets).flush_progress_to_output({})
        self.assertEqual(sheets.load_output_rows(), [["00123456", "1", "DONE", "success"]])

    def test_resume_recognizes_done_and_retries_only_error_preference(self):
        sheets = MemorySheets([HEADER, ["u", "1", "ERROR", "", "old"], ["u", "2", "ERROR", "", "retry"]], [[2, "u", 1, "DONE", "success", ""]])
        tracker = self.tracker(sheets)
        tracker.flush_progress_to_output({}, delete_progress=False)
        tracker.load_done_entries()
        self.assertTrue(tracker.is_done("u", 1))
        self.assertFalse(tracker.is_done("u", 2))

    def test_api_updates_only_configured_six_columns_with_raw_values(self):
        sheets = MemorySheets([HEADER, ["u", "1", "ERROR", "", "old"]], [[2, "u", 1, "DONE", "success", "=literal"]], "別の結果!C3:H")
        self.tracker(sheets).flush_progress_to_output({})
        request = sheets.requests[0]
        self.assertEqual(request["spreadsheetId"], "test-sheet")
        self.assertEqual(request["range"], "別の結果!C3:H")
        self.assertEqual(request["valueInputOption"], "RAW")
        self.assertTrue(all(len(row) == 6 for row in request["body"]["values"]))
        sheets.service.spreadsheets().values().clear.assert_not_called()
        sheets.service.spreadsheets().values().append.assert_not_called()

    def test_same_timestamp_moves_from_progress_to_output_and_survives_restore(self):
        recorded_at = "2026/09/10 12:34:56"
        self.timestamp.return_value = recorded_at
        for status in ("DONE", "SKIP", "ERROR"):
            with self.subTest(status=status):
                sheets = MemorySheets()
                tracker = self.tracker(sheets)
                tracker.append_progress("u", 1, status, "content", "memo", 2)
                self.assertEqual(sheets.progress[0][6], recorded_at)
                tracker.flush_progress_to_output({}, delete_progress=False)
                self.assertEqual(sheets.load_output_rows()[0][5], recorded_at)
                self.timestamp.return_value = "2026/09/11 23:00:00"
                self.tracker(sheets).flush_progress_to_output({})
                self.assertEqual(sheets.load_output_rows()[0][5], recorded_at)
                self.timestamp.return_value = recorded_at

    def test_error_to_done_replaces_timestamp_too(self):
        self.timestamp.return_value = "2026/09/11 13:00:00"
        sheets = MemorySheets([HEADER, ["u", "1", "ERROR", "", "old", "2026/09/10 12:00:00"]])
        tracker = self.tracker(sheets)
        tracker.append_progress("u", 1, "DONE", "success", "", 2)
        tracker.flush_progress_to_output({})
        self.assertEqual(sheets.load_output_rows(), [["u", "1", "DONE", "success", "", "2026/09/11 13:00:00"]])

    def test_newer_error_timestamp_wins_over_old_buffer(self):
        sheets = MemorySheets([HEADER, ["u", "1", "ERROR", "", "new", "2026/09/11 13:00:00"]],
                              [[2, "u", 1, "ERROR", "", "old", "2026/09/10 12:00:00"]])
        self.tracker(sheets).flush_progress_to_output({})
        self.assertEqual(sheets.load_output_rows()[0][4:], ["new", "2026/09/11 13:00:00"])

    def test_new_six_column_output_is_read_as_output_not_old_progress(self):
        sheets = MemorySheets([HEADER, ["u", "1", "DONE", "success", "", "2026/09/10 12:00:00"],
                              ["u", "2", "ERROR", "", "retry", "2026/09/10 12:00:00"]],
                              [[3, "other", "2", "SKIP", "", "reason"]])
        tracker = self.tracker(sheets)
        tracker.load_done_entries()
        self.assertTrue(tracker.is_done("u", 1))
        self.assertFalse(tracker.is_done("u", 2))
        self.assertTrue(tracker.is_done("other", 2))

    def test_old_result_header_gains_timestamp_without_inventing_past_dates(self):
        old_row = ["u", "1", "DONE", "success", ""]
        sheets = MemorySheets([HEADER[:-1], old_row])
        self.tracker(sheets).flush_progress_to_output({})
        self.assertEqual(sheets.output[0], HEADER)
        self.assertEqual(sheets.output[1], old_row)
        self.assertEqual(sheets.load_output_rows(), [["u", "1", "DONE", "success"]])

    def test_old_progress_header_is_extended_without_changing_existing_rows(self):
        old = [2, "u", "1", "DONE", "success", ""]
        sheets = MemorySheets(progress=[["行番号"] + HEADER[:-1], old])
        sheets.ensure_progress_header(["行番号"] + HEADER)
        self.assertEqual(sheets.progress, [["行番号"] + HEADER, old])
        self.tracker(sheets).flush_progress_to_output({})
        self.assertEqual(sheets.load_output_rows(), [["u", "1", "DONE", "success"]])

    def test_buffered_result_keeps_original_recording_time(self):
        self.timestamp.return_value = "2026/09/10 12:34:56"
        sheets = MemorySheets()
        sheets.fail_progress = True
        tracker = self.tracker(sheets)
        tracker.append_progress("u", 1, "DONE", "success", "", 2)
        self.timestamp.return_value = "2026/09/11 23:00:00"
        tracker.flush_progress_to_output({})
        self.assertEqual(sheets.load_output_rows()[0][5], "2026/09/10 12:34:56")


class TimestampSettingsChecks(unittest.TestCase):
    def test_timestamp_always_uses_japan_time(self):
        with patch("core.lottery_progress.datetime") as clock:
            clock.now.return_value = datetime(2026, 9, 10, 12, 34, 56)
            self.assertEqual(result_timestamp(), "2026/09/10 12:34:56")
            clock.now.assert_called_once_with(timezone(timedelta(hours=9)))

    def test_range_migration_preserves_sheet_name_and_start(self):
        for old, new in (("抽選申し込み!A:E", "抽選申し込み!A:F"),
                         ("'結果 ! 記録'!$C$3:$G$100", "'結果 ! 記録'!$C$3:$H$100"),
                         ("結果!V:Z", "結果!V:AA"), ("結果!A:F", "結果!A:F")):
            with self.subTest(old=old):
                self.assertEqual(upgrade_lottery_output_range(old), new)

    def test_old_launcher_settings_still_select_other_tools_own_output(self):
        from launcher_core.run_context import resolve_effective_sheet_settings
        from launcher_core.settings_store import normalize_settings_values
        settings = {"sheets_output_range": "抽選申し込み!A;E", "progress_sheet_title": "抽選申し込み_進捗"}
        self.assertEqual(normalize_settings_values(settings)["sheets_output_range"], "抽選申し込み!A:F")
        self.assertEqual(resolve_effective_sheet_settings(settings, "tools/抽選申し込み.py"), ("抽選申し込み!A:F", "抽選申し込み_進捗"))
        self.assertEqual(resolve_effective_sheet_settings(settings, "tools/予約確認.py"), ("予約確認!A:D", "予約確認_進捗"))
        custom = {"sheets_output_range": "別結果!C3:G", "progress_sheet_title": "途中"}
        self.assertEqual(resolve_effective_sheet_settings(custom, "tools/抽選申し込み.py"), ("別結果!C3:H", "途中"))
        self.assertEqual(resolve_effective_sheet_settings(custom, "tools/予約確認.py"), ("別結果!C3:G", "途中"))

    def test_direct_python_run_migrates_old_range_from_environment(self):
        from tools.lottery_apply_support import load_config
        with patch.dict(os.environ, {"LOTTERY_SHEETS_OUTPUT_RANGE": "別結果!A:E"}):
            self.assertEqual(load_config().sheets_output_range, "別結果!A:F")


class RestartSheets(MemorySheets):
    """一時進捗の削除・再作成も、本番SheetsClientのメソッドで検証する。"""

    def __init__(self, kind):
        header = HEADER if kind == "lottery" else ["会員番号", "結果", "メモ"]
        old_result = (["u", "1", "DONE", "success", "", "2026/09/10 12:00:00"]
                      if kind == "lottery" else ["u", "success", ""])
        super().__init__([header], [["行番号"] + header, [2] + old_result])
        self.output_header = header
        self.progress_exists = True
        self.fail_delete = False
        self.create_count = 0
        self.config.workers = 1
        self.config.sheets_input_range = "入力!A:K"

    def read_input_rows(self):
        return [["会員番号"]] + [[user, "0", "1", "1", "1301040", "10400030"] for user in ("u", "v", "w")]

    def _get_sheet_id(self, title):
        if title == self.config.progress_sheet_title:
            return 2 if self.progress_exists else None
        return 1

    def ensure_sheet(self, title):
        if title == self.config.progress_sheet_title and not self.progress_exists:
            self.progress_exists = True
            self.create_count += 1

    def _batch_update(self, requests):
        if self.fail_delete:
            raise RuntimeError("delete failed")
        assert requests == [{"deleteSheet": {"sheetId": 2}}]
        self.progress.clear()
        self.progress_exists = False
        self.delete_count += 1

    def append_output_rows(self, rows):
        if self.fail_write:
            raise RuntimeError("write failed")
        SheetsClient.append_output_rows(self, rows)

    append_progress_rows = SheetsClient.append_progress_rows
    delete_progress_sheet = SheetsClient.delete_progress_sheet


class StartupProgressChecks(unittest.TestCase):
    def run_tool(self, kind, sheets, on_work):
        # 再起動ごとにSheetsClientのヘッダーキャッシュも新しくなる。
        sheets._progress_ready = False
        stopped = threading.Event()
        self.work_runs = 0

        def execute(progress):
            self.work_runs += 1
            on_work(progress, stopped)

        if kind == "lottery":
            module = importlib.import_module("tools.抽選申し込み")
            with patch.object(module, "SheetsClient", return_value=sheets):
                runner = module.LotteryRunner(sheets.config)
            with patch.object(module, "run_workers", side_effect=lambda *a, **kw: execute(runner.progress)), \
                    patch.object(module, "should_stop", side_effect=stopped.is_set):
                runner.run()
        else:
            def work(*args, **kwargs):
                execute(kwargs["worker_factory"]().progress)
            with patch.object(tool_runtime, "SheetsClient", return_value=sheets), \
                    patch.object(tool_runtime, "run_workers", side_effect=work):
                tool_runtime.run_simple_account_tool(sheets.config, sheets.output_header,
                    lambda config, progress: SimpleNamespace(progress=progress), stopped.is_set)

    @staticmethod
    def record(kind, progress, user):
        if kind == "lottery":
            progress.append_progress(user, 1, "DONE", {"place": "success"}, "", 3)
        else:
            progress.append_progress(3, [user, "success", ""])

    def assert_done(self, kind, progress, user):
        self.assertTrue(progress.is_done(user, 1) if kind == "lottery" else progress.is_done(user))

    def test_repeated_stop_restart_consumes_old_progress_and_keeps_only_new_work(self):
        for kind in ("lottery", "simple"):
            with self.subTest(kind=kind):
                sheets = RestartSheets(kind)
                expected_output_ids = ["u"]
                for user in ("v", "w"):
                    def work(progress, stopped):
                        self.assertFalse(sheets.progress_exists)
                        self.assertFalse(sheets._progress_ready)
                        self.assertEqual([row[0] for row in sheets.load_output_rows()], expected_output_ids)
                        for done_user in expected_output_ids:
                            self.assert_done(kind, progress, done_user)
                        self.record(kind, progress, user)
                        self.assertTrue(sheets.progress_exists)
                        self.assertEqual(sheets.progress[0], ["行番号"] + sheets.output_header)
                        stopped.set()
                    self.run_tool(kind, sheets, work)
                    self.assertEqual([row[0] for row in sheets.load_output_rows()], expected_output_ids)
                    self.assertEqual([row[1] for row in sheets.load_progress_rows()], [user])
                    expected_output_ids.append(user)
                self.run_tool(kind, sheets, lambda progress, stopped: stopped.set())
                self.assertEqual([row[0] for row in sheets.load_output_rows()], ["u", "v", "w"])
                self.assertEqual(sheets.load_progress_rows(), [])
                self.assertEqual(sheets.create_count, 2)
                if kind == "lottery":
                    self.assertEqual(sheets.load_output_rows()[0][5], "2026/09/10 12:00:00")

    def test_startup_transfer_failure_keeps_progress_and_does_not_start_workers(self):
        for kind in ("lottery", "simple"):
            with self.subTest(kind=kind):
                sheets = RestartSheets(kind)
                sheets.fail_write = True
                original = copy.deepcopy(sheets.progress)
                with self.assertRaisesRegex(RuntimeError, "write failed"):
                    self.run_tool(kind, sheets, lambda *args: self.fail("workers must not run"))
                self.assertEqual(self.work_runs, 0)
                self.assertEqual(sheets.progress, original)
                self.assertEqual(sheets.delete_count, 0)

    def test_delete_failure_can_restart_without_duplicating_transferred_rows(self):
        for kind in ("lottery", "simple"):
            with self.subTest(kind=kind):
                sheets = RestartSheets(kind)
                sheets.fail_delete = True
                with self.assertRaisesRegex(RuntimeError, "delete failed"):
                    self.run_tool(kind, sheets, lambda *args: self.fail("workers must not run"))
                self.assertEqual(self.work_runs, 0)
                self.assertEqual(len(sheets.load_output_rows()), 1)
                self.assertTrue(sheets.progress_exists)
                sheets.fail_delete = False
                self.run_tool(kind, sheets, lambda progress, stopped: stopped.set())
                self.assertEqual(len(sheets.load_output_rows()), 1)
                self.assertFalse(sheets.progress_exists)

    def test_recreated_progress_can_be_finalized_and_deleted_normally(self):
        for kind in ("lottery", "simple"):
            with self.subTest(kind=kind):
                sheets = RestartSheets(kind)
                self.run_tool(kind, sheets, lambda progress, stopped: self.record(kind, progress, "v"))
                self.assertEqual([row[0] for row in sheets.load_output_rows()], ["u", "v"])
                self.assertEqual(sheets.delete_count, 2)
                self.assertEqual(sheets.create_count, 1)
                self.assertFalse(sheets.progress_exists)


if __name__ == "__main__":
    diagnostics = io.StringIO()
    with redirect_stdout(diagnostics):
        result = unittest.main(exit=False)
    if not result.result.wasSuccessful():
        print(diagnostics.getvalue())
        raise SystemExit(1)

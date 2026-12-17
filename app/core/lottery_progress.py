import os
import threading
from datetime import datetime, timedelta, timezone


def result_timestamp():
    """端末のタイムゾーンによらず、日本時間で結果を記録する。"""
    return datetime.now(timezone(timedelta(hours=9))).strftime("%Y/%m/%d %H:%M:%S")


class ProgressReporter:
    def __init__(self, total):
        self.total = max(int(total), 0)
        self.current = 0
        self._lock = threading.Lock()

    def start(self):
        print(f"PROGRESS 0/{self.total}")

    def step(self, label=""):
        with self._lock:
            self.current += 1
            msg = f"PROGRESS {self.current}/{self.total}"
            if label:
                msg = f"{msg} {label}"
            print(msg)


class SimpleProgressTracker:
    def __init__(self, sheets, output_header, report_label_func=None):
        self.sheets = sheets
        self.output_header = output_header
        self.report_label_func = report_label_func
        self.done_ids = set()
        self.last_load_stats = {
            "output_done": 0,
            "progress_done": 0,
            "total_done": 0,
        }
        self._reported_ids = set()
        self._lock = threading.Lock()
        self._reporter = None

    def set_reporter(self, reporter):
        self._reporter = reporter

    @staticmethod
    def _is_header_row(row):
        return row[0] in {"会員番号", "行番号"}

    @staticmethod
    def _pad_row(row, min_len):
        row = list(row) if isinstance(row, (list, tuple)) else [row]
        if len(row) < min_len:
            row += [""] * (min_len - len(row))
        return row

    def _report_label(self, user_id, row_data):
        if self.report_label_func:
            return self.report_label_func(user_id, row_data)
        return f"{user_id} 完了"

    def load_done_ids(self):
        fresh_fetch = os.getenv("LOTTERY_FRESH_FETCH", "").strip() == "1"
        output_done = set()
        progress_done = set()
        if not fresh_fetch:
            for row in self.sheets.load_output_rows():
                if not row or self._is_header_row(row):
                    continue
                user_id = str(row[0]).strip()
                if user_id:
                    output_done.add(user_id)
        for row in self.sheets.load_progress_rows():
            if not row or self._is_header_row(row):
                continue
            user_id = str(row[1]).strip() if len(row) > 1 else ""
            if user_id:
                progress_done.add(user_id)
        done = output_done | progress_done
        with self._lock:
            self.done_ids = done
            self.last_load_stats = {
                "output_done": len(output_done),
                "progress_done": len(progress_done),
                "total_done": len(done),
            }
            return done

    def is_done(self, user_id):
        with self._lock:
            return str(user_id).strip() in self.done_ids

    def append_progress(self, row_index, row_data):
        if not row_data:
            return
        with self._lock:
            rows = row_data if isinstance(row_data[0], (list, tuple)) else [row_data]
            rows_with_index = [[row_index] + row for row in rows]
            self.sheets.append_progress_rows(rows_with_index)
            for row in rows:
                user_id = str(row[0]).strip()
                if not user_id:
                    continue
                self.done_ids.add(user_id)
                if self._reporter and user_id not in self._reported_ids:
                    self._reported_ids.add(user_id)
                    self._reporter.step(self._report_label(user_id, row))

    def report_failure(self, user_id, label="ERROR"):
        user_id = str(user_id).strip()
        if not user_id:
            return
        with self._lock:
            if self._reporter and user_id not in self._reported_ids:
                self._reported_ids.add(user_id)
                self._reporter.step(f"{user_id} {label}")

    def flush_progress_to_output(self, row_index_by_user, delete_progress=None):
        if delete_progress is None:
            delete_progress = self.sheets.config.delete_progress_sheet

        entries = []
        for row in self.sheets.load_progress_rows():
            if not row:
                continue
            row = self._pad_row(row, 1 + len(self.output_header))
            if self._is_header_row(row):
                continue
            row_index = self._parse_row_index(row[0], row_index_by_user, row[1])
            row_data = [str(cell).strip() for cell in row[1:1 + len(self.output_header)]]
            entries.append((row_index, row_data))

        if not entries:
            if delete_progress:
                self.sheets.delete_progress_sheet()
            return 0

        entries.sort(key=lambda x: x[0])
        existing = self.sheets.load_output_rows()
        width = len(self.output_header)
        fresh_fetch = os.getenv("LOTTERY_FRESH_FETCH", "").strip() == "1"
        if fresh_fetch:
            refetched_uids = {
                str(row_data[0]).strip()
                for _, row_data in entries
                if row_data and str(row_data[0]).strip()
            }
            kept_existing = [
                self._pad_row(row, width)[:width]
                for row in existing
                if row and not self._is_header_row(row) and str(row[0]).strip() not in refetched_uids
            ]
            seen_fresh = set()
            fresh_rows = []
            for _, row_data in entries:
                key = tuple(row_data)
                if key in seen_fresh:
                    continue
                seen_fresh.add(key)
                fresh_rows.append(row_data)
            self.sheets.ensure_output_header(self.output_header)
            self.sheets.replace_output_rows(kept_existing + fresh_rows, self.output_header)
            if delete_progress:
                self.sheets.delete_progress_sheet()
            return len(fresh_rows)

        # Googleは末尾の空セルを省略する。転記後の削除失敗→再実行でも
        # 空欄の有無だけで別の行と判定しないよう、一時進捗と同じ形に揃える。
        existing_set = {
            tuple(str(cell).strip() for cell in self._pad_row(row, width)[:width])
            for row in existing
        }

        rows_to_add = []
        for _, row_data in entries:
            key = tuple(row_data)
            if key in existing_set:
                continue
            rows_to_add.append(row_data)
            existing_set.add(key)

        self.sheets.ensure_output_header(self.output_header)
        self.sheets.append_output_rows(rows_to_add)
        if delete_progress:
            self.sheets.delete_progress_sheet()
        return len(rows_to_add)

    @staticmethod
    def _parse_row_index(value, row_index_by_user, user_id):
        try:
            return int(str(value).strip())
        except ValueError:
            return row_index_by_user.get(str(user_id).strip(), 10**9)


class LotteryProgressTracker:
    DONE_STATUSES = {"DONE", "SKIP", "UNKNOWN"}
    # 中断時の古いERRORやバッファの再送で、完了・結果不明記録を失わない。
    STATUS_PRIORITY = {"ERROR": 0, "SKIP": 1, "UNKNOWN": 2, "DONE": 3}

    def __init__(self, sheets, output_header, format_entry_func):
        self.sheets = sheets
        self.output_header = output_header
        self.format_entry = format_entry_func
        self.done_entries = set()
        self.last_load_stats = {
            "output_done": 0,
            "progress_done": 0,
            "total_done": 0,
        }
        self._reported_entries = set()
        self._buffer = []
        self._append_ok = 0
        self._append_fail = 0
        self._lock = threading.Lock()
        self._reporter = None

    def set_reporter(self, reporter):
        self._reporter = reporter

    @staticmethod
    def _is_header_row(row):
        return row[0] in {"会員番号", "行番号"}

    @staticmethod
    def _parse_progress_row(row, *, with_row_index=False):
        # 列数では判定しない。新しい結果6列と、古い一時進捗6列は別の形式。
        offset = 1 if with_row_index else 0
        if len(row) >= offset + 3:
            return tuple(str(cell).strip() for cell in row[offset:offset + 3])
        return None, None, None

    def progress_key(self, user_id, pref_index):
        return (user_id, int(pref_index))

    def load_done_entries(self):
        strict_mode = os.getenv("LOTTERY_WORKFLOW_STRICT", "").strip() == "1"
        output_done = set()
        progress_done = set()
        if not strict_mode:
            for row in self.sheets.load_output_rows():
                if not row or self._is_header_row(row):
                    continue
                user_id, pref_value, status = self._parse_progress_row(row)
                if not user_id:
                    continue
                pref_index = self._parse_pref_index(pref_value)
                if pref_index is None:
                    continue
                if status in self.DONE_STATUSES:
                    output_done.add(self.progress_key(user_id, pref_index))
        for row in self.sheets.load_progress_rows():
            if not row or self._is_header_row(row):
                continue
            user_id, pref_value, status = self._parse_progress_row(row, with_row_index=True)
            if not user_id:
                continue
            pref_index = self._parse_pref_index(pref_value)
            if pref_index is None:
                continue
            if status in self.DONE_STATUSES:
                progress_done.add(self.progress_key(user_id, pref_index))
        done = output_done | progress_done
        with self._lock:
            self.done_entries = done
            self.last_load_stats = {
                "output_done": len(output_done),
                "progress_done": len(progress_done),
                "total_done": len(done),
            }
            return done

    def is_done(self, user_id, pref_index):
        with self._lock:
            return self.progress_key(user_id, pref_index) in self.done_entries

    def mark_submitting(self, user_id, pref_index, expected_entry=None, note="送信実行開始"):
        if hasattr(self.sheets, "mark_apply_submitting"):
            self.sheets.mark_apply_submitting(user_id, pref_index, note=note)

    def mark_stopped_before_submit(self, user_id, pref_index, note="ユーザー操作により停止"):
        if hasattr(self.sheets, "mark_apply_stopped_before_submit"):
            self.sheets.mark_apply_stopped_before_submit(user_id, pref_index, note=note)

    def append_progress(self, user_id, pref_index, status, expected_entry, note, row_index):
        with self._lock:
            key = self.progress_key(user_id, pref_index)
            row = [
                row_index,
                user_id,
                pref_index,
                status,
                self.format_entry(expected_entry),
                note,
                result_timestamp(),
            ]
            try:
                self.sheets.append_progress_rows([row], header=["行番号"] + list(self.output_header))
                self._append_ok += 1
            except Exception as e:
                self._buffer.append(row)
                self._append_fail += 1
                print(f"⚠ 進捗書き込み失敗（後で再出力）: {e}")
            if status in self.DONE_STATUSES:
                self.done_entries.add(key)
            if status in {"DONE", "SKIP", "ERROR"} and key not in self._reported_entries:
                self._reported_entries.add(key)
                if self._reporter:
                    self._reporter.step(f"{user_id} 第{pref_index}希望 {status}")

    def flush_progress_to_output(self, row_index_by_user, delete_progress=None, quiet=False):
        if delete_progress is None:
            delete_progress = self.sheets.config.delete_progress_sheet

        entries = []
        progress_rows = self.sheets.load_progress_rows()
        for row in progress_rows + self._buffer:
            if not row or self._is_header_row(row):
                continue
            if len(row) < 4:
                continue
            # 旧形式には日時がない。その時刻を推測せず空欄で復元する。
            row = list(row) + [""] * max(0, 7 - len(row))
            row_index = self._parse_row_index(row[0], row_index_by_user, row[1])
            result = [str(cell).strip() for cell in row[1:7]]
            key = self._result_key(result)
            if key is None:
                continue
            entries.append((row_index, key[1], result))

        entries.sort(key=lambda x: (x[0], x[1]))
        self.sheets.ensure_output_header(self.output_header)
        width = len(self.output_header)
        existing = [
            list(row[:width]) + [""] * max(0, width - len(row))
            for row in self.sheets.load_output_rows()
            if row and not self._is_header_row(row)
        ]
        previous = self._merge_output_rows(existing)
        merged = self._merge_output_rows(previous + [row for _, _, row in entries])
        previous_by_key = {self._result_key(row): row for row in previous if self._result_key(row)}
        changed_rows = [
            row for row in merged
            if self._result_key(row) and previous_by_key.get(self._result_key(row)) != row
        ]
        duplicate_count = len(existing) - len(previous)

        # 会員番号・希望番号につき1行。新規分だけ追加し、既存分は同じ位置で更新。
        # 他アカウントも含めて結果全体を維持し、重複していた行だけ詰める。
        if merged != existing:
            self.sheets.replace_output_rows(merged, self.output_header)
        # 更新成功後だけ破棄する。例外時は進捗シートとバッファを残す。
        self._buffer.clear()
        if not quiet:
            done_count = sum(1 for r in changed_rows if r[2] == "DONE")
            skip_count = sum(1 for r in changed_rows if r[2] == "SKIP")
            error_count = sum(1 for r in changed_rows if r[2] == "ERROR")
            print(
                f"✅ 進捗出力: DONE={done_count} SKIP={skip_count} ERROR={error_count} "
                f"(更新/追加={len(changed_rows)} 重複整理={duplicate_count} "
                f"progress_rows={len(progress_rows)} append_ok={self._append_ok} append_fail={self._append_fail})"
            )
        if delete_progress:
            self.sheets.delete_progress_sheet()
        return len(changed_rows)

    def _result_key(self, row):
        """出力は[会員番号, 希望番号, 結果, 申込内容, メモ, 記録日時]。"""
        if len(row) < 3:
            return None
        user_id = str(row[0]).strip()
        pref_index = self._parse_pref_index(row[1])
        if not user_id or pref_index is None or row[2] not in self.STATUS_PRIORITY:
            return None
        return user_id, pref_index

    def _merge_output_rows(self, rows):
        """同じ希望を1行にまとめる。同じ状態は新しい日時、完了はERRORより優先。"""
        merged = []
        positions = {}
        for row in rows:
            key = self._result_key(row)
            if key is None:
                # 判別できない既存の手入力行などは勝手に消さない。
                merged.append(row)
                continue
            if key not in positions:
                positions[key] = len(merged)
                merged.append(row)
                continue
            position = positions[key]
            previous_row = merged[position]
            incoming_rank = self.STATUS_PRIORITY[row[2]]
            previous_rank = self.STATUS_PRIORITY[previous_row[2]]
            # 同じ状態なら新しい日時を優先。バッファや古い進捗の再読込で戻さない。
            incoming_time = str(row[5]) if len(row) > 5 else ""
            previous_time = str(previous_row[5]) if len(previous_row) > 5 else ""
            if incoming_rank > previous_rank or (
                incoming_rank == previous_rank and incoming_time >= previous_time
            ):
                merged[position] = row
        return merged

    @staticmethod
    def _parse_row_index(value, row_index_by_user, user_id):
        try:
            return int(str(value).strip())
        except ValueError:
            return row_index_by_user.get(user_id, 10**9)

    def _parse_pref_index(self, value):
        try:
            pref_index = int(str(value).strip())
        except ValueError:
            return None
        if pref_index not in {1, 2}:
            return None
        return pref_index

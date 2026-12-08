"""入力読込 → 進捗復元 → ワーカー実行 → 最終出力、の順序をまとめる。"""

from core.account_worker import (
    BrowserWorkerBase,
    SimpleAccountWorker,
    should_stop_for_network_error,
    stop_if_network_error,
)
from core.lottery_progress import ProgressReporter, SimpleProgressTracker
from core.lottery_sheets import SheetsClient as _DefaultSheetsClient
from core.storage import create_storage_client, get_storage_mode
from core.stop_control import create_stop_api, env_stop_requested

SheetsClient = _DefaultSheetsClient
from core.worker_pool import run_workers

__all__ = [
    "BrowserWorkerBase",
    "SimpleAccountWorker",
    "should_stop_for_network_error",
    "stop_if_network_error",
    "create_stop_api",
    "env_stop_requested",
    "run_workers",
    "load_input_rows",
    "build_row_index_by_user",
    "count_pending_users",
    "run_simple_account_tool",
]


def load_input_rows(sheets, header_text="会員番号"):
    raw_rows = sheets.read_input_rows()
    rows = []
    for idx, row in enumerate(raw_rows, start=1):
        if not row:
            continue
        if str(row[0]).strip() == header_text:
            continue
        rows.append((idx, row))
    return rows


def build_row_index_by_user(rows):
    index_map = {}
    for row_index, row in rows:
        if not row or not str(row[0]).strip():
            continue
        user_id = str(row[0]).strip()
        if user_id not in index_map:
            index_map[user_id] = row_index
    return index_map


def count_pending_users(rows, is_done_func):
    total = 0
    for _, row in rows:
        if not row or not str(row[0]).strip():
            continue
        user_id = str(row[0]).strip()
        if not is_done_func(user_id):
            total += 1
    return total


def run_simple_account_tool(
    config,
    output_header,
    worker_factory,
    should_stop_func,
    *,
    progress_label_formatter=None,
    completion_message="🎉 すべて完了しました。",
):
    if SheetsClient is not _DefaultSheetsClient or get_storage_mode(config) == "sheets":
        sheets = SheetsClient(config, output_header)
    else:
        sheets = create_storage_client(
            config,
            output_header,
            tool_key=getattr(config, "tool_key", ""),
        )
    if progress_label_formatter:
        progress = SimpleProgressTracker(sheets, output_header, progress_label_formatter)
    else:
        progress = SimpleProgressTracker(sheets, output_header)

    sheets.ensure_progress_header(["行番号"] + output_header)
    sheets.ensure_output_header(output_header)
    rows = load_input_rows(sheets)
    row_index_by_user = build_row_index_by_user(rows)
    # 転記成功後だけ旧進捗を削除し、今回の処理分は新しい進捗へ記録する。
    restored = progress.flush_progress_to_output(row_index_by_user, delete_progress=True)
    if restored:
        print(f"♻ 進捗シートから記録シートへ復元: {restored}行")

    progress.load_done_ids()
    stats = progress.last_load_stats
    print(
        f"✅ 既に完了済み: {len(progress.done_ids)}件"
        f"（記録={stats['output_done']} 進捗={stats['progress_done']}）"
    )

    total_pending = count_pending_users(rows, progress.is_done)
    reporter = ProgressReporter(total_pending)
    progress.set_reporter(reporter)
    reporter.start()

    run_workers(
        rows,
        config.workers,
        worker_factory=lambda: worker_factory(config, progress),
        should_stop_func=should_stop_func,
    )

    if should_stop_func():
        print("⏸ 停止しました。保存済み進捗を保持しています。")
        return
    progress.flush_progress_to_output(row_index_by_user)
    print(completion_message)

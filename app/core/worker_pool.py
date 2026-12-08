"""入力行をワーカーへ配り、終了と起動失敗を呼び出し元に返す。"""

import threading
import traceback
from queue import Empty, Queue

from core.errors import StopRequestedError
from core.stop_control import env_stop_requested


class WorkerPoolError(RuntimeError):
    pass


def run_workers(rows, workers, worker_factory, should_stop_func, queue_poll_sec=0.5):
    pending = Queue()
    for item in rows:
        pending.put(item)
    if pending.empty() or should_stop_func():
        return

    failures = []
    active_workers = []
    lock = threading.Lock()
    interrupted = threading.Event()

    def stopping():
        return interrupted.is_set() or should_stop_func()

    def record_failure(exc):
        with lock:
            failures.append(exc)

    def work():
        worker = None
        try:
            while not stopping():
                try:
                    row_index, row = pending.get_nowait()
                except Empty:
                    return
                if worker is None:
                    try:
                        if stopping():
                            return
                        worker = worker_factory()
                        with lock:
                            active_workers.append(worker)
                    except StopRequestedError:
                        if not stopping():
                            record_failure(StopRequestedError("ワーカー起動が中断されました"))
                        return
                    except Exception as exc:
                        pending.put((row_index, row))
                        record_failure(exc)
                        return
                if stopping():
                    return
                try:
                    worker.process_row(row_index, row)
                except StopRequestedError as exc:
                    if not stopping():
                        record_failure(exc)
                    return
                except Exception as exc:
                    if not stopping() and not _handle_worker_exception(worker, row_index, row, exc):
                        record_failure(exc)
        finally:
            if worker is not None:
                try:
                    worker.close()
                except Exception as exc:
                    if not stopping():
                        record_failure(exc)

    threads = [
        threading.Thread(target=work, name=f"account-worker-{index + 1}", daemon=True)
        for index in range(min(max(1, workers), pending.qsize()))
    ]
    try:
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    except BaseException:
        interrupted.set()
        with lock:
            resources = list(active_workers)
        for worker in resources:
            threading.Thread(target=worker.close, name="interrupted-worker-cleanup", daemon=True).start()
        raise

    if failures and not stopping():
        raise WorkerPoolError(
            f"ワーカーの起動・終了・例外処理に失敗しました（{len(failures)}件）。"
            "保存済み進捗は保持しています。原因を確認して再実行してください。"
        ) from failures[0]


def _handle_worker_exception(worker, row_index, row, exc):
    print(f"❌ ワーカー例外: row={row_index} error={type(exc).__name__}: {exc}")
    traceback.print_exc()
    if env_stop_requested():
        return True
    handler = getattr(worker, "handle_unexpected_error", None)
    if callable(handler):
        try:
            handler(row_index, row, exc)
            return True
        except Exception as hook_exc:
            print(
                "⚠ ワーカー例外後処理にも失敗: "
                f"row={row_index} error={type(hook_exc).__name__}: {hook_exc}"
            )
            traceback.print_exc()
    return False

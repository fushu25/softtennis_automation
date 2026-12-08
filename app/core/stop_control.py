"""ツール内の停止要求と、そのツールが登録したブラウザ資源を管理する。"""

import os
import threading
import time


def env_stop_requested():
    stop_file = os.environ.get("LOTTERY_STOP_FILE", "").strip()
    return os.environ.get("LOTTERY_STOP") == "1" or bool(stop_file and os.path.exists(stop_file))


class StopController:
    def __init__(self):
        self._event = threading.Event()
        self._lock = threading.Lock()
        self._procs = {}
        self._drivers = {}
        self._closing = set()
        self._cleanup_threads = set()

    def request_stop(self):
        self._event.set()
        self._quit_drivers()

    def should_stop(self):
        return self._event.is_set() or env_stop_requested()

    def register_driver_process(self, resource):
        if not resource:
            return
        with self._lock:
            if hasattr(resource, "quit"):
                self._drivers[id(resource)] = resource
            elif getattr(resource, "pid", None):
                self._procs[id(resource)] = resource
        if self.should_stop():
            self._quit_drivers()

    def request_force_stop(self):
        self._event.set()
        self._quit_drivers()
        with self._lock:
            procs = list(self._procs.values())
            self._procs.clear()
        if procs:
            self._start_cleanup(lambda: self._terminate_processes(procs))

    @staticmethod
    def _terminate_processes(processes):
        for process in processes:
            try:
                process.terminate()
            except Exception:
                pass
        time.sleep(0.5)
        for process in processes:
            try:
                process.kill()
            except Exception:
                pass

    def reset(self):
        with self._lock:
            if self._drivers or self._procs or self._closing or self._cleanup_threads:
                raise RuntimeError("前回のブラウザ終了処理が残っています。終了を待って再実行してください。")
            self._event.clear()

    def _start_cleanup(self, action):
        def run():
            try:
                action()
            finally:
                with self._lock:
                    self._cleanup_threads.discard(threading.current_thread())

        thread = threading.Thread(target=run, name="browser-cleanup", daemon=True)
        with self._lock:
            self._cleanup_threads.add(thread)
            thread.start()

    def wait_for_cleanup(self, timeout=2):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            with self._lock:
                threads = list(self._cleanup_threads)
                if not threads and not self._closing:
                    return True
            for thread in threads:
                thread.join(max(0, deadline - time.monotonic()))
            if not threads:
                time.sleep(0.01)
        return False

    def _claim_driver(self, driver):
        with self._lock:
            key = id(driver)
            if key not in self._drivers or key in self._closing:
                return False
            self._closing.add(key)
            return True

    def close_driver(self, driver):
        if self._claim_driver(driver):
            self._close_driver(driver)

    def _close_driver(self, driver):
        process = getattr(getattr(driver, "service", None), "process", None)
        try:
            driver.quit()
        except Exception:
            try:
                driver.close()
            except Exception:
                pass
        finally:
            with self._lock:
                self._drivers.pop(id(driver), None)
                self._procs.pop(id(process), None)
                self._closing.discard(id(driver))

    def _quit_drivers(self):
        with self._lock:
            drivers = list(self._drivers.values())
        for driver in drivers:
            if self._claim_driver(driver):
                self._start_cleanup(lambda owned_driver=driver: self._close_driver(owned_driver))


def create_stop_api():
    stop = StopController()
    return (
        stop,
        stop.request_stop,
        stop.should_stop,
        stop.register_driver_process,
        stop.request_force_stop,
    )

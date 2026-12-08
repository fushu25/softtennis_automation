import importlib.util
import os
import signal
import subprocess
import sys
import threading
import traceback
from datetime import datetime
from pathlib import Path

from .constants import RUN_DIR
from .logging_utils import ensure_dir
from .process_lifecycle import OwnedToolProcess
from core.stop_control import env_stop_requested
from core.errors import StopRequestedError


APP_DIR = Path(__file__).resolve().parents[1]


def resource_path(rel_name):
    base = Path(getattr(sys, "_MEIPASS", APP_DIR))
    return base / rel_name


def ensure_module_search_path(script_path):
    path = Path(script_path).resolve()
    base = path.parent.parent if path.parent.name in {"tools", "core", "scripts"} else path.parent
    base_str = str(base)
    if base_str not in sys.path:
        sys.path.insert(0, base_str)


def load_tool_module(script_path):
    ensure_module_search_path(script_path)
    spec = importlib.util.spec_from_file_location(script_path.stem, script_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def create_stop_file_path():
    ensure_dir(RUN_DIR)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    return RUN_DIR / f"stop_{stamp}_{os.getpid()}.flag"


def write_stop_file(stop_file_path):
    if not stop_file_path:
        return
    try:
        path = Path(stop_file_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(datetime.now().isoformat(sep=" ", timespec="seconds"), encoding="utf-8")
    except OSError:
        pass


def remove_stop_file(stop_file_path):
    if not stop_file_path:
        return
    try:
        Path(stop_file_path).unlink(missing_ok=True)
    except OSError:
        pass


def build_tool_subprocess_command(filename):
    if getattr(sys, "frozen", False):
        return [sys.executable, "--run-tool", filename]
    return [sys.executable, str(APP_DIR / "launcher.py"), "--run-tool", filename]


def build_tool_subprocess_env(stop_file_path):
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["LOTTERY_STOP_FILE"] = str(stop_file_path)
    env.pop("LOTTERY_STOP", None)
    return env


def start_tool_subprocess(filename, stop_file_path):
    cmd = build_tool_subprocess_command(filename)
    if getattr(sys, "frozen", False):
        cwd = Path(sys.executable).resolve().parent
    else:
        cwd = APP_DIR
    return OwnedToolProcess(
        cmd,
        cwd=str(cwd),
        env=build_tool_subprocess_env(stop_file_path),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )


def request_process_stop(process, stop_file_path):
    write_stop_file(stop_file_path)
    if not process or process.poll() is not None:
        return
    process.request_stop()


def request_process_force_stop(process, stop_file_path):
    write_stop_file(stop_file_path)
    kill_process(process)


def kill_process(process):
    if process:
        process.kill_tree()


def run_tool_cli(filename):
    try:
        sys.stdout.reconfigure(line_buffering=True)
        sys.stderr.reconfigure(line_buffering=True)
    except Exception:
        pass

    script_path = resource_path(filename)
    if not script_path.exists():
        print(f"ファイルが見つかりません: {script_path}", file=sys.stderr, flush=True)
        return 2

    module = None
    stop_state = {"requested": False}
    finished = threading.Event()

    def _handle_stop_signal(signum, _frame):
        stop_state["requested"] = True
        os.environ["LOTTERY_STOP"] = "1"

    def watch_stop():
        while not finished.wait(0.1):
            if module and env_stop_requested():
                stop_state["requested"] = True
                print("\n=== 停止要求を受信 ===", flush=True)
                if hasattr(module, "request_stop"):
                    module.request_stop()
                return

    for sig_name in ("SIGTERM", "SIGINT"):
        sig = getattr(signal, sig_name, None)
        if sig is None:
            continue
        try:
            signal.signal(sig, _handle_stop_signal)
        except Exception:
            pass

    try:
        module = load_tool_module(script_path)
        if not hasattr(module, "main"):
            raise RuntimeError(f"main() が見つかりません: {script_path.name}")
        if env_stop_requested():
            return 130
        threading.Thread(target=watch_stop, name="tool-stop-watcher", daemon=True).start()
        module.main()
        module_stopped = getattr(module, "should_stop", lambda: False)()
        return 130 if stop_state["requested"] or env_stop_requested() or module_stopped else 0
    except StopRequestedError:
        print("\n=== 停止しました ===", flush=True)
        return 130
    except KeyboardInterrupt:
        print("\n=== 停止しました ===", flush=True)
        return 130
    except SystemExit as exc:
        code = exc.code
        if code is None:
            return 0
        if isinstance(code, int):
            return code
        print(code, file=sys.stderr, flush=True)
        return 1
    except Exception:
        if stop_state["requested"]:
            print("\n=== 停止しました ===", flush=True)
            return 130
        traceback.print_exc()
        return 1
    finally:
        finished.set()
        if module and hasattr(module, "request_stop"):
            try:
                module.request_stop()
                controller = getattr(module, "STOP", None)
                if controller and hasattr(controller, "wait_for_cleanup"):
                    controller.wait_for_cleanup(timeout=2)
            except Exception:
                print("⚠ ブラウザ終了処理に失敗しました。", file=sys.stderr, flush=True)
                traceback.print_exc()

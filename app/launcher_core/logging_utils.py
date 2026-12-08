from datetime import datetime

from .constants import LOG_DIR


def ensure_dir(path):
    path.mkdir(parents=True, exist_ok=True)


def get_log_path():
    ensure_dir(LOG_DIR)
    stamp = datetime.now().strftime("%Y%m%d")
    return LOG_DIR / f"launcher_{stamp}.log"


def append_log_file(text):
    if not text:
        return
    try:
        log_path = get_log_path()
        with log_path.open("a", encoding="utf-8") as f:
            f.write(text)
    except OSError:
        pass

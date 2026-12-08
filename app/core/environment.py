"""環境変数から文字列・正の整数・パスを読む。外部サービスには接続しない。"""

import os
from pathlib import Path


def env_str(name, default):
    value = os.getenv(name, "").strip()
    return value if value else default


def env_int(name, default):
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value >= 1 else default


def env_path(name, default):
    raw = os.getenv(name, "").strip()
    return Path(raw) if raw else default


def resolve_workers(default):
    return env_int("LOTTERY_WORKERS", default)

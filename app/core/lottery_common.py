"""旧importとの互換窓口。新しいコードは各責務のモジュールを直接参照する。"""

from core.browser import BaseBrowser
from core.environment import env_int, env_path, env_str, resolve_workers
from core.errors import (
    LoginSkipError,
    NetworkUnavailableError,
    TransientSiteError,
    NETWORK_ERROR_TOKENS,
    TRANSIENT_SITE_ERROR_TOKENS,
    is_network_error,
    is_transient_site_error,
    is_transient_site_error_text,
)
from core.lottery_sheets import build_sheets_service
from core.stop_control import StopController
from core.text_normalizer import TextNormalizer

__all__ = [
    "BaseBrowser",
    "LoginSkipError",
    "NetworkUnavailableError",
    "TransientSiteError",
    "NETWORK_ERROR_TOKENS",
    "TRANSIENT_SITE_ERROR_TOKENS",
    "StopController",
    "TextNormalizer",
    "build_sheets_service",
    "env_int",
    "env_path",
    "env_str",
    "resolve_workers",
    "is_network_error",
    "is_transient_site_error",
    "is_transient_site_error_text",
]

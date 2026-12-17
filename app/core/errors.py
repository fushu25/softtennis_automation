"""ログイン不可・一時的なサイトエラー・接続断を分類する。"""

import re


class StopRequestedError(RuntimeError):
    """停止要求により処理を中断した。業務エラーとして再試行しない。"""


class SubmissionOutcomeUnknownError(RuntimeError):
    """送信実行後の結果確認に失敗し、到達済みかどうか不明。自動再試行しない。"""


class LoginSkipError(Exception):
    def __init__(self, reason, kind="login"):
        super().__init__(reason)
        self.reason = reason
        self.kind = kind


class NetworkUnavailableError(RuntimeError):
    pass


class TransientSiteError(RuntimeError):
    pass


TRANSIENT_SITE_ERROR_TOKENS = (
    "データ通信を正しく行うことができませんでした",
    "時間をあけ再度操作を行って下さい",
    "時間をあけ再度操作を行ってください",
)


NETWORK_ERROR_TOKENS = (
    # These are treated as environment-level failures. When one appears, all
    # workers stop so the user can restore Wi-Fi/VPN/DNS/proxy state before
    # retrying. Transient site-side failures such as timeout/reset/closed are
    # intentionally not included; those should use the normal per-account retry.
    "err_internet_disconnected",
    "err_network_changed",
    "err_name_not_resolved",
    "err_address_unreachable",
    "err_tunnel_connection_failed",
    "err_proxy_connection_failed",
    "dns_probe_finished_no_internet",
    "dns_probe_finished_nxdomain",
    "nameresolutionerror",
    "temporary failure in name resolution",
    "network is unreachable",
    "no route to host",
    "nodename nor servname provided",
    "could not resolve host",
    "internet connection appears to be offline",
)


def _exception_text(exc):
    seen = set()
    parts = []
    current = exc
    while current and id(current) not in seen:
        seen.add(id(current))
        parts.append(f"{type(current).__name__}: {current}")
        current = getattr(current, "__cause__", None) or getattr(current, "__context__", None)
    return " ".join(parts).lower()


def is_network_error(exc):
    if isinstance(exc, NetworkUnavailableError):
        return True
    text = _exception_text(exc)
    return any(token in text for token in NETWORK_ERROR_TOKENS)


def is_transient_site_error_text(text):
    normalized = re.sub(r"\s+", "", str(text or ""))
    return any(token in normalized for token in TRANSIENT_SITE_ERROR_TOKENS)


def is_transient_site_error(exc):
    if isinstance(exc, TransientSiteError):
        return True
    return is_transient_site_error_text(_exception_text(exc))

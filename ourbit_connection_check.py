"""Read-only OURBIT Futures order/trade history API check. Never places or changes orders."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
from typing import Any
from urllib.parse import quote

import requests

BASE_URL = os.getenv("OURBIT_FUTURES_API_BASE_URL", "https://contract.ourbit.com").rstrip("/")
HISTORY_CHECKS = (
    ("/api/v1/private/order/list/history_orders", {"page_num": "1", "page_size": "20"}),
    ("/api/v1/private/order/list/order_deals", {"page_num": "1", "page_size": "20", "symbol": "BTC_USDT"}),
)


def request_params_string(params: dict[str, str] | None = None) -> str:
    """OURBIT GET signing: alphabetically sorted key=value pairs, URL-encoded values."""
    if not params:
        return ""
    return "&".join(
        f"{key}={quote(str(value), safe='~-._')}"
        for key, value in sorted(params.items())
    )


def make_signature(api_key: str, timestamp_ms: str, secret: str, params: dict[str, str] | None = None) -> str:
    payload = f"{api_key}{timestamp_ms}{request_params_string(params)}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()


def _check_payload(response: Any) -> tuple[bool, str]:
    if response.status_code in (401, 403):
        return False, "authentication_or_permission_denied"
    if response.status_code >= 400:
        return False, f"http_{response.status_code}"
    try:
        payload = response.json()
    except (ValueError, json.JSONDecodeError):
        return False, "unexpected_non_json_response"
    if not isinstance(payload, dict):
        return False, "unexpected_response_shape"

    success = payload.get("success")
    code = payload.get("code")
    message = str(payload.get("message", "")).lower()
    if success is False or code in (401, 10072, 10073) or "no authority" in message or "permission" in message:
        return False, "authentication_or_permission_denied"
    # Futures endpoints commonly use code=200. An empty list is a valid history result.
    if success is True or code in (0, 200) or isinstance(payload.get("data"), (dict, list)):
        return True, "ok"
    return False, "unrecognized_api_response"


def check_connection(
    api_key: str,
    api_secret: str,
    *,
    session: Any = requests,
    timestamp_ms: str | None = None,
) -> tuple[bool, str]:
    if not api_key or not api_secret:
        return False, "missing_credentials"

    timestamp = timestamp_ms or str(int(time.time() * 1000))
    for path, params in HISTORY_CHECKS:
        headers = {
            "ApiKey": api_key,
            "Request-Time": timestamp,
            "Signature": make_signature(api_key, timestamp, api_secret, params),
            "Content-Type": "application/json",
        }
        try:
            response = session.get(
                f"{BASE_URL}{path}", params=params, headers=headers, timeout=15
            )
        except requests.RequestException:
            return False, "network_error"
        ok, result = _check_payload(response)
        if not ok:
            return False, result

    # Do not expose returned records, account data, keys, or secrets in logs.
    return True, "authenticated_futures_history_read_only"


def main() -> int:
    ok, result = check_connection(
        os.getenv("OURBIT_API_KEY", ""),
        os.getenv("OURBIT_API_SECRET", ""),
    )
    print(f"OURBIT_FUTURES_READ_ONLY_CHECK={result}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Read-only OURBIT Futures API credential check. Never places or changes orders."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import sys
import time
from typing import Any

import requests

BASE_URL = os.getenv("OURBIT_FUTURES_API_BASE_URL", "https://contract.ourbit.com").rstrip("/")
ASSETS_PATH = "/api/v1/private/account/assets"


def make_signature(api_key: str, timestamp_ms: str, secret: str, params: str = "") -> str:
    payload = f"{api_key}{timestamp_ms}{params}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()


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
    headers = {
        "ApiKey": api_key,
        "Request-Time": timestamp,
        "Signature": make_signature(api_key, timestamp, api_secret),
        "Content-Type": "application/json",
    }

    try:
        response = session.get(f"{BASE_URL}{ASSETS_PATH}", headers=headers, timeout=15)
    except requests.RequestException:
        return False, "network_error"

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

    if success is False or code in (401, 10072, 10073) or "no authority" in message:
        return False, "authentication_or_permission_denied"
    if success is True or code in (0, 200) or isinstance(payload.get("data"), (dict, list)):
        return True, "authenticated_read_only"

    return False, "unrecognized_api_response"


def main() -> int:
    ok, result = check_connection(
        os.getenv("OURBIT_API_KEY", ""),
        os.getenv("OURBIT_API_SECRET", ""),
    )
    # Do not print response bodies, keys, secrets, or account balances.
    print(f"OURBIT_FUTURES_READ_ONLY_CHECK={result}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

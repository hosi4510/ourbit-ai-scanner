"""Read-only OURBIT USDT-M private API client.

This module deliberately exposes GET-only account/position inspection methods.
There are no order placement, leverage mutation, margin mutation or cancel methods.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import time
from typing import Any, Mapping
from urllib.parse import quote

import requests


DEFAULT_BASE_URL = "https://contract.ourbit.com"


def _query_string(params: Mapping[str, Any] | None) -> str:
    if not params:
        return ""
    parts = []
    for key in sorted(params):
        value = params[key]
        if value is None:
            continue
        encoded = quote(str(value), safe="-_.~").replace("%20", "%20")
        parts.append(f"{quote(str(key), safe='-_.~')}={encoded}")
    return "&".join(parts)


def signature_for_get(api_key: str, secret_key: str, timestamp_ms: str,
                      params: Mapping[str, Any] | None = None) -> str:
    if not api_key or not secret_key:
        raise ValueError("OURBIT API credentials are required")
    payload = api_key + timestamp_ms + _query_string(params)
    return hmac.new(secret_key.encode("utf-8"), payload.encode("utf-8"),
                    hashlib.sha256).hexdigest()


class OurbitReadOnlyClient:
    """Allow-listed, authenticated GET-only adapter for the contract API."""

    def __init__(self, api_key: str | None = None, secret_key: str | None = None,
                 base_url: str = DEFAULT_BASE_URL,
                 session: requests.Session | None = None,
                 timeout: float = 12.0, clock_ms=None):
        self.api_key = api_key if api_key is not None else os.getenv("OURBIT_API_KEY", "")
        self.secret_key = secret_key if secret_key is not None else os.getenv("OURBIT_API_SECRET", "")
        if not self.api_key or not self.secret_key:
            raise ValueError("Set OURBIT_API_KEY and OURBIT_API_SECRET as repository secrets")
        self.base_url = base_url.rstrip("/")
        self.session = session or requests.Session()
        self.timeout = timeout
        self.clock_ms = clock_ms or (lambda: int(time.time() * 1000))

    def _get(self, path: str, params: Mapping[str, Any] | None = None) -> Any:
        # Restrict paths so this client cannot be repurposed as an arbitrary API proxy.
        allowed = {
            "/api/v1/private/account/assets",
            "/api/v1/private/account/asset/USDT",
            "/api/v1/private/account/risk_limit",
            "/api/v1/private/position/leverage",
            "/api/v1/private/position/list/history_positions",
        }
        is_open_orders = path.startswith("/api/v1/private/order/list/open_orders/")
        if path not in allowed and not is_open_orders:
            raise ValueError("Endpoint is not in the read-only allow-list")
        if is_open_orders:
            symbol_in_path = path.rsplit("/", 1)[-1]
            if not symbol_in_path.endswith("_USDT") or "/" in symbol_in_path:
                raise ValueError("Only USDT-M open-order paths are allowed")
        timestamp = str(self.clock_ms())
        headers = {
            "ApiKey": self.api_key,
            "Request-Time": timestamp,
            "Signature": signature_for_get(self.api_key, self.secret_key, timestamp, params),
            "Content-Type": "application/json",
            "Recv-Window": "5000",
        }
        response = self.session.get(
            self.base_url + path, params=dict(params or {}), headers=headers,
            timeout=self.timeout,
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise RuntimeError("Unexpected OURBIT API response shape")
        code = payload.get("code")
        if code not in (None, 0, 200, "0", "200"):
            raise RuntimeError(f"OURBIT API rejected read-only request (code={code})")
        return payload.get("data", payload)

    def account_assets(self) -> Any:
        return self._get("/api/v1/private/account/assets")

    def usdt_asset(self) -> Any:
        return self._get("/api/v1/private/account/asset/USDT")

    def risk_limits(self) -> Any:
        return self._get("/api/v1/private/account/risk_limit")

    def leverage(self, symbol: str) -> Any:
        if not symbol.endswith("_USDT"):
            raise ValueError("Only USDT-M perpetual symbols are supported")
        return self._get("/api/v1/private/position/leverage", {"symbol": symbol})

    def open_orders(self, symbol: str, page_num: int = 1, page_size: int = 50) -> Any:
        if not symbol.endswith("_USDT"):
            raise ValueError("Only USDT-M perpetual symbols are supported")
        if page_num < 1 or not 1 <= page_size <= 100:
            raise ValueError("Invalid pagination")
        return self._get(
            f"/api/v1/private/order/list/open_orders/{symbol}",
            {"page_num": page_num, "page_size": page_size},
        )

import hashlib
import hmac
import unittest
from urllib.parse import parse_qs

from ourbit_readonly_api import (
    OurbitReadOnlyClient,
    _query_string,
    signature_for_get,
)


class FakeResponse:
    def __init__(self, payload, status=200):
        self.payload = payload
        self.status = status
    def raise_for_status(self):
        if self.status >= 400:
            raise RuntimeError("http error")
    def json(self):
        return self.payload


class FakeSession:
    def __init__(self, payload=None):
        self.payload = payload or {"code": 200, "data": {"ok": True}}
        self.calls = []
    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append((url, params, headers, timeout))
        return FakeResponse(self.payload)


class ReadOnlyApiTests(unittest.TestCase):
    def test_query_string_is_sorted_and_encoded(self):
        self.assertEqual(_query_string({"symbol": "BTC_USDT", "page_num": 2}),
                         "page_num=2&symbol=BTC_USDT")

    def test_signature_matches_hmac_sha256(self):
        payload = "key1231700000000000page_num=1&symbol=BTC_USDT"
        expected = hmac.new(b"secret", payload.encode(), hashlib.sha256).hexdigest()
        self.assertEqual(signature_for_get("key123", "secret", "1700000000000",
                                           {"symbol": "BTC_USDT", "page_num": 1}), expected)

    def test_missing_credentials_fail_closed(self):
        with self.assertRaises(ValueError):
            OurbitReadOnlyClient(api_key="", secret_key="")

    def test_account_assets_uses_signed_get(self):
        session = FakeSession()
        client = OurbitReadOnlyClient("key", "secret", session=session,
                                      clock_ms=lambda: 1700000000000)
        self.assertEqual(client.account_assets(), {"ok": True})
        url, params, headers, timeout = session.calls[0]
        self.assertTrue(url.endswith("/api/v1/private/account/assets"))
        self.assertEqual(headers["ApiKey"], "key")
        self.assertEqual(headers["Request-Time"], "1700000000000")
        self.assertEqual(headers["Signature"], signature_for_get(
            "key", "secret", "1700000000000", None))

    def test_rejects_non_usdt_contract(self):
        client = OurbitReadOnlyClient("key", "secret", session=FakeSession())
        with self.assertRaises(ValueError):
            client.leverage("BTC_USD")

    def test_endpoint_allowlist_rejects_order_submission(self):
        client = OurbitReadOnlyClient("key", "secret", session=FakeSession())
        with self.assertRaises(ValueError):
            client._get("/api/v1/private/order/submit", {"symbol": "BTC_USDT"})

    def test_open_orders_uses_contract_path_and_signed_pagination(self):
        session = FakeSession()
        client = OurbitReadOnlyClient("key", "secret", session=session,
                                      clock_ms=lambda: 1700000000000)
        client.open_orders("BTC_USDT", page_num=2, page_size=25)
        url, params, headers, timeout = session.calls[0]
        self.assertTrue(url.endswith("/api/v1/private/order/list/open_orders/BTC_USDT"))
        self.assertEqual(params, {"page_num": 2, "page_size": 25})
        self.assertEqual(headers["Signature"], signature_for_get(
            "key", "secret", "1700000000000", params))

    def test_api_error_is_not_returned_as_success(self):
        session = FakeSession({"code": 1001, "msg": "bad signature"})
        client = OurbitReadOnlyClient("key", "secret", session=session)
        with self.assertRaisesRegex(RuntimeError, "rejected"):
            client.account_assets()


if __name__ == "__main__":
    unittest.main()

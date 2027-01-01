import unittest
from unittest.mock import Mock

from ourbit_connection_check import (
    check_connection,
    make_signature,
    request_params_string,
)


class OurbitConnectionCheckTests(unittest.TestCase):
    def test_signature_is_hmac_sha256_hex(self):
        signature = make_signature("key", "1700000000000", "secret")
        self.assertEqual(len(signature), 64)
        self.assertTrue(all(c in "0123456789abcdef" for c in signature))

    def test_get_params_are_sorted_and_encoded_for_signing(self):
        self.assertEqual(
            request_params_string({"symbol": "BTC_USDT", "page_size": "20", "page_num": "1"}),
            "page_num=1&page_size=20&symbol=BTC_USDT",
        )

    def test_missing_credentials_fail_closed(self):
        ok, result = check_connection("", "secret")
        self.assertFalse(ok)
        self.assertEqual(result, "missing_credentials")

    def test_both_futures_history_endpoints_are_read_only_and_authenticated(self):
        session = Mock()
        response = Mock()
        response.status_code = 200
        response.json.return_value = {"code": 200, "data": []}
        session.get.return_value = response

        ok, result = check_connection(
            "key", "secret", session=session, timestamp_ms="1700000000000"
        )
        self.assertTrue(ok)
        self.assertEqual(result, "authenticated_futures_history_read_only")
        self.assertEqual(session.get.call_count, 2)

        first = session.get.call_args_list[0]
        self.assertTrue(first.args[0].endswith("/api/v1/private/order/list/history_orders"))
        self.assertEqual(first.kwargs["params"], {"page_num": "1", "page_size": "20"})
        self.assertEqual(first.kwargs["headers"]["ApiKey"], "key")
        self.assertEqual(first.kwargs["headers"]["Request-Time"], "1700000000000")
        self.assertNotIn("secret", str(first.kwargs["headers"]))

        second = session.get.call_args_list[1]
        self.assertTrue(second.args[0].endswith("/api/v1/private/order/list/order_deals"))
        self.assertEqual(second.kwargs["params"]["symbol"], "BTC_USDT")
        self.assertEqual(second.kwargs["headers"]["Signature"],
                         make_signature("key", "1700000000000", "secret",
                                        second.kwargs["params"]))

    def test_permission_denied_response(self):
        session = Mock()
        response = Mock()
        response.status_code = 200
        response.json.return_value = {
            "success": False, "code": 401, "message": "No authority!"
        }
        session.get.return_value = response
        ok, result = check_connection(
            "key", "secret", session=session, timestamp_ms="1700000000000"
        )
        self.assertFalse(ok)
        self.assertEqual(result, "authentication_or_permission_denied")
        self.assertEqual(session.get.call_count, 1)

    def test_http_auth_failure(self):
        session = Mock()
        response = Mock()
        response.status_code = 401
        session.get.return_value = response
        ok, result = check_connection(
            "key", "secret", session=session, timestamp_ms="1700000000000"
        )
        self.assertFalse(ok)
        self.assertEqual(result, "authentication_or_permission_denied")


if __name__ == "__main__":
    unittest.main()

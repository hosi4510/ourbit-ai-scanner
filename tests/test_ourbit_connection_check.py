import unittest
from unittest.mock import Mock

from ourbit_connection_check import check_connection, make_signature


class OurbitConnectionCheckTests(unittest.TestCase):
    def test_signature_is_hmac_sha256_hex(self):
        signature = make_signature("key", "1700000000000", "secret")
        self.assertEqual(len(signature), 64)
        self.assertTrue(all(c in "0123456789abcdef" for c in signature))

    def test_missing_credentials_fail_closed(self):
        ok, result = check_connection("", "secret")
        self.assertFalse(ok)
        self.assertEqual(result, "missing_credentials")

    def test_successful_read_only_response(self):
        session = Mock()
        session.get.return_value.status_code = 200
        session.get.return_value.json.return_value = {"success": True, "data": {}}
        ok, result = check_connection("key", "secret", session=session, timestamp_ms="1700000000000")
        self.assertTrue(ok)
        self.assertEqual(result, "authenticated_read_only")
        args, kwargs = session.get.call_args
        self.assertTrue(args[0].endswith("/api/v1/private/account/assets"))
        self.assertEqual(kwargs["headers"]["ApiKey"], "key")
        self.assertEqual(kwargs["headers"]["Request-Time"], "1700000000000")
        self.assertNotIn("secret", str(kwargs["headers"]))

    def test_permission_denied_response(self):
        session = Mock()
        session.get.return_value.status_code = 200
        session.get.return_value.json.return_value = {
            "success": False, "code": 401, "message": "No authority!"
        }
        ok, result = check_connection("key", "secret", session=session, timestamp_ms="1700000000000")
        self.assertFalse(ok)
        self.assertEqual(result, "authentication_or_permission_denied")

    def test_http_auth_failure(self):
        session = Mock()
        session.get.return_value.status_code = 401
        ok, result = check_connection("key", "secret", session=session, timestamp_ms="1700000000000")
        self.assertFalse(ok)
        self.assertEqual(result, "authentication_or_permission_denied")


if __name__ == "__main__":
    unittest.main()

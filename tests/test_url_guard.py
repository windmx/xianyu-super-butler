import os
import unittest
from unittest import mock

from app.services.url_guard import UnsafeUrlError, private_urls_allowed, validate_public_http_url


class UrlGuardTests(unittest.TestCase):
    def test_rejects_non_http_scheme(self):
        with self.assertRaises(UnsafeUrlError):
            validate_public_http_url("ftp://example.com/a")

    def test_rejects_localhost(self):
        with self.assertRaises(UnsafeUrlError):
            validate_public_http_url("http://localhost/api", require_resolvable=False)

    def test_rejects_metadata_host(self):
        with self.assertRaises(UnsafeUrlError):
            validate_public_http_url(
                "http://metadata.google.internal/latest",
                require_resolvable=False,
            )

    def test_rejects_private_literal_ip(self):
        with self.assertRaises(UnsafeUrlError):
            validate_public_http_url("http://127.0.0.1/secret", require_resolvable=False)
        with self.assertRaises(UnsafeUrlError):
            validate_public_http_url("http://192.168.1.1/", require_resolvable=False)
        with self.assertRaises(UnsafeUrlError):
            validate_public_http_url("http://10.0.0.8/", require_resolvable=False)

    def test_allow_private_env(self):
        with mock.patch.dict(os.environ, {"ALLOW_PRIVATE_URLS": "true"}):
            self.assertTrue(private_urls_allowed())
            self.assertEqual(
                validate_public_http_url("http://127.0.0.1/ok", allow_private=True),
                "http://127.0.0.1/ok",
            )

    def test_rejects_hostname_resolving_to_private(self):
        fake_infos = [
            (0, 0, 0, "", ("10.1.2.3", 80)),
        ]
        with mock.patch("socket.getaddrinfo", return_value=fake_infos):
            with self.assertRaises(UnsafeUrlError):
                validate_public_http_url("http://evil.example/")

    def test_require_resolvable_false_skips_dns(self):
        # 保存配置场景：假域名不应因 DNS 失败被拒
        self.assertEqual(
            validate_public_http_url(
                "https://example.test/hook",
                require_resolvable=False,
            ),
            "https://example.test/hook",
        )


if __name__ == "__main__":
    unittest.main()

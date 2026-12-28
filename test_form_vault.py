"""Tests locaux, sans ouverture du trousseau personnel."""
import unittest
from unittest.mock import patch

import form_vault as vault


class FormVaultTest(unittest.TestCase):
    def test_https_origin(self):
        self.assertEqual(vault.origin("https://Example.org:443/login"), "https://example.org")
        self.assertEqual(vault.origin("https://example.org:8443/path"), "https://example.org:8443")
        for invalid in ("http://example.org", "https://user@example.org", "file:///test",
                        "https://example.org:invalid", "https://"):
            self.assertFalse(vault.origin(invalid))

    def test_payment(self):
        self.assertFalse(vault.validate("payment", ["Démo", "1234", "12/30"]))
        for digits, expiry in (("1234567890123456", "12/30"), ("1234", "13/30")):
            self.assertTrue(vault.validate("payment", ["Démo", digits, expiry]))

    def test_secret_service(self):
        with patch.object(vault.Secret, "password_store_sync", return_value=True) as store:
            self.assertTrue(vault.save("login", [["https://example.org", "demo", "fictif"]]))
            args = store.call_args.args
            self.assertNotIn("fictif", str(args[:4]))
        with patch.object(vault.Secret, "password_lookup_sync", return_value=args[4]):
            self.assertEqual(vault.load("login")[0][1], "demo")
        with patch.object(vault.Secret, "password_clear_sync", return_value=True) as clear:
            self.assertTrue(vault.save("login", []))
            clear.assert_called_once_with(vault.SCHEMA, {"group": "login"}, None)

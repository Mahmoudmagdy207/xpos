# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""Restaurant features: WhatsApp order links, phone numbers and webhook signatures."""

import hashlib
import hmac
import time
import unittest
from unittest.mock import MagicMock, patch

from xpos.api import whatsapp


@patch("frappe.utils.password.get_encryption_key", return_value="test-key")
class TestOrderToken(unittest.TestCase):
	def test_round_trip(self, _key):
		token = whatsapp.make_order_token("+20 100 123 4567", hours=1)
		self.assertEqual(whatsapp.read_order_token(token), "201001234567")

	def test_tampered_token_is_refused(self, _key):
		token = whatsapp.make_order_token("201001234567", hours=1)
		body, sig = token.rsplit(".", 1)
		other = whatsapp.make_order_token("201009999999", hours=1).rsplit(".", 1)[0]
		self.assertIsNone(whatsapp.read_order_token(f"{other}.{sig}"))
		self.assertIsNone(whatsapp.read_order_token(f"{body}.{'0' * len(sig)}"))
		self.assertIsNone(whatsapp.read_order_token("garbage"))
		self.assertIsNone(whatsapp.read_order_token(None))

	def test_expired_token_is_refused(self, _key):
		token = whatsapp.make_order_token("201001234567", hours=1)
		with patch("xpos.api.whatsapp.time.time", return_value=time.time() + 7200):
			self.assertIsNone(whatsapp.read_order_token(token))


class TestPhones(unittest.TestCase):
	def test_normalize(self):
		self.assertEqual(whatsapp.normalize_phone("01001234567"), "201001234567")
		self.assertEqual(whatsapp.normalize_phone("+20 100-123-4567"), "201001234567")
		self.assertEqual(whatsapp.normalize_phone("00971501234567"), "971501234567")
		self.assertEqual(whatsapp.normalize_phone(None), "")


class TestWebhookSignature(unittest.TestCase):
	def _settings(self, secret):
		settings = MagicMock()
		settings.app_secret = secret
		settings.get_password.return_value = secret
		return settings

	def test_valid_and_invalid(self):
		raw = b'{"entry": []}'
		good = "sha256=" + hmac.new(b"s3cret", raw, hashlib.sha256).hexdigest()
		with patch("xpos.api.whatsapp.get_settings", return_value=self._settings("s3cret")):
			self.assertTrue(whatsapp._valid_signature(raw, good))
			self.assertFalse(whatsapp._valid_signature(raw, "sha256=" + "0" * 64))
			self.assertFalse(whatsapp._valid_signature(raw, None))

	def test_refused_without_secret(self):
		raw = b"{}"
		with patch("xpos.api.whatsapp.get_settings", return_value=self._settings(None)):
			self.assertFalse(whatsapp._valid_signature(raw, "sha256=whatever"))


class TestMessages(unittest.TestCase):
	def test_fill(self):
		self.assertEqual(whatsapp._fill("Order #{ticket}: {total}", ticket=7, total="90"), "Order #7: 90")
		self.assertEqual(whatsapp._fill(None, ticket=1), "")

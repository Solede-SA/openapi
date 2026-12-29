"""Rinnovo del token di openapi.com (openapi.api.oauth) col servizio simulato: ci si presenta con email e API Key
dell'account, la scadenza nuova finisce sulla Company, ogni risposta inattesa è un errore che non riporta mai il token."""

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

import frappe
import requests
from frappe.tests import IntegrationTestCase
from frappe.utils import add_months, now_datetime
from solede_common.cifratura import scrivi_password

from openapi.api import oauth

TOKEN = "0123456789abcdef01234567"
EMAIL = "conto@test.invalid"


def response(status_code, payload):
	return MagicMock(status_code=status_code, json=MagicMock(return_value=payload), text=str(payload))


def renewed(token=TOKEN, days=365):
	expire = (datetime.now(UTC) + timedelta(days=days)).isoformat(timespec="seconds")
	return response(200, {"success": True, "data": {"token": token, "expireAt": expire}})


class TestRenew(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		self.addCleanup(patch.stopall)
		self.addCleanup(frappe.db.rollback)
		self.company = frappe.get_all("Company", pluck="name")[0]
		frappe.db.set_value(
			"Company", self.company, {"custom_open_api_email": EMAIL, "custom_open_api_token_expiry": None}
		)
		# Token e chiave sono campi Password: nel documento gli asterischi, il valore cifrato a parte.
		scrivi_password("Company", self.company, "custom_open_api_token", f"Bearer {TOKEN}")
		scrivi_password("Company", self.company, "custom_open_api_key", " _chiave ")
		self.call = patch("openapi.api.oauth.requests.patch", return_value=renewed()).start()

	def saved_expiry(self):
		return frappe.db.get_value("Company", self.company, "custom_open_api_token_expiry")

	def test_renews_with_the_account_credentials_and_saves_the_expiry(self):
		expiry = oauth.renew(self.company)
		self.assertTrue(self.call.call_args.args[0].endswith(f"/tokens/{TOKEN}"))  # senza il prefisso «Bearer»
		self.assertEqual(self.call.call_args.kwargs["auth"], (EMAIL, "_chiave"))
		self.assertEqual(self.call.call_args.kwargs["json"], {"ttl": oauth.ONE_YEAR_SEC})
		self.assertGreater(expiry, add_months(now_datetime(), 11))
		self.assertEqual(self.saved_expiry(), expiry)

	def test_missing_account_credentials_raise(self):
		frappe.db.set_value("Company", self.company, "custom_open_api_email", "")
		self.assertRaisesRegex(frappe.ValidationError, "Rinnovo del token Openapi impossibile", oauth.renew, self.company)
		self.call.assert_not_called()

	def test_refused_renewal_raises_without_the_token(self):
		self.call.return_value = response(401, {"success": False, "message": "Unauthorized", "error": 140})
		with self.assertRaisesRegex(frappe.ValidationError, "401.*Unauthorized") as raised:
			oauth.renew(self.company)
		self.assertNotIn(TOKEN, str(raised.exception))
		self.assertIsNone(self.saved_expiry())

	def test_network_error_raises_without_the_token(self):
		self.call.side_effect = requests.ConnectionError(f"Max retries exceeded with url: /tokens/{TOKEN}")
		with self.assertRaisesRegex(frappe.ValidationError, "ConnectionError") as raised:
			oauth.renew(self.company)
		self.assertNotIn(TOKEN, str(raised.exception))
		self.assertTrue(raised.exception.__suppress_context__)  # nemmeno nella traccia del registro degli errori

	def test_expiry_not_extended_raises(self):
		self.call.return_value = renewed(days=30)
		self.assertRaisesRegex(frappe.ValidationError, "la scadenza non è stata allungata", oauth.renew, self.company)
		self.assertIsNone(self.saved_expiry())

	def test_different_token_raises(self):
		self.call.return_value = renewed(token="_altro")
		self.assertRaisesRegex(frappe.ValidationError, "un token diverso", oauth.renew, self.company)
		self.assertIsNone(self.saved_expiry())

	def test_monthly_job_reports_a_failure_and_goes_on(self):
		patch("openapi.api.oauth.frappe.get_all", return_value=["_A", "_B"]).start()
		renew = patch("openapi.api.oauth.renew", side_effect=[frappe.ValidationError("_rifiutato"), None]).start()
		alert = patch("openapi.api.oauth.send_alert").start()
		log = patch("openapi.api.oauth.frappe.log_error").start()
		commit = patch("openapi.api.oauth.frappe.db.commit").start()
		# Il lavoro fallisce alla fine, perché lo scheduler lo registri, ma solo dopo aver salvato il resto.
		self.assertRaisesRegex(frappe.ValidationError, "fallito per: _A$", oauth.renew_all)
		commit.assert_called_once()
		self.assertEqual([call.args[0] for call in renew.call_args_list], ["_A", "_B"])
		alert.assert_called_once()
		self.assertIn("_A", alert.call_args.args[0])
		self.assertIn("_rifiutato", alert.call_args.args[1])
		log.assert_called_once()

	def test_button_is_for_system_managers(self):
		self.addCleanup(frappe.set_user, "Administrator")
		frappe.set_user("Guest")
		self.assertRaises(frappe.PermissionError, oauth.renew_now, self.company)
		self.call.assert_not_called()

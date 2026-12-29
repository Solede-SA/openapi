"""Punteggio completo delle aziende e monitoraggio: lettura della risposta, azienda non trovata, errori, chiamata unica
al giorno. Tutto mockato: nessuna chiamata di rete."""

from copy import deepcopy
from unittest.mock import MagicMock, patch

import frappe
from frappe.tests import IntegrationTestCase

from openapi.api import _client
from openapi.api.aziende import credit_scoring, full_credit_score

VAT = "12485671007"
CUSTOMER_NAME = "_Test Punteggio Completo"
DATASET = {"financial_details": {
	"credit_check": {
		"rating": "B2", "risk_score": "VERDE", "risk_score_description": "inferiore alla media",
		"operational_credit_limit": 59000, "last_update_at": "2026-07-22",
	},
	"negativities": dict.fromkeys(full_credit_score.NEGATIVITIES, False),
	"registry": {"organization_name": "AZIENDA DI PROVA S.P.A.", "vat_identifier": VAT, "tax_identifier": VAT},
}}


def dataset(**negativities):
	data = deepcopy(DATASET)
	data["financial_details"]["negativities"].update(negativities)
	return data


class TestFullCreditScore(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		frappe.cache.delete_value(f"openapi|full_credit_score|{VAT}")
		self.addCleanup(frappe.cache.delete_value, f"openapi|full_credit_score|{VAT}")
		for p in (
			patch.object(_client.OpenApiService, "base_url", return_value="https://risk.test"),
			patch.object(_client.OpenApiService, "headers", return_value={}),
		):
			p.start()
			self.addCleanup(p.stop)

	def _answer(self, status, data=None):
		response = MagicMock(status_code=status)
		response.json.return_value = {"success": status == 200, "data": data}
		request = patch.object(_client.requests, "request", return_value=response)
		self.addCleanup(request.stop)
		return request.start()

	def test_score_with_negativities_in_italian(self):
		self._answer(200, {"company_id": "1", "data": dataset(has_protests=True, has_bankruptcy_proceedings_on_manager=True)})
		score = full_credit_score.get_full_credit_score(f"IT {VAT}")
		self.assertEqual((score["rating"], score["risk_score"], score["operational_credit_limit"]), ("B2", "VERDE", 59000))
		self.assertEqual(score["negativities"], ["protesti", "procedure concorsuali sugli amministratori"])

	def test_same_company_is_paid_once_a_day(self):
		request = self._answer(200, {"data": dataset()})
		full_credit_score.get_full_credit_score(VAT)
		self.assertEqual(full_credit_score.get_full_credit_score(VAT)["negativities"], [])
		request.assert_called_once()

	def test_association_not_in_the_register_has_no_score(self):
		self._answer(404)
		self.assertIsNone(full_credit_score.get_full_credit_score(VAT))

	def test_errors_and_unexpected_answers_raise(self):
		self._answer(402)
		with self.assertRaises(frappe.ValidationError):
			full_credit_score.get_full_credit_score(VAT)
		self._answer(200, {"data": {"financial_details": {}}})
		with self.assertRaises(KeyError):
			full_credit_score.get_full_credit_score(VAT)
		with self.assertRaises(frappe.ValidationError):
			full_credit_score.get_full_credit_score(" ")

	def test_monitor(self):
		request = self._answer(200, {"id": "mon_1"})
		self.assertEqual(full_credit_score.start_monitor(VAT), "mon_1")
		self.assertEqual(request.call_args.kwargs["json"], {"code": VAT})

		self._answer(200, {"checkedOn": None, "latestDataset": None})
		self.assertEqual(full_credit_score.read_monitor("mon_1"), {"checked_on": None, "score": None})
		self._answer(200, {"checkedOn": "2026-12-20", "latestDataset": dataset(has_protests=True)})
		reading = full_credit_score.read_monitor("mon_1")
		self.assertEqual((reading["checked_on"], reading["score"]["negativities"]), ("2026-12-20", ["protesti"]))

		self._answer(404)
		full_credit_score.stop_monitor("mon_1")  # già spento

	def test_negativities_saved_on_the_customer(self):
		if not frappe.db.exists("Customer", CUSTOMER_NAME):
			frappe.get_doc({"doctype": "Customer", "customer_name": CUSTOMER_NAME, "customer_type": "Company", "customer_group": frappe.db.get_value("Customer Group", {"is_group": 0}), "tax_id": VAT}).insert(ignore_permissions=True, set_name=CUSTOMER_NAME)
		credit_scoring.save_credit_score_to_customer(CUSTOMER_NAME, full_credit_score.summarize(dataset(has_protests=True, has_foreclosures=True)))
		self.assertEqual(frappe.db.get_value("Customer", CUSTOMER_NAME, "custom_credit_negativities"), "protesti, pignoramenti")

"""Ricerca dell'azienda per Partita IVA (IT-advanced) col servizio simulato: una risposta d'errore che non è JSON
(una pagina d'errore) dice codice e testo, non «Expecting value»."""

from unittest.mock import MagicMock, patch

import frappe
from frappe.tests import IntegrationTestCase

from openapi.api.aziende import company_start


def response(status_code, payload=None, text=""):
	json = MagicMock(return_value=payload) if payload is not None else MagicMock(side_effect=ValueError("Expecting value"))
	return MagicMock(status_code=status_code, json=json, text=text)


class TestCompanyStart(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		self.addCleanup(patch.stopall)
		company = frappe._dict(custom_open_api_token="***", get_password=lambda field: "tok")
		patch.object(company_start, "get_company_doc", return_value=company).start()
		patch.object(company_start.common_data, "get_service", return_value="https://test.invalid/IT-advanced").start()
		# Un codice nuovo per ogni prova: la risposta buona resta in cache un'ora.
		self.code = "9" + frappe.generate_hash(length=10).translate(str.maketrans("abcdef", "123456"))[:10]

	def _lookup(self, risposta):
		patch.object(company_start.requests, "get", return_value=risposta).start()
		return company_start.get_company_start_data(self.code)

	def test_an_error_page_says_status_and_text(self):
		result = self._lookup(response(503, text="<html>Service Unavailable</html>"))
		self.assertIn("503", result["error"])
		self.assertIn("Service Unavailable", result["error"])

	def test_an_empty_answer_is_a_code_not_in_the_register(self):
		# Così risponde OpenAPI per il codice fiscale numerico di un'associazione (19/11/2026, ORD-2026-05727).
		self.assertIn("Registro delle Imprese", self._lookup(response(204))["error"])

	def test_an_invalid_code_says_so_with_the_service_message(self):
		result = self._lookup(response(406, {"success": False, "message": "Invalid taxCode"}))
		self.assertIn("non valida", result["error"])
		self.assertIn("Invalid taxCode", result["error"])

	def test_a_found_company_is_its_data(self):
		data = {"companyName": "_Test Srl", "vatCode": self.code}
		self.assertEqual(self._lookup(response(200, {"success": True, "data": [data]})), data)

"""Token e chiave di openapi.it sulla Company sono campi Password: chi apre la società o la legge dal database vede
asterischi, il codice legge il token con `company_token`."""

import frappe
from frappe.tests import IntegrationTestCase
from italian_invoice.providers.openapi_provider import company_token

from openapi.api import _client

SECRETS = ("custom_open_api_key", "custom_open_api_token")
TOKEN = "Bearer token-di-prova-non-vero"


class TestCompanySecrets(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		self.company = frappe.get_doc("Company", frappe.defaults.get_global_default("company"))
		self.addCleanup(frappe.clear_document_cache, "Company", self.company.name)

	def test_the_fields_are_passwords(self):
		meta = frappe.get_meta("Company")
		self.assertEqual({meta.get_field(field).fieldtype for field in SECRETS}, {"Password"})

	def test_saved_from_the_form_it_is_read_with_company_token(self):
		self.company.custom_open_api_token = TOKEN
		self.company.save(ignore_permissions=True)

		self.assertEqual(set(frappe.db.get_value("Company", self.company.name, "custom_open_api_token")), {"*"})
		self.assertEqual(company_token(frappe.get_doc("Company", self.company.name)), TOKEN)
		self.assertEqual(_client.resolve_token(), TOKEN)

	def test_without_a_token_there_is_none(self):
		frappe.db.set_value("Company", self.company.name, "custom_open_api_token", None)
		self.assertIsNone(company_token(frappe.get_doc("Company", self.company.name)))

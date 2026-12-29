"""Le marche temporali si pagano e il registro degli avvisi si rilancia solo da chi amministra: chi non ha permessi
viene rifiutato prima di qualunque chiamata a openapi.it."""

import frappe
from frappe.tests import IntegrationTestCase

OSTILI = (
	("OpenApi Marca Temporale Settings", "check_lotto"),
	("OpenApi Marca Temporale Settings", "acquista_lotto"),
	("OpenApi Marca Temporale Settings", "get_lotti"),
	("SDI Webhook Log", "retry"),
)


class TestPermessiMetodi(IntegrationTestCase):
	def test_senza_permessi_si_viene_rifiutati(self):
		with self.set_user("Guest"):
			for doctype, metodo in OSTILI:
				with self.subTest(metodo=metodo), self.assertRaises(frappe.PermissionError):
					getattr(frappe.new_doc(doctype), metodo)()

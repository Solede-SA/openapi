"""Gli avvisi di openapi.it (openapi.api.sdi.callback): mai senza utente, e solo dall'utente degli avvisi (System
Manager). Una fattura passiva viene poi elaborata come Administrator: da un cliente del portale o da un altro
utente connesso una fattura inventata finirebbe in contabilità."""

import frappe
from frappe.core.doctype.user.test_user import test_user
from frappe.tests import IntegrationTestCase

from openapi.api.sdi import callback

ALERTS = (
	callback.supplier_invoice,
	callback.cutomer_invoice,
	callback.invoice_status_quarantena,
	callback.invoice_status_invoice_error,
	callback.customer_notification,
	callback.legal_storage_missing_vat,
	callback.legal_storage_receipt,
)


class TestSdiAlerts(IntegrationTestCase):
	def test_nessun_avviso_e_aperto_a_chi_non_ha_fatto_l_accesso(self):
		self.assertFalse(set(ALERTS) & set(frappe.guest_methods))

	def test_un_utente_connesso_senza_ruolo_non_passa(self):
		with test_user(roles=[], user_type="Website User") as user, self.set_user(user.name):
			for alert in ALERTS:
				with self.subTest(alert=alert.__name__), self.assertRaises(frappe.PermissionError):
					alert()

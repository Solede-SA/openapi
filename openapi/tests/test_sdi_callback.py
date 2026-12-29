"""Gli avvisi di openapi.it (openapi.api.sdi.callback): mai senza utente, e solo dall'utente degli avvisi, un
Website User col solo ruolo «Avvisi SDI». L'avviso viene poi elaborato come Administrator: da un cliente del portale
o da un altro utente connesso una fattura inventata finirebbe in contabilità."""

import json
from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.core.doctype.user.test_user import test_user
from frappe.tests import IntegrationTestCase
from solede_common.portal_gate_checks import assert_gate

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

	def test_l_utente_degli_avvisi_ha_solo_il_suo_ruolo_e_non_apre_il_desk(self):
		callback.alert_auth_header()
		user = frappe.get_doc("User", callback.ALERT_USER)
		self.assertEqual(user.user_type, "Website User")
		self.assertEqual([row.role for row in user.roles], [callback.ALERT_ROLE])

	def test_la_porta_del_portale_lascia_passare_i_richiami_e_solo_quelli(self):
		# La porta apre tutto il modulo: non deve esporre altro che i richiami.
		esposti = {f for f in vars(callback).values() if callable(f) and f in frappe.whitelisted}
		self.assertEqual(esposti, set(ALERTS))
		callback.alert_auth_header()
		assert_gate(
			self,
			callback.ALERT_USER,
			allowed=[f"/api/method/{callback.__name__}.{f.__name__}" for f in ALERTS],
			forbidden=[
				"/api/method/openapi.api.sdi.configurazione.send_configuration",
				"/api/method/frappe.client.get_list",
				"/api/resource/Company",
			],
		)

	def test_l_avviso_dell_utente_degli_avvisi_e_elaborato_come_administrator(self):
		callback.alert_auth_header()
		avviso = {"event": "customer-notification", "data": {"notification": {"invoice_uuid": "_prova"}}}
		chi_elabora = []

		def handle(endpoint, data):
			chi_elabora.append(frappe.session.user)
			return {"success": True}

		with (
			self.set_user(callback.ALERT_USER),
			patch.object(frappe.local, "request", SimpleNamespace(data=json.dumps(avviso)), create=True),
			patch("italian_invoice.utilities.fatture.handle_sdi_webhook", side_effect=handle),
		):
			self.assertEqual(callback.customer_notification(), "OK from customer_notification")
			self.assertEqual(frappe.session.user, callback.ALERT_USER)
		self.assertEqual(chi_elabora, ["Administrator"])
		# Il registro porta chi ha consegnato l'avviso: è così che si vede da quale utente arrivano.
		self.assertEqual(frappe.get_last_doc("SDI Webhook Log").owner, callback.ALERT_USER)

	def test_un_filtro_al_posto_dell_uuid_e_rifiutato(self):
		"""Una lista sarebbe letta da Frappe come operatore: l'avviso finirebbe su una transazione qualunque."""
		callback.alert_auth_header()
		filtro = ["like", "%"]
		avvisi = {
			callback.customer_notification: {"data": {"notification": {"invoice_uuid": filtro}}},
			callback.legal_storage_receipt: {"data": {"object_id": filtro}},
			callback.cutomer_invoice: {
				"event": "customer-invoice",
				"data": {"invoice": {"uuid": filtro, "created_at": "2026-12-29T15:00:00Z"}},
			},
		}
		for alert, avviso in avvisi.items():
			with (
				self.subTest(alert=alert.__name__),
				self.set_user(callback.ALERT_USER),
				patch.object(frappe.local, "request", SimpleNamespace(data=json.dumps(avviso)), create=True),
				# Il rifiuto arriva prima della ricerca: senza, l'errore sarebbe «Transazione … non trovata».
				self.assertRaisesRegex(frappe.ValidationError, "UUID non (trovato|valido) nel webhook"),
			):
				alert()

"""Gli avvisi di openapi.it (openapi.api.sdi.callback): mai senza utente, e solo dall'utente degli avvisi, un
Website User col solo ruolo «Avvisi SDI». L'avviso viene poi elaborato come Administrator: da un cliente del portale
o da un altro utente connesso una fattura inventata finirebbe in contabilità. Ogni azienda ha il suo utente: un
avviso passa solo se riguarda l'azienda di chi lo consegna."""

import json
from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.core.doctype.user.test_user import test_user
from frappe.tests import IntegrationTestCase
from solede_common.guest_api import alert_user
from solede_common.portal_gate_checks import assert_gate

from openapi.api.sdi import callback

COMPANY = "_Test Company"
OTHER_COMPANY = "_Un'altra azienda"
ALERT_USER = alert_user(callback.ALERT_MAILBOX, COMPANY)
HANDLER = "italian_invoice.utilities.fatture.handle_sdi_webhook"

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

	def test_un_amministratore_del_sistema_non_consegna_avvisi(self):
		"""La chiave di un System Manager non basta: gli avvisi li consegna solo l'utente degli avvisi."""
		with test_user(roles=["System Manager"]) as user, self.set_user(user.name):
			for alert in ALERTS:
				with self.subTest(alert=alert.__name__), self.assertRaises(frappe.PermissionError):
					alert()

	def test_il_vecchio_campo_col_token_non_c_e_piu(self):
		campi = frappe.get_file_json(frappe.get_app_path("openapi", "fixtures", "custom_field.json"))
		self.assertFalse([c["name"] for c in campi if "auth_header" in (c["fieldname"], c["insert_after"])])

	def test_l_utente_degli_avvisi_ha_solo_il_suo_ruolo_e_non_apre_il_desk(self):
		callback.new_alert_auth_header(COMPANY)
		user = frappe.get_doc("User", ALERT_USER)
		self.assertEqual(user.user_type, "Website User")
		self.assertEqual([row.role for row in user.roles], [callback.ALERT_ROLE])

	def test_la_porta_del_portale_lascia_passare_i_richiami_e_solo_quelli(self):
		# La porta apre tutto il modulo: non deve esporre altro che i richiami.
		esposti = {f for f in vars(callback).values() if callable(f) and f in frappe.whitelisted}
		self.assertEqual(esposti, set(ALERTS))
		callback.new_alert_auth_header(COMPANY)
		assert_gate(
			self,
			ALERT_USER,
			allowed=[f"/api/method/{callback.__name__}.{f.__name__}" for f in ALERTS],
			forbidden=[
				"/api/method/openapi.api.sdi.configurazione.send_configuration",
				"/api/method/frappe.client.get_list",
				"/api/resource/Company",
			],
		)

	def test_l_avviso_dell_utente_degli_avvisi_e_elaborato_come_administrator(self):
		callback.new_alert_auth_header(COMPANY)
		avviso = {"event": "customer-notification", "data": {"notification": {"invoice_uuid": "_prova"}}}
		chi_elabora = []

		def handle(endpoint, data, check):
			chi_elabora.append(frappe.session.user)
			return {"success": True}

		with (
			self.set_user(ALERT_USER),
			patch.object(frappe.local, "request", SimpleNamespace(data=json.dumps(avviso)), create=True),
			patch(HANDLER, side_effect=handle),
		):
			self.assertEqual(callback.customer_notification(), "OK from customer_notification")
			self.assertEqual(frappe.session.user, ALERT_USER)
		self.assertEqual(chi_elabora, ["Administrator"])
		# Il registro porta chi ha consegnato l'avviso: è così che si vede da quale utente arrivano.
		self.assertEqual(frappe.get_last_doc("SDI Webhook Log").owner, ALERT_USER)

	def _assert_refused(self, alert, detail):
		"""A chi consegna torna sempre lo stesso testo; il motivo vero sta nel registro degli avvisi."""
		with self.assertRaisesRegex(frappe.ValidationError, "^Avviso non elaborato$"):
			alert()
		self.assertRegex(frappe.get_last_doc("SDI Webhook Log").error_message, detail)

	def test_l_utente_degli_avvisi_di_un_azienda_non_consegna_avvisi_di_un_altra(self):
		"""Chi elabora chiama il controllo con l'azienda dell'avviso: conta chi ha consegnato, non Administrator."""
		callback.new_alert_auth_header(COMPANY)
		avviso = {"event": "x", "data": {}}
		for alert in (callback.supplier_invoice, callback.customer_notification, callback.legal_storage_receipt):
			for company, passa in ((COMPANY, True), (OTHER_COMPANY, False), (None, False)):
				with (
					self.subTest(alert=alert.__name__, company=company),
					self.set_user(ALERT_USER),
					patch.object(frappe.local, "request", SimpleNamespace(data=json.dumps(avviso)), create=True),
					patch(
						HANDLER,
						side_effect=lambda endpoint, data, check, company=company: check(company) or {"success": True},
					),
				):
					if passa:
						alert()
					else:
						self._assert_refused(alert, "non consegnabile")

	def test_la_fattura_inviata_passa_solo_dall_utente_della_sua_azienda(self):
		"""`cutomer_invoice` trova da sé la transazione: l'azienda è quella del documento collegato."""
		documento = frappe.new_doc("Fattura Fornitori SDI", company=COMPANY, uuid="_prova-azienda")
		documento.flags.ignore_links = True  # l'azienda di prova è solo un nome
		documento.insert()
		transazione = SimpleNamespace(tipo_fattura=documento.doctype, fattura=documento.name)
		for company, passa in ((COMPANY, True), (OTHER_COMPANY, False)):
			callback.new_alert_auth_header(company)
			with (
				self.subTest(company=company),
				self.set_user(alert_user(callback.ALERT_MAILBOX, company)),
				patch.object(frappe.local, "request", SimpleNamespace(data="{}"), create=True),
				patch.object(callback, "get_data_ok", return_value={"doc_transazione": transazione}),
				patch.object(callback, "save_notifica") as save_notifica,
			):
				if passa:
					callback.cutomer_invoice()
				else:
					self._assert_refused(callback.cutomer_invoice, "non consegnabile")
				self.assertEqual(save_notifica.called, passa)

	def test_chi_riesegue_un_avviso_dal_registro_passa_per_ogni_azienda(self):
		registro = callback.log_sdi_webhook("customer-notification", {"data": {}}, error="da rieseguire")
		with patch(
			HANDLER, side_effect=lambda endpoint, data, check: check(OTHER_COMPANY) or {"success": True}
		) as handle:
			registro.retry()
		self.assertEqual(handle.call_args.args[0], "customer_notification")
		self.assertEqual(registro.response_status, "Success")

	def test_un_filtro_al_posto_dell_uuid_e_rifiutato(self):
		"""Una lista sarebbe letta da Frappe come operatore: l'avviso finirebbe su una transazione qualunque."""
		callback.new_alert_auth_header(COMPANY)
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
				self.set_user(ALERT_USER),
				patch.object(frappe.local, "request", SimpleNamespace(data=json.dumps(avviso)), create=True),
			):
				# Il rifiuto arriva prima della ricerca: senza, l'errore sarebbe «Transazione … non trovata».
				self._assert_refused(alert, "UUID non (trovato|valido) nel webhook")

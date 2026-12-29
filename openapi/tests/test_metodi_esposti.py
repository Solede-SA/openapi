"""Ogni metodo esposto di openapi dichiara chi può chiamarlo e il tipo di ogni argomento: una ricerca su
openapi.it costa, e un metodo senza controllo la lascerebbe a qualunque utente connesso."""

import re
from pathlib import Path

import frappe
from frappe.tests import IntegrationTestCase
from solede_common.whitelist_guards import FRAPPE_GUARDS, unguarded, unguarded_doc_methods, untyped_arguments

import openapi

# Guardia propria dell'app: chi può scrivere clienti o fornitori (api/aziende/company_start.py)
GUARDS = FRAPPE_GUARDS | {"only_party_editors"}


class TestMetodiEsposti(IntegrationTestCase):
	def test_ogni_metodo_esposto_ha_un_controllo(self):
		self.assertEqual(unguarded(openapi, GUARDS), set())

	def test_ogni_metodo_di_documento_chiede_il_suo_permesso(self):
		self.assertEqual(unguarded_doc_methods(openapi, GUARDS), set())

	def test_ogni_argomento_ha_il_tipo(self):
		self.assertEqual(untyped_arguments(openapi), [])

	def test_il_desk_chiama_solo_metodi_esposti(self):
		"""Un metodo tolto o rinominato che un pulsante del Desk chiama ancora si scopre qui, non dal cliente."""
		chiamati = {
			metodo
			for sorgente in Path(openapi.__file__).parent.rglob("*.js")
			for metodo in re.findall(r"""["'](openapi\.api\.[\w.]+)["']""", sorgente.read_text())
		}
		self.assertTrue(chiamati)
		non_esposti = {m for m in chiamati if frappe.get_attr(m) not in frappe.whitelisted}
		self.assertEqual(non_esposti, set())

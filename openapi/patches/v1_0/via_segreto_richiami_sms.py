"""Lo stato di consegna degli SMS non arriva più con un richiamo: il campo «Segreto dei richiami» delle
impostazioni è stato tolto. Qui si toglie il valore cifrato che aveva."""

import frappe


def execute():
	frappe.db.delete("__Auth", {"doctype": "OpenApi SMS Settings", "fieldname": "callback_secret"})

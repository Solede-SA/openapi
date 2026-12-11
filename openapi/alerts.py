"""Avvisi via email ai System Manager del sito: una strada sola per tutta l'app (marche temporali
in esaurimento, rinnovo del token fallito)."""

import frappe
from frappe.email import get_system_managers


def send_alert(subject: str, message: str):
	"""Email immediata ai System Manager attivi del sito."""
	frappe.sendmail(recipients=get_system_managers(), subject=subject, message=message, now=True)

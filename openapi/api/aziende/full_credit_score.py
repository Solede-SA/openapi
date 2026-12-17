"""Punteggio completo delle aziende (OpenAPI Credit Score Top) e suo monitoraggio settimanale.

Rispetto al punteggio di `credit_scoring.py` dice anche protesti, procedure e pignoramenti, sull'azienda e sui suoi
amministratori. Copre solo chi è nel registro delle imprese: un'associazione con il solo codice fiscale non c'è
(risposta vera del 17/12/2026: 404 «Company not found») e per lei `get_full_credit_score` restituisce None.

Il monitoraggio costa una volta l'anno, OpenAPI rilegge l'azienda ogni settimana e noi leggiamo l'ultima lettura: nessun
indirizzo pubblico da esporre per farsi avvisare.
"""

import frappe
from frappe import _

from openapi.api._client import OpenApiService

CACHE_SECONDS = 24 * 60 * 60  # ogni chiamata si paga: lo stesso codice, nello stesso giorno, si chiede una volta sola

NEGATIVITIES = {
	"has_protests": "protesti",
	"has_bankruptcy_proceedings": "liquidazione giudiziale",
	"has_insolvency_procedures": "procedure concorsuali",
	"has_foreclosures": "pignoramenti",
	"has_protests_on_manager": "protesti sugli amministratori",
	"has_bankruptcy_proceedings_on_manager": "procedure concorsuali sugli amministratori",
}

_risk = OpenApiService("Risk", created_by="openapi.install.ensure_services")


def summarize(dataset) -> dict:
	"""Il punteggio completo ridotto a ciò che serve, coi nomi di `credit_scoring.get_credit_score`, più `negativities`:
	le voci trovate, in italiano. Una risposta senza le sezioni attese è un errore, non un'azienda pulita."""
	details = dataset["financial_details"]
	credit, negativities, registry = details["credit_check"], details["negativities"], details["registry"]
	return {
		"rating": credit["rating"],
		"risk_score": credit["risk_score"],
		"risk_score_description": credit["risk_score_description"],
		"operational_credit_limit": credit["operational_credit_limit"],
		"organization_name": registry["organization_name"],
		"vat": registry["vat_identifier"],
		"tax": registry["tax_identifier"],
		"requested_at": credit["last_update_at"],
		"negativities": [label for field, label in NEGATIVITIES.items() if negativities[field]],
	}


def get_full_credit_score(code) -> dict | None:
	"""Punteggio completo (`summarize`) di una partita IVA o di un codice fiscale; None se non è nel registro."""
	code = _clean(code)
	cache_key = f"openapi|full_credit_score|{code}"
	cached = frappe.cache.get_value(cache_key)
	if cached is not None:
		return cached
	answer = _risk.request("GET", f"/IT-creditscore-top/{code}", none_on_not_found=True)
	if answer is None:
		return None
	score = summarize(answer["data"])
	frappe.cache.set_value(cache_key, score, expires_in_sec=CACHE_SECONDS)
	return score


def start_monitor(code) -> str:
	"""Mette un'azienda sotto monitoraggio (12 mesi, rinnovo automatico) e restituisce l'identificativo."""
	return _risk.request("POST", "/IT-creditscore-top-monitor", json={"code": _clean(code)})["id"]


def read_monitor(monitor_id) -> dict:
	"""Ultima lettura: {checked_on, score}; `score` è None finché OpenAPI non ha fatto la prima."""
	answer = _risk.request("GET", f"/IT-creditscore-top-monitor/{monitor_id}")
	latest = answer["latestDataset"]
	return {"checked_on": answer["checkedOn"], "score": summarize(latest) if latest else None}


def stop_monitor(monitor_id):
	"""Spegne il monitoraggio, che altrimenti si rinnova e si paga ogni anno. Già spento: niente da fare."""
	_risk.request("DELETE", f"/IT-creditscore-top-monitor/{monitor_id}", none_on_not_found=True)


def _clean(code) -> str:
	code = (code or "").strip().upper().replace(" ", "").removeprefix("IT")
	if not code:
		frappe.throw(_("Serve la partita IVA o il codice fiscale dell'azienda."))
	return code

"""Rinnovo del token di openapi.com salvato sulla Company.

Perché esiste: il token dura al massimo un anno e nessuno avvisa quando scade; da quel momento ogni
servizio risponde «Expired Token», invio delle fatture al Sistema di Interscambio compreso. Una
volta al mese il token viene riportato a un anno di vita, quindi non scade più.

La stringa del token non cambia: `PATCH /tokens/{token}` con `ttl`, autenticati con email e API Key
dell'account (`Company.custom_open_api_key`), risponde con lo stesso token e la scadenza nuova. Per questo niente va riscritto in
`Company.custom_open_api_token`. Il rinnovo col «refresh token» invece consegna un token nuovo e
cancella il vecchio: qui non si usa.

È l'unico servizio di openapi.com a cui ci si presenta con email e API Key dell'account invece che
col token: la chiamata non passa da `OpenApiService.request`, che mette il token nell'intestazione.
"""

import frappe
import requests
from frappe.utils import add_months, convert_utc_to_system_timezone, get_datetime, now_datetime
from italian_invoice.providers.openapi_provider import company_token

from openapi.alerts import send_alert
from openapi.api._client import DEFAULT_TIMEOUT_SEC, OpenApiService, unwrap

_api = OpenApiService("OAuth", created_by="openapi.install.ensure_services")

# Durata massima che openapi.com concede a un token.
ONE_YEAR_SEC = 365 * 24 * 3600

# Il token sta nell'indirizzo della chiamata: nei messaggi d'errore non deve comparire, perché
# finiscono nel registro degli errori e nelle email. Lì il percorso resta col segnaposto.
TOKEN_PATH = "/tokens/{token}"


def renew(company: str):
	"""Riporta a un anno la vita del token della Company e ne salva la scadenza, che restituisce."""
	doc = frappe.get_doc("Company", company)
	email = doc.custom_open_api_email
	if not email or not doc.custom_open_api_key:
		frappe.throw(
			f"Rinnovo del token Openapi impossibile per «{company}»: compilare sulla società "
			"«Email dell'account Openapi» e «Open Api Key»."
		)

	# Token e chiave sono campi Password: nel documento ci sono gli asterischi, i valori veri si leggono qui.
	key = doc.get_password("custom_open_api_key")
	# Il campo contiene il token a volte con e a volte senza il prefisso «Bearer».
	token = company_token(doc).split()[-1]
	try:
		response = requests.patch(
			f"{_api.base_url()}{TOKEN_PATH.format(token=token)}",
			auth=(email.strip(), key.strip()),
			json={"ttl": ONE_YEAR_SEC},
			timeout=DEFAULT_TIMEOUT_SEC,
		)
	except requests.RequestException as error:
		# L'errore di rete riporta l'indirizzo chiamato: `from None` lo toglie anche dalla traccia.
		raise frappe.ValidationError(
			f"openapi.com non raggiungibile per il rinnovo del token di «{company}»: {type(error).__name__}"
		) from None
	if response.status_code >= 400:
		_api.raise_error("PATCH", TOKEN_PATH, response)

	renewed = unwrap(response.json())
	if renewed["token"] != token:
		frappe.throw(f"Rinnovo del token Openapi di «{company}»: openapi.com ha risposto con un token diverso.")
	expiry = convert_utc_to_system_timezone(get_datetime(renewed["expireAt"])).replace(tzinfo=None)
	if expiry < add_months(now_datetime(), 11):
		frappe.throw(
			f"Rinnovo del token Openapi di «{company}»: la scadenza non è stata allungata, resta {renewed['expireAt']}."
		)

	# `update_modified=False`: il rinnovo mensile non deve far risultare la società «modificata», né
	# far comparire «il documento è stato modificato» a chi la tiene aperta.
	frappe.db.set_value("Company", company, "custom_open_api_token_expiry", expiry, update_modified=False)
	return expiry


def renew_all():
	"""Lavoro mensile: rinnova il token di ogni Company che ne ha uno.

	Un rinnovo fallito finisce nel registro degli errori e in un'email ai System Manager, poi si
	passa alla società successiva: l'errore di una non deve lasciare scadere il token delle altre.
	Alla fine il lavoro fallisce comunque, così anche lo scheduler lo registra come non riuscito."""
	failed = []
	for company in frappe.get_all("Company", filters={"custom_open_api_token": ["is", "set"]}, pluck="name"):
		try:
			renew(company)
		except Exception as error:
			failed.append(company)
			frappe.log_error(title=f"Rinnovo del token Openapi fallito: {company}")
			send_alert(
				f"Token Openapi di {company}: rinnovo fallito",
				f"<p>Il rinnovo mensile del token di Openapi di <strong>{company}</strong> è fallito:</p>"
				f"<p>{frappe.utils.escape_html(str(error))}</p>"
				"<p>Alla scadenza il gestionale non potrà più usare i servizi di Openapi, compreso "
				"l'invio delle fatture al Sistema di Interscambio. Correggere email e API Key "
				"dell'account sulla società e premere «Rinnova il token», oppure rinnovarlo da "
				"console.openapi.com.</p>",
			)
	if failed:
		# Lo scheduler annulla la transazione di un lavoro fallito: prima si salvano le scadenze delle
		# società rinnovate e gli errori registrati.
		frappe.db.commit()
		frappe.throw(f"Rinnovo del token Openapi fallito per: {', '.join(failed)}")


@frappe.whitelist(methods=["POST"])
def renew_now(company: str):
	"""Pulsante «Rinnova il token» della Company: rinnova subito e restituisce la scadenza."""
	frappe.only_for("System Manager")
	return renew(company)

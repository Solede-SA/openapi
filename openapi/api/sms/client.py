"""Client REST sms.openapi.com (Gateway SMS v2) — primitive di basso livello.

Schema di riferimento: https://console.openapi.com/oas/en/smsv2.openapi.json

Endpoint gestiti:
  POST /WW-messages      → invio messaggio (mondiale)
  GET  /messages/{id}    → stato di un messaggio
  GET  /senders          → mittenti registrati

**Un solo endpoint per Italia e Svizzera.** Esistono anche `/IT-messages` e `/ES-messages`
dedicati, ma con l'abbonamento SMS Italia attivo il traffico italiano inviato su `/WW-messages`
viene comunque scalato dal credito dell'abbonamento: due endpoint darebbero due percorsi da
mantenere per lo stesso risultato.

**Il richiamo di consegna si configura per messaggio**, dentro il corpo dell'invio (`callback`), non
con una registrazione globale: ogni invio dice a chi notificare e con quali intestazioni. Le
intestazioni sono il posto in cui passa il segreto condiviso che il nostro endpoint verifica —
è il meccanismo previsto dal servizio, e ci risparmia una firma HMAC da entrambi i lati.

**L'OTP non passa di qui.** Esiste un `POST /otp` che genera e spedisce il codice per conto nostro,
ma il nostro OTP vive in `solede_auth` ed è la sorgente unica per email e telefono: usarlo
significherebbe avere due generatori e due scadenze diverse per la stessa cosa.
"""

import frappe

from openapi.api._client import DEFAULT_TIMEOUT_SEC, OpenApiService, as_list

SERVICE_NAME = "SMS"
SANDBOX_HOST_REPLACE = ("sms.openapi.com", "test.sms.openapi.com")

_api = OpenApiService(
	SERVICE_NAME,
	created_by="openapi.install.ensure_services",
	sandbox_setting=("OpenApi SMS Settings", "sandbox_mode"),
	sandbox_host_replace=SANDBOX_HOST_REPLACE,
	sandbox_token_setting=("OpenApi SMS Settings", "sandbox_token"),
)

# Stati del messaggio (enum `state` dello schema). Il servizio prova a consegnare per 48 ore, poi
# passa a EXPIRED.
STATE_NEW = "NEW"
STATE_PENDING = "PENDING"
STATE_DELIVERED = "DELIVERED"
STATE_UNDELIVERABLE = "UNDELIVERABLE"
STATE_EXPIRED = "EXPIRED"
STATE_REJECTED = "REJECTED"

# Stati di passaggio: il messaggio può ancora cambiare, lo stato va riletto. Gli altri sono definitivi.
OPEN_STATES = {STATE_NEW, STATE_PENDING}
FAILED_STATES = {STATE_UNDELIVERABLE, STATE_EXPIRED, STATE_REJECTED}

# Stati della registrazione di un mittente. Solo APPROVED permette di spedire.
SENDER_APPROVED = "APPROVED"
# Limite del servizio sul campo che descrive il legame fra mittente e azienda.
ALIAS_RELATIONSHIP_MAX = 60
# Paesi in cui la registrazione dell'alias chiede la PEC (schema `SenderRegistration_<paese>`): in Italia
# finisce nella pratica per il registro AGCOM degli alias.
ALIAS_PEC_COUNTRIES = ("IT",)


def send_message(
	sender: str,
	recipient: str,
	message: str,
	*,
	dry_run: bool = False,
	fail_on_multiple: bool = False,
	token: str | None = None,
) -> dict:
	"""POST /WW-messages — accoda un messaggio e ritorna il documento del messaggio.

	Args:
		sender: alias alfanumerico già registrato e approvato (3-11 caratteri, mai solo cifre).
		recipient: numero in formato E.164 (`+41791234567`).
		message: testo. La segmentazione la calcola il servizio: 160 caratteri per segmento in
			GSM-7, 70 in UCS-2 (basta un'emoji o una virgoletta tipografica per passare a UCS-2 e
			dimezzare lo spazio).
		dry_run: valida e calcola costo e segmenti **senza inviare**. Usato dai test.
		fail_on_multiple: rifiuta l'invio se il testo eccede un singolo segmento.

	Returns:
		Il documento del messaggio: `id`, `state`, `messageCount` (segmenti, cioè quanti SMS si
		pagano), `charactersCount`, `encoding`, `price`, `totalPrice`, marche temporali.
		Attenzione: sui messaggi mondiali `price` e `totalPrice` arrivano a 0 e vengono valorizzati
		dal servizio più tardi — il costo si legge con `get_message`, non dalla risposta all'invio.

	Lo stato di consegna si legge con `get_message`. Il servizio saprebbe anche richiamarci a ogni cambio di
	stato, ma per farsi riconoscere dovrebbe ricevere a ogni invio una chiave nostra da tenere leggibile.
	"""
	if not sender:
		frappe.throw("Mittente SMS mancante: serve un alias registrato e approvato.")
	if not recipient:
		frappe.throw("Destinatario SMS mancante.")
	if not message:
		frappe.throw("Testo del messaggio mancante.")

	payload = {
		"sender": sender,
		"recipient": recipient,
		"message": message,
		"options": {"dryRun": bool(dry_run), "failOnMultipleMessages": bool(fail_on_multiple)},
	}
	return _api.request("POST", "/WW-messages", token=token, json=payload)


def get_message(message_id: str, token: str | None = None) -> dict:
	"""GET /messages/{id} — il documento del messaggio com'è adesso: stato, segmenti, marche temporali."""
	if not message_id:
		frappe.throw("Identificativo del messaggio mancante.")
	return _api.request("GET", f"/messages/{message_id}", token=token)


def list_senders(token: str | None = None) -> list[dict]:
	"""GET /senders — mittenti registrati, con il loro stato di approvazione.

	Serve a sapere se si può spedire: un mittente non ancora approvato fa rifiutare ogni invio con
	«not approved for country», e senza guardare qui lo si scopre al primo messaggio che non parte.

	L'elenco vuoto arriva come 404 «No senders found»: è la convenzione del servizio per una
	collezione vuota, non un errore, e qui diventa una lista vuota. Ogni altro 404 resta un errore."""
	try:
		body = _api.request("GET", "/senders", token=token, timeout=DEFAULT_TIMEOUT_SEC)
	except Exception as err:
		if "No senders found" in str(err):
			return []
		raise
	return as_list(body, "data", "senders", "items")


def register_alias(
	country_code: str,
	sender: str,
	*,
	company_website: str,
	industry: str,
	company_relationship: str,
	pec: str | None = None,
	traffic_type: str = "transactional",
	token: str | None = None,
) -> dict:
	"""POST /senders/alias — registra un mittente alfanumerico per un paese di destinazione.

	Una registrazione per paese: l'approvazione vale per quello, e un mittente approvato per l'Italia
	non spedisce in Svizzera. In produzione la richiesta entra in `PENDING` e passa da una revisione
	manuale; nell'ambiente di prova viene approvata subito.

	I campi richiesti dipendono dal paese: per l'Italia serve anche la PEC dell'azienda che registra
	(da settembre 2026 il servizio la rifiuta senza, con «The 'pec' field is required»)."""
	if len(company_relationship) > ALIAS_RELATIONSHIP_MAX:
		frappe.throw(
			f"Il legame fra mittente e azienda non può superare {ALIAS_RELATIONSHIP_MAX} caratteri."
		)
	payload = {
		"countryCode": country_code,
		"sender": sender,
		"trafficType": traffic_type,
		"companyWebsite": company_website,
		"industry": industry,
		"senderCompanyRelationship": company_relationship,
	}
	if country_code in ALIAS_PEC_COUNTRIES:
		if not pec:
			frappe.throw(f"Per registrare il mittente in {country_code} serve la PEC dell'azienda.")
		payload["pec"] = pec
	return _api.request("POST", "/senders/alias", token=token, json=payload)

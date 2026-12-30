import json
import logging
import os
from contextlib import contextmanager
from functools import partial

import frappe
import pytz
from dateutil.parser import parse
from solede_common import guest_api
from solede_common.permissions import as_administrator

# Gli avvisi di openapi.it arrivano col token dell'utente degli avvisi dell'azienda: mai senza utente, e solo da chi
# ha questo ruolo. L'utente è un Website User che ha solo quello: col suo token non si apre il Desk e non si legge
# nulla. Ogni azienda ha il suo utente, e un avviso passa solo se riguarda l'azienda di chi lo consegna
# (`check_sender`).
ALERT_ROLE = "Avvisi SDI"
ALERT_MAILBOX = "avvisi_sdi"
# Fase di passaggio: finché openapi.it non ha ricevuto la configurazione nuova manda ancora il token del vecchio
# utente, un System Manager. Si toglie col rilascio successivo, quando gli avvisi arrivano dall'utente nuovo:
# insieme va cancellato il campo «Auth Header» della Company (ora nascosto, nessuno lo legge più), che conserva
# quel vecchio token.
ALLOWED_ROLES = (ALERT_ROLE, "System Manager")


def new_alert_auth_header(company: str) -> str:
    """L'intestazione che openapi.it rimanda a ogni avviso dell'azienda: nuova a ogni configurazione che gli
    inviamo, e da noi non resta."""
    return guest_api.new_alert_auth_header(ALERT_MAILBOX, company, ALERT_ROLE, "Avvisi SDI")


def check_sender(sender: str, company: str | None):
    """Rifiuta l'avviso se chi lo consegna non è l'utente degli avvisi dell'azienda a cui l'avviso si riferisce:
    col token di un'azienda non si consegna nulla per le altre dello stesso sito. `sender` va letto PRIMA di
    `as_administrator`. Passa anche un System Manager (il vecchio utente della fase di passaggio, e chi riesegue
    un avviso dal registro). Un'azienda rinominata va riconfigurata: l'utente si ricava dal suo nome."""
    theirs = company and sender == guest_api.alert_user(ALERT_MAILBOX, company)
    if not theirs and "System Manager" not in frappe.get_roles(sender):
        raise frappe.PermissionError(f"Avviso non consegnabile da {sender} per l'azienda «{company}»")


@contextmanager
def _processing(event: str, data):
    """Il blocco elabora l'avviso come Administrator e riceve il controllo di chi lo consegna, da chiamare con
    l'azienda dell'avviso (`check_sender`: chi consegna si legge qui, prima di diventare Administrator).
    Un errore finisce per intero nel registro degli avvisi; a chi consegna torna sempre lo stesso testo, così col
    token di un'azienda non si distingue «non esiste» da «è di un'altra azienda». Un System Manager vede l'errore
    vero."""
    sender = frappe.session.user
    try:
        with as_administrator():
            yield partial(check_sender, sender)
    except Exception as e:
        log_sdi_webhook(event, data, error=str(e))
        if "System Manager" in frappe.get_roles(sender):
            raise
        raise frappe.ValidationError("Avviso non elaborato") from None
    log_sdi_webhook(event, data, result="OK")


def _deliver(endpoint: str) -> str:
    """Un avviso che elabora la fatturazione italiana: lo stesso percorso per tutti. Il controllo del ruolo resta
    in ogni metodo esposto, dove si vede (e dove lo cerca la prova di guardia)."""
    data = json.loads(frappe.request.data)
    with _processing(endpoint.replace("_", "-"), data) as check:
        import italian_invoice.utilities.fatture as fatture

        result = fatture.handle_sdi_webhook(endpoint, data, check)
        if not result.get("success"):
            frappe.throw(result.get("message", "Errore elaborazione"))
    return f"OK from {endpoint}"

# Configurazione logger
logger = logging.getLogger("openapi.sdi")
logger.setLevel(logging.INFO)

# Configurazione dell'handler per scrivere su file
log_file = os.path.join(frappe.utils.get_bench_path(), "logs", "openapi_sdi.log")
file_handler = logging.FileHandler(log_file)
file_handler.setLevel(logging.INFO)

# Formato del log
formatter = logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
file_handler.setFormatter(formatter)

# Aggiungiamo l'handler al logger
logger.addHandler(file_handler)


def log_sdi_webhook(event_type, payload, fiscal_id=None, company=None, result=None, error=None):
    """Crea un record SDI Webhook Log"""
    log = frappe.new_doc("SDI Webhook Log")
    log.event_type = event_type
    log.fiscal_id = fiscal_id
    log.company = company
    log.payload = json.dumps(payload, indent=2) if isinstance(payload, dict) else payload
    log.response_status = "Error" if error else "Success"
    if result:
        log.processing_result = str(result)
    if error:
        log.error_message = str(error)
    log.insert(ignore_permissions=True)
    frappe.db.commit()
    return log


def get_data_ok(request):
    data = json.loads(frappe.request.data)
    # pprint.pp(data)
    event = data["event"]
    lista_errori = ""
    stato = ""

    if event == "customer-notification":
        uuid = data["data"]["notification"]["invoice_uuid"]
        data_notifica = data["data"]["notification"]["created_at"]
        stato = data["data"]["notification"]["type"]

        if stato == "NE":
            stato = data["data"]["notification"]["message"]["esito_committente"][
                "esito"
            ]

        # Check if "lista_errori" exists
        lista_errori = data["data"]["notification"]["message"].get("lista_errori", "")

    elif event == "customer-invoice":
        uuid = data["data"]["invoice"]["uuid"]
        data_notifica = data["data"]["invoice"]["created_at"]
        stato = "Inviata"

    elif event == "legal-storage-receipt":
        uuid = data["data"]["object_id"]
        # Use updated_at if receipt_received_at is not present
        data_notifica = data["data"].get(
            "receipt_received_at", data["data"]["updated_at"]
        )
        stato = data["data"].get("status", "")

    # Solo testo: una lista arriverebbe a Frappe come operatore e sceglierebbe una transazione qualunque.
    if not isinstance(uuid, str):
        frappe.throw("UUID non valido nel webhook")
    lista_transazioni = frappe.get_list(
        "Transazione SDI",
        filters={"uuid": uuid},
        fields=["name"],
    )
    if len(lista_transazioni) > 0:
        transazione = frappe.get_doc("Transazione SDI", lista_transazioni[0]["name"])

        data_ok = {
            "doc_transazione": transazione,
            "event": event,
            "uuid": uuid,
            "original_data": data,
            "data_notifica": data_notifica,
            "stato": stato,
            "lista_errori": lista_errori,
        }

        return data_ok
    else:
        frappe.throw(f"Transazione non trovata: {uuid}")


def save_notifica(data_ok):
    transazione = data_ok["doc_transazione"]
    fattura = frappe.get_doc(transazione.tipo_fattura, transazione.fattura)
    data_notifica_str = data_ok["data_notifica"]
    data_notifica = parse(data_notifica_str)
    # Convertire `data_notifica` in UTC
    rome_tz = pytz.timezone("Europe/Rome")
    # Convertire `data_notifica` al fuso orario di Roma
    data_notifica_rome = data_notifica.astimezone(rome_tz)

    # Formattare la data in un formato compatibile con il database SQL
    formatted_data_notifica = data_notifica_rome.strftime("%Y-%m-%d %H:%M:%S")

    # Convertire `original_data` in un oggetto Python e poi in una stringa JSON indentata
    formatted_original_data = json.dumps(data_ok["original_data"], indent=2)

    transazione.append(
        "notifiche_sdi",
        {
            "notifica": data_ok["event"],
            "data": formatted_original_data,
            "data_notifica": formatted_data_notifica,
            "uuid": data_ok["uuid"],
        },
    )
    transazione.ultima_notifica = formatted_original_data
    transazione.stato_invio = data_ok["stato"]
    transazione.save()

    fattura.custom_transazione_sdi = transazione.name
    fattura.save()


@frappe.whitelist()
def supplier_invoice():
    """
    Fattura passiva in arrivo da openapi.it, che si presenta col token dell'utente degli avvisi (inviato a
    openapi.it con la configurazione): mai una chiamata senza utente. Passa solo quell'utente: l'elaborazione
    gira poi come Administrator, perché legge Company, Purchase Invoice e Supplier, su cui l'utente degli avvisi
    non ha permessi, e una fattura inventata finirebbe in contabilità.
    """
    frappe.only_for(ALLOWED_ROLES)
    return _deliver("supplier_invoice")


@frappe.whitelist()
def cutomer_invoice():
    frappe.only_for(ALLOWED_ROLES)
    data = json.loads(frappe.request.data)
    with _processing("customer-invoice", data) as check:
        data_ok = get_data_ok(frappe.request.data)
        transazione = data_ok["doc_transazione"]
        check(frappe.db.get_value(transazione.tipo_fattura, transazione.fattura, "company"))
        save_notifica(data_ok)
    return "OK from customer_invoice"


@frappe.whitelist()
def invoice_status_quarantena():
    frappe.only_for(ALLOWED_ROLES)
    data = json.loads(frappe.request.data)
    log_sdi_webhook("invoice-status-quarantena", data, result="Received")
    return "OK from invoice_status_quarantena"


@frappe.whitelist()
def invoice_status_invoice_error():
    frappe.only_for(ALLOWED_ROLES)
    data = json.loads(frappe.request.data)
    log_sdi_webhook("invoice-status-invoice-error", data, result="Received")
    return "OK from invoice_status_invoice_error"


@frappe.whitelist()
def customer_notification():
    """
    Wrapper per retrocompatibilità - delega al provider SDI
    """
    frappe.only_for(ALLOWED_ROLES)
    return _deliver("customer_notification")


@frappe.whitelist()
def legal_storage_missing_vat():
    frappe.only_for(ALLOWED_ROLES)
    data = json.loads(frappe.request.data)
    log_sdi_webhook("legal-storage-missing-vat", data, result="Received")
    return "OK from legal_storage_missing_vat"


@frappe.whitelist()
def legal_storage_receipt():
    """
    Wrapper per retrocompatibilità - delega al provider SDI
    """
    frappe.only_for(ALLOWED_ROLES)
    return _deliver("legal_storage_receipt")

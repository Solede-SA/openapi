import frappe
import json
from urllib.parse import quote

from frappe import _
from italian_invoice.providers.openapi_provider import company_token
import openapi.tools.common_data as common_data
import requests

from openapi.api._client import DEFAULT_TIMEOUT_SEC, describe


def get_company_doc():
    return frappe.get_doc("Company", frappe.defaults.get_global_default("company"))


PARTY_TYPES = ("Customer", "Supplier")
# Ogni azienda restituita da una ricerca si paga
MAX_RESULTS = 50


def only_party_editors(party_type: str):
    """Le ricerche su openapi.it costano e servono a compilare un cliente o un fornitore: passa chi può scriverli."""
    if party_type not in PARTY_TYPES:
        frappe.throw(_("Tipo di anagrafica non previsto"), frappe.PermissionError)
    frappe.has_permission(party_type, "write", throw=True)


@frappe.whitelist()
def search_companies(filters: str | dict, party_type: str):
    """
    Ricerca avanzata aziende con IT-search

    Parametri disponibili:
    - companyName: nome azienda (supporta wildcard *)
    - autocomplete: per autocompletamento
    - province: codice provincia
    - townCode: codice catastale/Belfiore
    - atecoCode: codice ATECO
    - cciaa: Camera di Commercio
    - reaCode: codice REA
    - minTurnover/maxTurnover: fatturato min/max
    - minEmployees/maxEmployees: dipendenti min/max
    - sdiCode: codice SDI
    - legalFormCode: forma giuridica
    - shareHolderTaxCode: CF socio
    - activityStatus: ATTIVA, CESSATA, REGISTRATA, INATTIVA, SOSPESA, IN_ISCRIZIONE
    - pec: indirizzo PEC
    - lat/long/radius: ricerca geografica
    - dataEnrichment: start, advanced, pec, address, shareholders, name
    - dryRun: 1 per simulazione (ritorna solo conteggio)
    - skip/limit: paginazione
    """
    only_party_editors(party_type)
    if isinstance(filters, str):
        filters = json.loads(filters)

    url = common_data.get_service("Company Start", "IT-search")
    company = get_company_doc()

    if not company.custom_open_api_token:
        return {"error": "Token OpenAPI non configurato"}

    headers = {
        "Authorization": company_token(company),
        "Content-Type": "application/json",
    }

    # Parametri predefiniti
    params = {
        "limit": min(int(filters.get("limit", 10)), MAX_RESULTS),
        "dataEnrichment": filters.get("dataEnrichment", "advanced"),
    }

    # Aggiungi solo i parametri forniti
    optional_params = [
        "companyName",
        "autocomplete",
        "vatCode",
        "taxCode",
        "province",
        "townCode",
        "atecoCode",
        "cciaa",
        "reaCode",
        "minTurnover",
        "maxTurnover",
        "minEmployees",
        "maxEmployees",
        "sdiCode",
        "legalFormCode",
        "shareHolderTaxCode",
        "activityStatus",
        "pec",
        "lat",
        "long",
        "radius",
        "dryRun",
        "skip",
        "creationTimestamp",
        "lastUpdateTimestamp",
    ]

    for param in optional_params:
        if param in filters and filters[param]:
            params[param] = filters[param]

    try:
        response = requests.get(url, headers=headers, params=params, timeout=DEFAULT_TIMEOUT_SEC)

        if response.status_code == 200:
            return response.json()
        return {
            "error": f"Errore API: {response.status_code}",
            "details": response.json(),
        }
    except Exception as e:
        frappe.log_error(title="OpenAPI IT-search", message=frappe.get_traceback())
        return {"error": str(e)}


@frappe.whitelist()
def get_company_for_party(party_type: str, vat_or_tax_code: str):
    """La ricerca per partita IVA dei moduli Cliente e Fornitore del Desk."""
    only_party_editors(party_type)
    return get_company_start_data(vat_or_tax_code)


def get_company_start_data(vat_or_tax_code):
    """Recupera dati base azienda con Company Start"""
    if not vat_or_tax_code:
        return {"error": "Inserire partita IVA o codice fiscale"}

    # Pulisci l'input rimuovendo spazi e caratteri speciali
    vat_or_tax_code = vat_or_tax_code.strip().replace(" ", "").replace("-", "")

    chiave_cache = f"openapi|company_start|{vat_or_tax_code}"
    risultato_cache = frappe.cache.get_value(chiave_cache)
    if risultato_cache is not None:
        return risultato_cache

    url = common_data.get_service("Company Start", f"IT-advanced/{quote(vat_or_tax_code, safe='')}")
    company = get_company_doc()

    if not company.custom_open_api_token:
        return {"error": "Token OpenAPI non configurato"}

    headers = {
        "Authorization": company_token(company),
        "Content-Type": "application/json",
    }

    try:
        response = requests.get(url, headers=headers, timeout=DEFAULT_TIMEOUT_SEC)
        # Il codice prima del corpo: una risposta d'errore può non essere JSON (pagina d'errore), e il
        # registro delle ricerche deve dire che cosa ha risposto OpenAPI, non che il JSON è illeggibile.
        if response.status_code == 204:  # risposta vuota: il codice non c'è (per esempio un ente col solo codice fiscale)
            return {"error": "Nessuna azienda con questo codice nel Registro delle Imprese (OpenAPI 204)"}
        if response.status_code == 406:
            return {"error": f"Partita IVA non valida per OpenAPI ({describe(response)})"}
        if response.status_code != 200:
            return {"error": f"OpenAPI IT-advanced ha risposto {describe(response)}"}
        response_data = response.json()
        # IT-advanced restituisce un array in "data" quando success=true
        data = response_data.get("data")
        if not (response_data.get("success") and data):
            return {"error": response_data.get("message", "Errore sconosciuto"), "details": response_data}
        if not isinstance(data, list):
            return {"error": "Nessun dato trovato per questa P.IVA/CF"}
        frappe.cache.set_value(chiave_cache, data[0], expires_in_sec=3600)
        return data[0]
    except Exception as e:
        frappe.log_error(title="OpenAPI IT-advanced", message=frappe.get_traceback())
        return {"error": str(e)}


@frappe.whitelist()
def verify_existing_party(party_type: str, party_name: str):
    """Verifica e confronta dati di un cliente/fornitore esistente con OpenAPI

    Args:
        party_type: 'Customer' o 'Supplier'
        party_name: Nome del documento
    """
    only_party_editors(party_type)
    party = frappe.get_doc(party_type, party_name, check_permission="write")

    if not party.tax_id:
        return {"error": f"Il {party_type.lower()} non ha partita IVA/codice fiscale"}

    openapi_data = get_company_start_data(party.tax_id)

    if "error" in openapi_data:
        return openapi_data

    differences = []

    # Campo nome dipende dal party_type
    name_field = "customer_name" if party_type == "Customer" else "supplier_name"
    party_name_value = getattr(party, name_field, "") or ""

    # Confronta ragione sociale - IT-start usa "companyName"
    openapi_name = openapi_data.get("companyName") or ""
    if openapi_name != party_name_value and openapi_name:
        differences.append(
            {
                "field": name_field,
                "current": party_name_value,
                "openapi": openapi_name,
                "label": "Ragione Sociale",
            }
        )

    # Confronta partita IVA - IT-start usa "vatCode"
    openapi_vat = openapi_data.get("vatCode") or ""
    party_vat = party.tax_id or ""
    if openapi_vat != party_vat and openapi_vat:
        differences.append(
            {
                "field": "tax_id",
                "current": party_vat,
                "openapi": openapi_vat,
                "label": "Partita IVA",
            }
        )

    # Confronta codice fiscale - per le aziende è uguale alla partita IVA
    party_fiscal = getattr(party, "fiscal_code", "") or ""
    if openapi_vat != party_fiscal and openapi_vat:
        differences.append(
            {
                "field": "fiscal_code",
                "current": party_fiscal,
                "openapi": openapi_vat,
                "label": "Codice Fiscale",
            }
        )

    # Verifica stato azienda - IT-start usa "activityStatus"
    if openapi_data.get("activityStatus") == "CESSATA" and not party.disabled:
        differences.append(
            {
                "field": "disabled",
                "current": "Attivo",
                "openapi": "Cessata",
                "label": "Stato Azienda",
            }
        )

    # Verifica codice SDI
    if hasattr(party, "custom_codice_univoco"):
        openapi_sdi = openapi_data.get("sdiCode") or ""
        party_sdi = party.custom_codice_univoco or ""
        if openapi_sdi != party_sdi and openapi_sdi:
            differences.append(
                {
                    "field": "custom_codice_univoco",
                    "current": party_sdi,
                    "openapi": openapi_sdi,
                    "label": "Codice Univoco SDI",
                }
            )

    # Verifica PEC
    if hasattr(party, "pec"):
        openapi_pec = openapi_data.get("pec") or ""
        party_pec = party.pec or ""
        if (
            openapi_pec != party_pec and openapi_pec
        ):  # Solo se OpenAPI ha una PEC diversa
            differences.append(
                {
                    "field": "pec",
                    "current": party_pec,
                    "openapi": openapi_pec,
                    "label": "PEC",
                }
            )

    # Verifica indirizzo e provincia
    if openapi_data.get("address"):
        # Troviamo l'indirizzo principale tramite Dynamic Link
        primary_address = frappe.db.get_value(
            "Dynamic Link",
            {
                "link_doctype": party_type,
                "link_name": party.name,
                "parenttype": "Address",
            },
            "parent",
        )

        if primary_address:
            address_doc = frappe.get_doc("Address", primary_address)

            # Estrai la provincia da OpenAPI
            openapi_province = ""
            if isinstance(openapi_data["address"], dict) and openapi_data[
                "address"
            ].get("registeredOffice"):
                openapi_province = openapi_data["address"]["registeredOffice"].get(
                    "province", ""
                )
            else:
                openapi_province = openapi_data["address"].get("province", "")

            # Confronta provincia
            current_province = address_doc.state or ""

            # Verifica se c'è una differenza O se il formato corrente non è standard
            if openapi_province:
                should_update = False
                current_note = ""
                openapi_note = ""

                # Check se provincia corrente non è 2 lettere
                if current_province and len(current_province) != 2:
                    current_note = " ⚠️ (Formato non standard)"
                    should_update = (
                        True  # Sempre suggerire aggiornamento se formato non standard
                    )

                # Check se provincia OpenAPI non è 2 lettere
                if len(openapi_province) != 2:
                    openapi_note = (
                        " ⚠️ (Formato non standard - dovrebbe essere 2 lettere)"
                    )

                # Check se sono diversi
                if openapi_province != current_province:
                    should_update = True

                if should_update:
                    differences.append(
                        {
                            "field": "address_province",
                            "current": current_province + current_note,
                            "openapi": openapi_province + openapi_note,
                            "label": "Provincia (Indirizzo)",
                            "is_address_field": True,
                        }
                    )

    return {
        "openapi_data": openapi_data,
        "differences": differences,
        "has_differences": len(differences) > 0,
    }


@frappe.whitelist()
def update_party_from_openapi(party_type: str, party_name: str, fields_to_update: str | list):
    """Aggiorna campi selezionati di un cliente/fornitore esistente

    Args:
        party_type: 'Customer' o 'Supplier'
        party_name: Nome del documento
        fields_to_update: Lista di campi da aggiornare
    """
    only_party_editors(party_type)
    if isinstance(fields_to_update, str):
        fields_to_update = json.loads(fields_to_update)

    party = frappe.get_doc(party_type, party_name, check_permission="write")
    address_updated = False

    for field in fields_to_update:
        # Gestisci campi speciali dell'indirizzo
        if field["field"] == "address_province":
            # Recupera l'indirizzo principale
            primary_address = frappe.db.get_value(
                "Dynamic Link",
                {
                    "link_doctype": party_type,
                    "link_name": party_name,
                    "parenttype": "Address",
                },
                "parent",
            )

            if primary_address:
                address_doc = frappe.get_doc("Address", primary_address)
                # Rimuovi eventuali note di warning dalla provincia
                new_province = field["openapi"]
                new_province = new_province.replace(
                    " ⚠️ (Formato non standard - dovrebbe essere 2 lettere)", ""
                )
                new_province = new_province.replace(" ⚠️ (Formato non standard)", "")

                address_doc.state = new_province
                address_doc.save()
                address_updated = True

                if len(new_province) != 2:
                    frappe.log_error(
                        f"Provincia aggiornata con formato non standard: '{new_province}' per {party_type.lower()} {party_name}",
                        "OpenAPI Province Update Warning",
                    )

        # Gestisci campi standard
        elif hasattr(party, field["field"]):
            if field["field"] == "disabled":
                party.disabled = 1 if field["openapi"] == "Cessata" else 0
            else:
                setattr(party, field["field"], field["openapi"])

    party.save()

    party_label = "Cliente" if party_type == "Customer" else "Fornitore"
    message = f"{party_label} {party_name} aggiornato con successo"
    if address_updated:
        message += " (incluso indirizzo)"

    return {"success": True, "message": message}


@frappe.whitelist()
def get_customer_bilancio(customer_name: str):
    """
    Recupera dati bilancio di un cliente tramite IT-advanced (sincrono).

    Args:
        customer_name: Nome del documento Customer

    Returns:
        dict con dati bilancio
    """
    customer = frappe.get_doc("Customer", customer_name, check_permission="write")

    if customer.customer_type != "Company":
        return {"error": "I dati bilancio sono disponibili solo per clienti di tipo Azienda"}

    if not customer.tax_id:
        return {"error": "Il cliente non ha partita IVA/codice fiscale"}

    # Chiama IT-advanced (sincrono) per ottenere dati azienda
    advanced_data = get_company_start_data(customer.tax_id)

    if "error" in advanced_data:
        return advanced_data

    # Estrai dati bilancio
    bilancio = extract_bilancio_data(advanced_data)

    return {
        "success": True,
        "bilancio": bilancio,
        "full_data": advanced_data
    }


def extract_bilancio_data(data):
    """
    Estrae i dati del bilancio dalla risposta IT-advanced.

    Args:
        data: Risposta da IT-advanced

    Returns:
        dict con fatturato, patrimonio_netto, dipendenti, anno
    """
    bilancio = {
        "fatturato": None,
        "patrimonio_netto": None,
        "dipendenti": None,
        "anno_bilancio": None
    }

    # IT-advanced: balanceSheets.last
    balance_sheets = data.get("balanceSheets") or {}
    last_balance = balance_sheets.get("last") or {}

    if last_balance:
        bilancio["fatturato"] = last_balance.get("turnover")
        bilancio["patrimonio_netto"] = last_balance.get("netWorth")
        bilancio["dipendenti"] = last_balance.get("employees")
        bilancio["anno_bilancio"] = last_balance.get("year")

    return bilancio


@frappe.whitelist()
def save_bilancio_to_customer(
    customer_name: str, bilancio_data: str | dict, full_data: str | dict | None = None
):
    """
    Salva i dati del bilancio nei custom fields del cliente.

    Args:
        customer_name: Nome del documento Customer
        bilancio_data: Dati bilancio estratti
        full_data: Dati completi da salvare in JSON (opzionale)
    """
    if isinstance(bilancio_data, str):
        bilancio_data = json.loads(bilancio_data)
    if isinstance(full_data, str):
        full_data = json.loads(full_data)

    customer = frappe.get_doc("Customer", customer_name, check_permission="write")

    # Salva dati bilancio specifici
    if bilancio_data.get("fatturato") is not None:
        customer.custom_bilancio_fatturato = bilancio_data["fatturato"]

    if bilancio_data.get("patrimonio_netto") is not None:
        customer.custom_bilancio_patrimonio_netto = bilancio_data["patrimonio_netto"]

    if bilancio_data.get("dipendenti") is not None:
        customer.custom_bilancio_dipendenti = bilancio_data["dipendenti"]

    if bilancio_data.get("anno_bilancio"):
        customer.custom_bilancio_anno = str(bilancio_data["anno_bilancio"])

    # Salva JSON completo
    if full_data:
        customer.custom_company_full_data = json.dumps(full_data, indent=2, ensure_ascii=False)

    # Data aggiornamento
    customer.custom_bilancio_data_aggiornamento = frappe.utils.now()

    customer.save()

    return {"success": True, "message": "Dati bilancio salvati con successo"}

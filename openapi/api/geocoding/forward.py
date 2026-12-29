"""
Wrapper per il servizio Geocoder di OpenAPI.

Riproduce il pattern di apps/openapi/openapi/api/aziende/company_start.py:
- Authorization Bearer dal token Company.custom_open_api_token
- URL via openapi.tools.common_data.get_service("Geocoder", endpoint)
- Cache Frappe per query ripetute (TTL 7 giorni)
- log_error + return dict {"error": ...} su eccezioni

Risposta normalizzata:
{
  "success": bool,
  "pending": bool,                      # True = sourcing del provider in corso, ritentare
  "lat": float | None, "lon": float | None,
  "confidence": float | None,           # 0..1
  "place_type": str | None,             # "premise"/"street"/"stairs"/"square"/...
  "formatted_address": str | None,
  "city": str | None, "pincode": str | None, "state": str | None, "country": str | None,
  "raw": dict,
  "error": str | None,
}
"""

import hashlib
import time

import frappe
import requests
from italian_invoice.providers.openapi_provider import company_token

import openapi.tools.common_data as common_data


CACHE_TTL_SECONDS = 7 * 24 * 3600  # 7 giorni

# Il Geocoder OpenAPI (provider HERE) risponde in modo asincrono: alla primissima
# richiesta di un indirizzo mai visto ritorna success=True, sourced=True, element vuoto
# ("ho avviato il sourcing, richiedi tra poco"). Non e' un errore: ritentiamo un numero
# limitato di volte. Costanti tenute piccole perche' il geocoding gira in Address.before_save
# (anche nel checkout portale, sincrono): il caso di sourcing lento e' gestito dallo stato
# "Pending" + bottone "Aggiorna geocoder", non allungando l'attesa dell'utente.
SOURCING_RETRY_MAX = 1  # tentativi aggiuntivi oltre al primo
SOURCING_RETRY_DELAY_SEC = 1.5  # attesa tra i tentativi


def _is_sourcing_pending(payload) -> bool:
    """
    True se la risposta indica che il provider ha avviato il sourcing ma il risultato
    non e' ancora pronto: success=True, sourced=True, element non e' un dict popolato
    (tipicamente lista vuota []). Va ritentato, non trattato come "nessun risultato".
    """
    if not isinstance(payload, dict):
        return False
    if not payload.get("success"):
        return False
    if not payload.get("sourced"):
        return False
    element = payload.get("element")
    return not (isinstance(element, dict) and element)


def _get_company_token():
    company_name = frappe.defaults.get_global_default("company")
    if not company_name:
        return None
    return company_token(frappe.get_cached_doc("Company", company_name))


def _normalize_response(payload):
    """
    Mappa la risposta OpenAPI Geocoder allo schema interno.
    Formato OpenAPI: {"element": {...}, "success": bool, "message": str, "error": null}.
    L'element contiene latitude, longitude, streetNumber, streetName, postalCode,
    locality, country, countryCode, adminLevels (1=regione, 2=provincia, 3=comune).
    """
    base = {
        "success": False,
        "pending": False,
        "lat": None, "lon": None,
        "street_number": None, "street_name": None,
        "formatted_address": None,
        "city": None, "pincode": None, "state": None, "country": None,
        "raw": payload,
        "error": None,
    }
    if not isinstance(payload, dict):
        return {**base, "error": "Risposta geocoder non valida (non dict)"}

    if not payload.get("success", True):
        return {**base, "error": payload.get("message") or "Errore geocoder"}

    if _is_sourcing_pending(payload):
        return {**base, "pending": True,
                "error": "Geocodifica in corso — sourcing del provider non completato"}

    element = payload.get("element")
    if not isinstance(element, dict) or not element:
        return {**base, "error": "Geocoder: nessun risultato"}

    lat = element.get("latitude")
    lon = element.get("longitude")
    admin_levels = element.get("adminLevels") or {}
    province = ""
    province_node = admin_levels.get("2") if isinstance(admin_levels, dict) else None
    if isinstance(province_node, dict):
        province = province_node.get("code") or province_node.get("name") or ""

    street_number = element.get("streetNumber") or ""
    street_name = element.get("streetName") or ""
    formatted = ", ".join(filter(None, [
        f"{street_name} {street_number}".strip(),
        f"{element.get('postalCode') or ''} {element.get('locality') or ''}".strip(),
        province,
        element.get("country") or "",
    ]))

    return {
        **base,
        "success": lat is not None and lon is not None,
        "lat": float(lat) if lat is not None else None,
        "lon": float(lon) if lon is not None else None,
        "street_number": street_number,
        "street_name": street_name,
        "formatted_address": formatted,
        "city": element.get("locality") or "",
        "pincode": element.get("postalCode") or "",
        "state": province,
        "country": element.get("countryCode") or element.get("country") or "",
    }


def geocode_address(query):
    """
    Geocodifica un indirizzo in formato libero ("via X 12, 20100 Milano (MI), Italy").
    Ritorna un dict normalizzato (vedi modulo docstring). In caso di errore tecnico
    restituisce {"error": "..."} con campi geografici nulli.
    """
    if not query or not query.strip():
        return {"error": "query vuota", "success": False}
    query = query.strip()

    cache_key = f"openapi|geocode|{hashlib.sha256(query.encode('utf-8')).hexdigest()}"
    cached = frappe.cache.get_value(cache_key)
    if cached is not None:
        return cached

    token = _get_company_token()
    if not token:
        return {"error": "Token OpenAPI non configurato sulla Company", "success": False}

    try:
        url = common_data.get_service("Geocoder", "geocode")
    except Exception as e:
        frappe.log_error(f"OpenApi Service 'Geocoder' non configurato: {e}", "openapi.geocode")
        return {"error": "Servizio 'Geocoder' non configurato in OpenApi Services", "success": False}

    # Il token Company.custom_open_api_token include gia' il prefisso "Bearer "
    # (cfr. apps/openapi/openapi/api/aziende/company_start.py)
    headers = {
        "Authorization": token,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }

    try:
        payload = None
        for attempt in range(SOURCING_RETRY_MAX + 1):
            response = requests.post(url, headers=headers, json={"address": query}, timeout=10)
            if response.status_code != 200:
                details = None
                try:
                    details = response.json()
                except Exception:
                    details = response.text[:500]
                frappe.log_error(
                    f"Geocoder HTTP {response.status_code}: {details}",
                    "openapi.geocode",
                )
                return {"error": f"Geocoder HTTP {response.status_code}", "details": details, "success": False}
            payload = response.json()
            # Il provider ha solo avviato il sourcing: ritenta finche' restano tentativi.
            if not _is_sourcing_pending(payload) or attempt == SOURCING_RETRY_MAX:
                break
            time.sleep(SOURCING_RETRY_DELAY_SEC)
        normalized = _normalize_response(payload)
        # Salva in cache solo le risposte valide (mai il "pending": va ririchiesto)
        if normalized.get("success"):
            frappe.cache.set_value(cache_key, normalized, expires_in_sec=CACHE_TTL_SECONDS)
        return normalized
    except requests.RequestException as e:
        frappe.log_error(f"Geocoder request error: {e}", "openapi.geocode")
        return {"error": str(e), "success": False}

import frappe

from openapi.api.sdi.callback import new_alert_auth_header


def prepare_data(data):
    data = frappe.parse_json(data)
    data["apply_legal_storage"] = bool(data.get("apply_legal_storage", False))
    data["apply_signature"] = bool(data.get("apply_signature", False))

    return data


@frappe.whitelist()
def create_business_register(data: str | dict):
    """
    Wrapper per retrocompatibilità - usa il provider SDI configurato
    Configura il business register per il provider
    """
    data = prepare_data(data)
    company = frappe.get_doc("Company", data["name"], check_permission="write")
    try:
        import italian_invoice.utilities.fatture as fatture

        # Ottieni provider e configura business register
        provider = fatture.get_sdi_provider(company.name)
        return provider.setup_business_register(company, data)

    except Exception as e:
        frappe.log_error(str(e), "SDI Business Register Error")
        frappe.throw(f"Errore business register: {str(e)}")


@frappe.whitelist()
def update_business_register(data: str | dict):
    """
    Aggiorna configurazione business register esistente (PATCH)
    """
    import italian_invoice.utilities.fatture as fatture

    data = prepare_data(data)
    company = frappe.get_doc("Company", data["name"], check_permission="write")

    provider = fatture.get_sdi_provider(company.name)
    result = provider.update_business_register(company, data)

    return result


@frappe.whitelist()
def send_configuration(data: str | dict):
    """
    Wrapper per retrocompatibilità - usa il provider SDI configurato
    Configura i webhook per il provider
    """
    data = prepare_data(data)
    company = frappe.get_doc("Company", data["name"], check_permission="write")
    try:
        import italian_invoice.utilities.fatture as fatture

        # Ottieni provider e configura webhook
        provider = fatture.get_sdi_provider(company.name)
        # La risposta di openapi.it non torna al browser: può ripetere i richiami, token degli avvisi compreso.
        provider.configure_webhooks(company, new_alert_auth_header(company.name))
        return True

    except Exception as e:
        frappe.log_error(str(e), "SDI Configuration Error")
        frappe.throw(f"Errore configurazione: {str(e)}")


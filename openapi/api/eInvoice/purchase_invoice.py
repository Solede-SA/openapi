# Wrapper per retrocompatibilità - delega a italian_invoice
import frappe
import json
from italian_invoice.utilities import fatture_passive


@frappe.whitelist()
def get_or_create_supplier(supplier_vat_id: str, fattura_fornitori_sdi: str):
    """
    Wrapper per retrocompatibilità - usa italian_invoice

    Args:
        supplier_vat_id: Partita IVA del fornitore
        fattura_fornitori_sdi: Nome del documento Fattura Fornitori SDI per recuperare i dati

    Returns:
        dict: Dati del fornitore (esistente o appena creato)
    """
    sdi_doc = frappe.get_doc("Fattura Fornitori SDI", fattura_fornitori_sdi, check_permission="write")
    return fatture_passive.get_or_create_supplier(supplier_vat_id, json.loads(sdi_doc.dati_fattura))


@frappe.whitelist()
def process_supplier_invoice(
    json_data_string: str,
    fattura_fornitori_sdi: str,
    item_mappings: str | list | dict | None = None,
    remember_mappings: str | list | dict | None = None,
):
    """
    Wrapper per retrocompatibilità - delega a italian_invoice
    Mantiene la stessa interfaccia per compatibilità con codice esistente
    """
    frappe.has_permission("Fattura Fornitori SDI", "write", doc=fattura_fornitori_sdi, throw=True)
    return fatture_passive.process_supplier_invoice(
        json_data_string, fattura_fornitori_sdi, item_mappings, remember_mappings
    )


# Wrapper per funzioni helper - manteniamo per retrocompatibilità
# Nel caso qualche codice custom le chiami direttamente


def create_supplier(supplier_data, company):
    """Wrapper per retrocompatibilità - usa italian_invoice"""
    return fatture_passive.create_supplier(supplier_data, company)


def _prepare_invoice_items(invoice_lines, company):
    """Wrapper per retrocompatibilità - usa italian_invoice"""
    return fatture_passive.prepare_invoice_items(invoice_lines, None, company)


def _prepare_invoice_items_with_mapping(invoice_lines, mappings):
    """Wrapper per retrocompatibilità - usa italian_invoice"""
    # Assumiamo che la company sia nel contesto o usa default
    company = frappe.defaults.get_user_default("Company")
    return fatture_passive.prepare_invoice_items(invoice_lines, mappings, company)


def _prepare_invoice_taxes(invoice_summary, company):
    """Wrapper per retrocompatibilità - usa italian_invoice"""
    return fatture_passive.prepare_invoice_taxes(invoice_summary, company)


def _get_supplier_group():
    """Wrapper per retrocompatibilità - usa italian_invoice"""
    return fatture_passive.get_default_supplier_group()


def _get_uom():
    """Wrapper per retrocompatibilità - usa italian_invoice"""
    return fatture_passive.get_default_uom()


def get_country_name(country_code):
    """Wrapper per retrocompatibilità - usa italian_invoice"""
    return fatture_passive.get_country_name(country_code)


def _get_item_code(line):
    """Wrapper per retrocompatibilità - usa italian_invoice"""
    return fatture_passive.get_or_create_item_code(line)


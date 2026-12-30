"""Il campo «Auth Header» della Company conservava in chiaro il token del vecchio utente degli avvisi SDI, un System
Manager. Gli avvisi arrivano dall'utente degli avvisi di ogni azienda (`api/sdi/callback.py`) e il campo non lo legge
più nessuno: si cancella con la sua colonna, e il valore esce dallo storico delle modifiche. Si può rilanciare."""

import frappe
from solede_common.cifratura import fuori_dallo_storico

CAMPO = "custom_auth_header"


def execute():
	frappe.delete_doc("Custom Field", f"Company-{CAMPO}", force=True, ignore_permissions=True)
	fuori_dallo_storico("Company", (CAMPO,))
	frappe.db.sql_ddl(f"alter table `tabCompany` drop column if exists `{CAMPO}`")

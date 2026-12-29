app_name = "openapi"
app_title = "Openapi"
app_publisher = "Solede SA"
app_description = "Gestione OpenApi"
app_email = "info@solede.com"
app_license = "AGPLv3"
# import di modulo: italian_invoice.utilities.fatture (api/sdi/fatture, api/eInvoice)
required_apps = ["italian_invoice", "solede_common"]

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/openapi/css/openapi.css"
# In produzione i file sotto /assets restano nella cache del browser per un anno: un file che cambia i
# metodi che chiama va incluso come bundle, che ha nel nome un'impronta nuova a ogni build.
app_include_js = [
    "openapi_party_utils.bundle.js",
    "/assets/openapi/js/geocode_suggestions.js",
    "/assets/openapi/js/credit_check_dialogs.js",
]

# include js, css files in header of web template
# web_include_css = "/assets/openapi/css/openapi.css"
# web_include_js = "/assets/openapi/js/openapi.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "openapi/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
# doctype_js = {"doctype" : "public/js/doctype.js"}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "openapi/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "openapi.utils.jinja_methods",
# 	"filters": "openapi.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "openapi.install.before_install"

# Registro dei servizi: su entrambi gli agganci di proposito. Su un sito nuovo le patch vengono
# marcate come eseguite senza girare, quindi `after_install` è l'unica via che ci arriva; su un sito
# esistente il servizio nuovo arriva con `after_migrate`, senza una patch dedicata per ognuno.
after_install = "openapi.install.ensure_services"
after_migrate = [
	"openapi.install.ensure_services",
	# Il layout del workspace vive nel JSON dell'app, ma Frappe v16 non riallinea un Workspace
	# già esistente: senza questo, una voce aggiunta al file non comparirebbe mai.
	"openapi.install.sync_openapi_workspace",
]

# Uninstallation
# ------------

# before_uninstall = "openapi.uninstall.before_uninstall"
# after_uninstall = "openapi.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "openapi.utils.before_app_install"
# after_app_install = "openapi.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "openapi.utils.before_app_uninstall"
# after_app_uninstall = "openapi.utils.after_app_uninstall"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "openapi.notifications.get_notification_config"

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# DocType Class
# ---------------
# Override standard doctype classes

# override_doctype_class = {
# 	"ToDo": "custom_app.overrides.CustomToDo"
# }

# Document Events
# ---------------
# Hook on document methods and events

# doc_events = {
# 	"*": {
# 		"on_update": "method",
# 		"on_cancel": "method",
# 		"on_trash": "method"
# 	}
# }

# Scheduled Tasks
# ---------------

scheduler_events = {
	"daily": [
		"openapi.openapi.doctype.openapi_marca_temporale_settings.openapi_marca_temporale_settings.check_lotto_e_alert",
	],
	# Il token di openapi.com dura al massimo un anno: ogni mese lo si riporta a un anno di vita.
	"monthly": [
		"openapi.api.oauth.renew_all",
	],
	"cron": {
		"*/10 * * * *": [
			"openapi.api.aziende.negativita_persona.poll_pending_requests",
		],
		"*/30 * * * *": [
			"openapi.api.esignature.services.poll_pending_certificates",
		],
	},
}

# Testing
# -------

# before_tests = "openapi.install.before_tests"

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "openapi.event.get_events"
# }
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "openapi.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["openapi.utils.before_request"]
# after_request = ["openapi.utils.after_request"]

# Job Events
# ----------
# before_job = ["openapi.utils.before_job"]
# after_job = ["openapi.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"openapi.auth.validate"
# ]

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

doctype_js = {
    "Company": "public/js/custom_company.js",
    "Customer": "public/js/custom_customer.js",
    "Supplier": "public/js/custom_supplier.js",
    "Sales Invoice": "public/js/custom_sales_invoice.js",
    "Purchase Invoice": "public/js/custom_purchase_invoice.js",
    "Address": "public/js/custom_address.js",
}

doc_events = {
    "Address": {
        "before_save": "openapi.api.geocoding.validator.validate_and_geocode_address_hook",
    },
}

doctype_list_js = {
    "Customer": "public/js/custom_customer_list.js",
    "Sales Invoice": "public/js/custom_sales_invoice_list.js",
}

# Gli avvisi di openapi.it arrivano come utente degli avvisi, un Website User: sui siti che chiudono /api agli
# utenti del portale (solede_common.portal_gate) i richiami devono stare nell'elenco. Il modulo espone solo
# quelli, e accettano solo il ruolo di quell'utente (api/sdi/callback.py).
portal_api_allowlist = ["/api/method/openapi.api.sdi.callback."]

fixtures = [
    # Il ruolo dell'utente con cui openapi.it si presenta ai nostri avvisi (callback.ALERT_ROLE)
    {"dt": "Role", "filters": [["name", "in", ["Avvisi SDI"]]]},
    {"dt": "Desktop Icon", "filters": [["app", "=", "openapi"]]},
    {
        "dt": "Custom Field",
        "filters": [
            [
                "module",
                "in",
                [
                    "Openapi",
                ],
            ],
        ],
    },
    {
        "dt": "Print Format",
        "filters": [
            [
                "module",
                "in",
                [
                    "Openapi",
                ],
            ],
        ],
    },
    {
        "dt": "Web Form",
        "filters": [
            [
                "module",
                "in",
                [
                    "Openapi",
                ],
            ],
        ],
    },
    {
        "dt": "Property Setter",
        "filters": [
            [
                "module",
                "in",
                [
                    "Openapi",
                ],
            ],
        ],
    },
]

"""Token e chiave di openapi.it sulla Company erano campi in chiaro, leggibili da chi apre la società e da ogni query
sul database. Ora sono campi Password: il valore passa dove Frappe cifra le password e sparisce dallo storico delle
modifiche (`solede_common.cifratura.in_password`). Il tipo del campo lo cambia la fixture, dopo le patch."""

from solede_common.cifratura import in_password


def execute():
	in_password("Company", ("custom_open_api_key", "custom_open_api_token"))

frappe.ui.form.on('Company', {
    refresh: function (frm) {
        if (frm.doc.custom_business_configuration) {
            frm.set_df_property('custom_crea_configurazione_openapi', 'hidden', true);
            frm.add_custom_button(__('Aggiorna Configurazione OpenAPI'), function () {
                frm.trigger('custom_aggiorna_configurazione_openapi');
            }, __('OpenAPI'));
        }
    },
    custom_crea_configurazione_openapi: function (frm) {
        console.log(frm.doc)
        frappe.call({
            type: "POST",
            method: "openapi.api.sdi.configurazione.create_business_register",
            args: {
                data: {
                    "fiscal_id": frm.doc.tax_id,
                    "name": frm.doc.name,
                    "email": frm.doc.tax_id + "@solede.com",
                    "apply_signature": frm.doc.custom_apply_signature,
                    "apply_legal_storage": frm.doc.custom_apply_legal_storage

                },
            },
            freeze: true,
            callback: function (r) {
                if (r.message) {
                    console.log(r.message)
                    frm.dirty()
                    frm.doc.custom_business_configuration = JSON.stringify(r.message)
                    frm.save()
                    frm.refresh()
                    frappe.msgprint("Configurazione Generata")
                }

            }
        })
    },
    custom_aggiorna_configurazione_openapi: function (frm) {
        frappe.call({
            type: "POST",
            method: "openapi.api.sdi.configurazione.update_business_register",
            args: {
                data: {
                    "fiscal_id": frm.doc.tax_id,
                    "name": frm.doc.name,
                    "email": frm.doc.tax_id + "@solede.com",
                    "apply_signature": frm.doc.custom_apply_signature,
                    "apply_legal_storage": frm.doc.custom_apply_legal_storage
                },
            },
            freeze: true,
            callback: function (r) {
                if (r.message) {
                    console.log(r.message)
                    frm.dirty()
                    frm.doc.custom_business_configuration = JSON.stringify(r.message)
                    frm.save()
                    frm.refresh()
                    frappe.msgprint("Configurazione Aggiornata")
                }
            }
        })
    },
    custom_rinnova_token_openapi: function (frm) {
        // Il rinnovo legge email e chiave dal database: con modifiche non salvate userebbe i valori vecchi.
        if (frm.is_dirty()) {
            frappe.throw(__("Salvare la società prima di rinnovare il token."));
        }
        frappe.call({
            method: "openapi.api.oauth.renew_now",
            args: { company: frm.doc.name },
            freeze: true,
            callback: function (r) {
                frappe.show_alert({
                    message: __("Token rinnovato: scade il {0}", [frappe.datetime.str_to_user(r.message)]),
                    indicator: "green",
                });
                frm.reload_doc();
            }
        })
    },
    custom_invia_configurazione: function (frm) {
        frappe.call({
            type: "POST",
            method: "openapi.api.sdi.configurazione.send_configuration",
            args: {
                data: {
                    "name": frm.doc.name,
                }
            },
            freeze: true,
            callback: function (r) {
                if (r.message) {
                    console.log(r.message)
                    frappe.msgprint("Configurazione Inviata")
                }

            }
        })
    }
})
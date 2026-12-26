# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The OAuth Client that the SolidWorks add-in signs in with. A site has it only while the connector is on."""

import frappe

from chatnext_plm.cad.logic.addin import CLIENT_ID, OAUTH_CLIENT

CLIENT = "OAuth Client"


def allow():
    """Its id is the same on every site, so that nobody has to type it into the add-in."""
    if not frappe.db.exists(CLIENT, CLIENT_ID):
        client = frappe.get_doc({"doctype": CLIENT, **OAUTH_CLIENT})
        # The values are fixed, and who may switch the connector on is a right on its settings.
        client.insert(set_name=CLIENT_ID, ignore_permissions=True)


def stop():
    """Nobody stays signed in through a client that is gone."""
    for signed_in in ("OAuth Bearer Token", "OAuth Authorization Code"):
        frappe.db.delete(signed_in, {"client": CLIENT_ID})
    frappe.delete_doc(CLIENT, CLIENT_ID, ignore_missing=True, force=True, ignore_permissions=True)

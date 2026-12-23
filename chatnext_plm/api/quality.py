# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
import frappe

from chatnext_plm.api.guard import require_roles
from chatnext_plm.logic import persona

ROLES = ("PLM Quality Manager",)
QUALITY_ECO_TYPES = ("Quality", "Safety", "Compliance")


def _quality_ecos(fields):
    return frappe.get_list(
        "PLM ECO", filters={"state": ["in", list(persona.ECO_OPEN_STATES)],
                            "eco_type": ["in", list(QUALITY_ECO_TYPES)]},
        fields=fields)


@frappe.whitelist()
def get_summary():
    require_roles(*ROLES)
    return {
        "open_ecos": _quality_ecos(["name", "title", "eco_type", "state", "modified"]),
        "released_documents": frappe.get_list(
            "PLM Document", filters={"state": "Released"}, fields=["doc_type", {"COUNT": "name", "as": "n"}],
            group_by="doc_type"),
    }


@frappe.whitelist()
def card_open_quality_ecos(filters=None):
    require_roles(*ROLES)
    return {"value": len(_quality_ecos(["name"])), "fieldtype": "Int"}

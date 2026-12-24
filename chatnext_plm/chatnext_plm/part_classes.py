# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Check a part against its class; the classes are a tree and pass attributes down."""

import frappe
from frappe import _

from chatnext_plm.logic import part_class as logic

FIELDS = ["attribute_name", "attribute_type", "options", "reqd", "uom"]


def schema_of(part_class):
    """The attributes of a class, its own and inherited."""
    chain, seen = [], set()
    while part_class and part_class not in seen:
        seen.add(part_class)
        chain.append(frappe.get_all(
            "PLM Part Class Attribute", filters={"parenttype": "PLM Part Class", "parent": part_class},
            fields=FIELDS, order_by="idx"))
        part_class = frappe.db.get_value("PLM Part Class", part_class, "parent_plm_part_class")
    return logic.inherited_schema(reversed(chain))


def _object(doc, field):
    try:
        return logic.parse_object(doc.get(field))
    except ValueError:
        frappe.throw(_("{0} must be a JSON object").format(_(doc.meta.get_label(field))))


def validate_part(doc):
    """Refuse bad values on save. Required values are only demanded at release."""
    if (doc.get("mass_kg") or 0) < 0:
        frappe.throw(_("Mass cannot be negative"))
    _object(doc, "metadata_json")
    values = _object(doc, "class_attributes")
    if not values:
        return
    if not doc.get("part_class"):
        frappe.throw(_("Set a Part Class before giving class attributes"))
    errors = logic.value_errors(schema_of(doc.get("part_class")), values)
    if errors:
        frappe.throw("<br>".join(_(message).format(frappe.utils.escape_html(name))
                                 for message, name in errors), title=_("Invalid class attributes"))


def carried_values(doc):
    """The class values a next revision can keep: the class may have changed since."""
    values = logic.parse_object(doc.get("class_attributes"))
    if not values:
        return None
    schema = schema_of(doc.get("part_class"))
    return frappe.as_json({name: value for name, value in values.items()
                           if not logic.value_errors(schema, {name: value})})


def release_guard(doc):
    """``plm_release_guards``: a part is released with every required attribute filled."""
    if doc.doctype != "PLM Item Revision" or not doc.get("part_class"):
        return None
    missing = logic.missing_required(schema_of(doc.get("part_class")),
                                     logic.parse_object(doc.get("class_attributes")))
    if missing:
        return _("{0}: required class attributes are empty: {1}").format(doc.name, ", ".join(missing))

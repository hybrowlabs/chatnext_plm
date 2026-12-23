# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Framework-free template/variant rules for PLM Item Revisions.

A *template* revision declares attribute names (``attributes``: list of
names). A *variant* revision points at a released template (``variant_of``,
a part number) and supplies one value per attribute (``attribute_values``:
``{name: value}``). On release the ERPNext Item is created as a template
(``has_variants=1``) or a variant (``variant_of`` set), matching ERPNext's
own template/variant model.
"""

from chatnext_plm.logic import sync as base


def variant_suffix(attribute_values, order):
    """Deterministic name suffix, e.g. ``Red-L`` for order [Colour, Size]."""
    return "-".join(str(attribute_values[a]).strip().replace(" ", "") for a in order)


def validate_template(rev):
    errors = []
    attrs = [a.strip() for a in (rev.get("attributes") or []) if a and a.strip()]
    if not attrs:
        errors.append("A template needs at least one attribute.")
    if len(set(attrs)) != len(attrs):
        errors.append("Template attributes must be unique.")
    if rev.get("variant_of"):
        errors.append("A template cannot itself be a variant.")
    return errors


def validate_variant(rev, template, siblings=()):
    """Errors for variant *rev* against its *template* revision dict.

    ``siblings`` are the other variants of the same template (dicts with
    ``name`` and ``attribute_values``); two parts cannot have the same combination.
    """
    errors = []
    if not template:
        return ["Template revision not found."]
    if not template.get("is_template"):
        errors.append("%s is not a template." % template.get("part_number"))
    if template.get("state") != "Released":
        errors.append("The template must be Released before its variants.")
    if rev.get("is_template"):
        errors.append("A revision cannot be both template and variant.")
    attrs = list(template.get("attributes") or [])
    values = rev.get("attribute_values") or {}
    missing = [a for a in attrs if values.get(a) in (None, "")]
    extra = sorted(set(values) - set(attrs))
    if missing:
        errors.append("Missing attribute value(s): " + ", ".join(missing))
    if extra:
        errors.append("Unknown attribute(s): " + ", ".join(extra))
    if not missing and not extra:
        combo = tuple(str(values[a]).strip().lower() for a in attrs)
        for s in siblings:
            if s.get("name") == rev.get("name") or (
                    s.get("part_number") and s.get("part_number") == rev.get("part_number")):
                continue  # other revisions of this part share its combination
            sv = s.get("attribute_values") or {}
            if tuple(str(sv.get(a, "")).strip().lower() for a in attrs) == combo:
                errors.append("Variant combination already exists on %s." % s.get("name"))
                break
    return errors


def plan_variant_item_sync(rev, template=None, item=None, has_stock=False):
    """Like :func:`sync.plan_item_sync`, adding template/variant Item fields.

    They are set only when the Item is created; its attribute set never changes after.
    """
    if item is not None:
        return base.plan_item_sync(rev, item, has_stock)
    if rev.get("is_template"):
        errors = validate_template(rev)
        extra = {"has_variants": 1,
                 "attributes": [{"attribute": a} for a in rev.get("attributes") or []]}
    elif rev.get("variant_of"):
        errors = validate_variant(rev, template)
        extra = {"variant_of": (template or {}).get("part_number"),
                 "attributes": [{"attribute": a, "attribute_value": (rev.get("attribute_values") or {}).get(a)}
                                for a in (template or {}).get("attributes") or []]}
    else:
        return base.plan_item_sync(rev, item, has_stock)
    if errors:
        return {"action": "blocked", "values": {}, "errors": errors}
    plan = base.plan_item_sync(rev, item, has_stock)
    if plan["action"] == "create":
        plan["values"].update(extra)
    return plan

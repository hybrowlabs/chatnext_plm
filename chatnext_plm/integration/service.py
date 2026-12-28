# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Applies sync plans from ``chatnext_plm.logic.sync`` to ERPNext.

All entry points are idempotent: matching is by the stored link, and the plan
is ``noop`` when ERPNext already matches. Needs a real site to run; the
decisions are unit-tested in tests/test_sync_logic.py.
"""

import frappe
from frappe import _

from chatnext_plm.integration import item_files, item_text, parent_boms, production_setup, subcontracting_boms
from chatnext_plm.integration.guards import SYNC_FLAG
from chatnext_plm.integration.variant_items import TEMPLATE_FLAG, copy_template
from chatnext_plm.integration.reorder import stop as stop_reordering
from chatnext_plm.logic import revision_record, variants
from chatnext_plm.logic.bom_types import key, takes_default
from chatnext_plm.logic import sync as plan
from chatnext_plm.logic.open_work import NEEDS_BOM_STATUSES, OPEN_SUBCONTRACTING_STATUSES

REVISION = "PLM Item Revision"
BOM = "PLM BOM"


def _set_status(doctype, name, status, error=""):
    frappe.db.set_value(doctype, name, {"sync_status": status, "sync_error": error[:1000]},
                        update_modified=False)


def _bin_qty(item_code):
    """The stock and the open order quantities of an Item over all warehouses."""
    return frappe.db.sql(
        """select sum(actual_qty) as actual_qty, sum(ordered_qty) as ordered_qty,
            sum(reserved_qty) as reserved_qty,
            sum(reserved_qty_for_production) as reserved_qty_for_production,
            sum(reserved_qty_for_sub_contract) as reserved_qty_for_sub_contract
        from `tabBin` where item_code=%s""", item_code, as_dict=True)[0]


def _open_work_orders(item_code=None, bom_no=None):
    filters = {"docstatus": 1, "status": ["in", list(NEEDS_BOM_STATUSES)]}
    if item_code:
        filters["production_item"] = item_code
    if bom_no:
        filters["bom_no"] = bom_no
    return frappe.db.count("Work Order", filters)


def open_orders_on(bom_no):
    """Why this ERPNext BOM has to stay active, or an empty list."""
    found = [(_open_work_orders(bom_no=bom_no), _("{0} open Work Order(s) use this BOM"))]
    orders = frappe.get_all("Subcontracting Order Item", filters={"bom": bom_no, "docstatus": 1}, pluck="parent")
    if orders:
        found.append((frappe.db.count("Subcontracting Order", {
            "name": ["in", orders], "docstatus": 1, "status": ["in", list(OPEN_SUBCONTRACTING_STATUSES)]}),
            _("{0} open Subcontracting Order(s) use this BOM")))
    return [message.format(count) for count, message in found if count]


def reasons_to_stay_active(bom, item):
    """Why the ERPNext BOM of this Obsolete PLM BOM has to stay active, or an empty list.

    BOMs that name it count only if nothing replaces it. Otherwise ERPNext moves them to the new one.
    """
    reasons = open_orders_on(bom.erpnext_bom)
    if _replaced_erp_bom(item, bom):
        return reasons
    boms, subcontracting = parent_boms.names_on(bom.erpnext_bom)
    if boms:
        reasons.append(_("These BOMs use it: {0}. Release a new BOM for those parts, or cancel them in "
                         "ERPNext").format(_listed(boms)))
    if subcontracting:
        reasons.append(_("These Subcontracting BOMs use it: {0}. Turn off Is Active on them").format(
            _listed(subcontracting)))
    return reasons


def _listed(names, most=5):
    more = len(names) - most
    return ", ".join(names[:most]) + (_(" and {0} more").format(more) if more > 0 else "")


def drop_default(erp_bom, item):
    """New BOMs must not take this one. ERPNext keeps its own copy of the default on the Item."""
    frappe.db.set_value("BOM", erp_bom, "is_default", 0)
    if frappe.db.get_value("Item", item, "default_bom") == erp_bom:
        frappe.db.set_value("Item", item, "default_bom", None)


def _plan_item(rev, item):
    """Item plan for a revision, including ERPNext template/variant setup."""
    view = revision_record.variant_view(rev)
    template = None
    if view["variant_of"] and not item:
        found = frappe.db.get_value(REVISION, {"part_number": view["variant_of"], "state": "Released"},
                                    "name")
        if found:
            doc = frappe.get_doc(REVISION, found)
            if not doc.get("erpnext_item"):
                return {"action": "blocked", "values": {},
                        "errors": [_("Template {0} has not been synced yet.").format(view["variant_of"])]}
            # ERPNext links a variant to the template's Item code.
            template = dict(revision_record.variant_view(doc), part_number=doc.erpnext_item)
    view["description"] = item_text.as_stored(rev.get("description"), rev.get("title"))
    return variants.plan_variant_item_sync(dict(rev.as_dict(), **view), template,
                                           item.as_dict() if item else None)


def _item_of_another_revision(rev):
    """The Item code can differ from the part number: ERPNext may have named it by a series."""
    for item in frappe.get_all(REVISION, filters={"part_number": rev.part_number,
                                                  "erpnext_item": ["is", "set"]},
                               pluck="erpnext_item", order_by="creation desc"):
        if frappe.db.exists("Item", item):
            return item
    return None


def sync_item_revision(name):
    """Create or update the ERPNext Item for a Released revision. Returns the plan."""
    rev = frappe.get_doc(REVISION, name)
    if rev.state == "Obsolete":
        # Retries of a blocked obsoletion come through the same sync handler.
        return obsolete_item_revision(name)
    item = None
    if rev.get("erpnext_item") and frappe.db.exists("Item", rev.erpnext_item):
        item = frappe.get_doc("Item", rev.erpnext_item)
    elif frappe.db.exists("Item", rev.part_number):
        # Adopt only an Item that is not owned by another PLM revision chain.
        existing = frappe.get_doc("Item", rev.part_number)
        if existing.get("plm_item_revision") or existing.get("plm_lifecycle_state"):
            item = existing
        else:
            _set_status(REVISION, name, "Failed", _("Item {0} exists and is not managed by PLM").format(rev.part_number))
            return {"action": "blocked", "errors": ["Item exists and is not managed by PLM"]}
    elif other := _item_of_another_revision(rev):
        item = frappe.get_doc("Item", other)

    result = _plan_item(rev, item)
    if result["action"] == "blocked":
        _set_status(REVISION, name, "Failed", "; ".join(result["errors"]))
        return result
    frappe.flags[SYNC_FLAG] = True
    try:
        if result["action"] == "create":
            item = frappe.get_doc(dict(result["values"], doctype="Item"))
            if result["values"].get("variant_of"):
                copy_template(item, result["values"])
            # With "Naming Series" in Stock Settings, ERPNext would replace the part number.
            item.insert(ignore_permissions=True, set_name=rev.part_number)
        elif result["action"] == "update":
            item.update(result["values"])
            item.save(ignore_permissions=True)
    finally:
        # A template whose save failed must not mark the variants synced after it as copies.
        frappe.flags[SYNC_FLAG], frappe.flags[TEMPLATE_FLAG] = False, None
    frappe.db.set_value(REVISION, name, "erpnext_item", item.name, update_modified=False)
    item_files.refresh(item.name)
    _set_status(REVISION, name, "Synced")
    return result


def obsolete_item_revision(name):
    """Disable the Item when the last released revision becomes Obsolete."""
    rev = frappe.get_doc(REVISION, name)
    if not rev.get("erpnext_item"):
        _set_status(REVISION, name, "Synced")
        return {"action": "noop", "blockers": []}
    item = frappe.get_doc("Item", rev.erpnext_item)
    # Before the block check: superseded drawings go even if the Item cannot be disabled yet.
    item_files.refresh(item.name)
    result = _plan_obsolete(rev, item)
    if result["action"] == "blocked":
        if item.get("plm_lifecycle_state") != rev.state:  # once: a person may set levels again
            comment = stop_reordering(item)
            _save(item, {"plm_lifecycle_state": rev.state})
            if comment:
                item.add_comment("Comment", comment)
        error = _("{0}. The daily job disables the Item once this clears").format("; ".join(result["blockers"]))
        _set_status(REVISION, name, "Failed", error)
        return dict(result, errors=[error])
    if result["action"] == "update":
        _save(item, result["values"])
    _set_status(REVISION, name, "Synced")
    return result


def _save(item, values):
    frappe.flags[SYNC_FLAG] = True
    try:
        item.update(values)
        item.save(ignore_permissions=True)
    finally:
        frappe.flags[SYNC_FLAG], frappe.flags[TEMPLATE_FLAG] = False, None


def _plan_obsolete(rev, item):
    newer = frappe.db.exists(REVISION, {"part_number": rev.part_number, "state": "Released",
                                        "name": ["!=", rev.name]})
    found = _bin_qty(item.name)
    return plan.plan_item_obsolete(item, bool(newer), _open_work_orders(item_code=item.name),
                                   found["actual_qty"], open_qty=found,
                                   used_by=_listed(parent_boms.with_component(item.name)))


def can_obsolete(name):
    """Whether the Item of this Obsolete revision can be disabled now, or was never marked as obsolete."""
    rev = frappe.db.get_value(REVISION, name, ["name", "part_number", "erpnext_item"], as_dict=True)
    item = rev.erpnext_item and frappe.db.get_value("Item", rev.erpnext_item, ["name", "disabled", "plm_lifecycle_state"], as_dict=True)
    return bool(item) and (item.plm_lifecycle_state != "Obsolete" or _plan_obsolete(rev, item)["action"] != "blocked")


def resolve_component(component, component_type=None):
    """The Item code a BOM line component stands for, or None.

    An Item may have the name of a part revision, so the type of the line decides.
    """
    if component_type != "Item" and frappe.db.exists(REVISION, component):
        return frappe.db.get_value(REVISION, component, "erpnext_item")
    return component if frappe.db.exists("Item", component) else None


def takes_whole_numbers(uom, item_code):
    uom = uom or frappe.db.get_value("Item", item_code, "stock_uom")
    return bool(frappe.db.get_value("UOM", uom, "must_be_whole_number"))


def has_default_bom(item_code):
    """ERPNext fills in this BOM on a line that names none."""
    return bool(frappe.db.get_value("Item", item_code, "default_bom"))


def unit_conversion(uom, item_code):
    """The factor from ``uom`` to the Item's stock unit, or None, and that stock unit."""
    item = frappe.db.get_value("Item", item_code, ["stock_uom", "variant_of", "is_stock_item"], as_dict=True)
    if not item:
        return 1.0, None  # a deleted Item: ERPNext refuses the line and says so
    if uom == item.stock_uom or not item.is_stock_item:
        return 1.0, item.stock_uom
    from erpnext.stock.doctype.item.item import get_uom_conv_factor

    own = {"parenttype": "Item", "uom": uom}
    factor = frappe.db.get_value("UOM Conversion Detail", dict(own, parent=item_code), "conversion_factor")
    # A variant also uses its template's units, if both are stocked in the same one.
    if not factor and item.variant_of and frappe.db.get_value(
            "Item", item.variant_of, "stock_uom") == item.stock_uom:
        factor = frappe.db.get_value(
            "UOM Conversion Detail", dict(own, parent=item.variant_of), "conversion_factor")
    return factor or get_uom_conv_factor(uom, item.stock_uom) or None, item.stock_uom


def _company_values(bom, rev, item, components):
    """The company, currency and exchange rate of the ERPNext BOM, and why it cannot be made.

    The company is that of the plant, else of the part; with neither, ERPNext takes its default.
    ERPNext replaces a BOM only by one of the same company and currency, so a BOM that other
    BOMs still use passes its own on. It also wants one currency in a BOM and the BOMs of its lines,
    so those decide the currency before the company does.
    """
    company = (bom.get("plant") and frappe.db.get_value("Warehouse", bom.plant, "company")) or rev.get("company")
    currency, used = None, parent_boms.still_used(item, bom)
    if used:
        old = frappe.db.get_value("BOM", used[0], ["company", "currency"], as_dict=True)
        company, currency = old.company, old.currency
    lines = _component_currencies(components)
    if len(set(lines.values()) | ({currency} if currency else set())) > 1:
        listed = ", ".join("%s (%s)" % line for line in sorted(lines.items()))
        if currency:
            error = _("Other BOMs use {0} in {1}, so the new BOM needs that currency too. The default BOMs of its "
                      "components have: {2}.").format(used[0], currency, listed)
        else:
            error = _("The default BOMs of the components have different currencies: {0}.").format(listed)
        return {}, error + " " + _("ERPNext takes one currency only. Give each of these Items a default BOM in the "
                                   "same currency there, then retry.")
    currency = currency or next(iter(lines.values()), None)
    if not company and not currency:
        return {}, None
    home = frappe.db.get_value("Company", company or frappe.defaults.get_user_default("Company"), "default_currency")
    values = {"currency": currency or home}
    if company:
        values["company"] = company
    if home and currency and currency != home:
        from erpnext.setup.utils import get_exchange_rate

        # Without a rate ERPNext makes the BOM all the same, with a cost of 0 in the company's currency.
        values["conversion_rate"] = get_exchange_rate(currency, home, args="for_buying")
        if not values["conversion_rate"]:
            return {}, _("ERPNext has no exchange rate from {0} to {1}. Add a Currency Exchange there, "
                         "then retry.").format(currency, home)
    return values, None


def _component_currencies(components):
    """The currency of the default BOM of each Item that has one: ERPNext gives a line that BOM."""
    found = {}
    for item in sorted(set(components)):
        default = frappe.db.get_value("Item", item, "default_bom")
        currency = default and frappe.db.get_value("BOM", default, "currency")
        if currency:
            found[item] = currency
    return found


def sync_bom(name):
    """Create the ERPNext BOM for a Released PLM BOM and switch the default."""
    bom = frappe.get_doc(BOM, name)
    if bom.state == "Obsolete":
        # Retries of a blocked obsoletion come through the same sync handler.
        return obsolete_bom(bom)
    rev = frappe.get_doc(REVISION, bom.item_revision)

    previous = _replaced_erp_bom(rev.get("erpnext_item"), bom)
    result = plan.plan_bom_sync(
        dict(bom.as_dict(), revision=rev.revision), resolve_component, rev.get("erpnext_item"),
        # A cancelled BOM (docstatus 2) does not count, so a manual retry recreates it.
        existing_bom=bom.get("erpnext_bom") if bom.get("erpnext_bom") and frappe.db.exists(
            "BOM", {"name": bom.erpnext_bom, "docstatus": ["<", 2]}) else None,
        scrap_sync_mode=frappe.db.get_single_value("PLM Settings", "scrap_sync_mode") or plan.REFERENCE_ONLY,
        whole_number=takes_whole_numbers, conversion=unit_conversion, has_bom=has_default_bom,
        previous_bom=previous,
        previous_has_open_work_orders=bool(previous and open_orders_on(previous)))
    if result["action"] == "blocked":
        _set_status(BOM, name, "Failed", "; ".join(result["errors"]))
        return result
    if result["action"] == "noop":
        return _check_bom(name, bom.erpnext_bom, result) or _finish_bom(name, bom.erpnext_bom, result)

    company, error = _company_values(bom, rev, rev.get("erpnext_item"),
                                     [line["item_code"] for line in result["payload"]["items"]])
    if error:
        _set_status(BOM, name, "Failed", error)
        return dict(result, action="blocked", errors=[error])

    frappe.flags[SYNC_FLAG] = True
    try:
        if result["previous"]:
            # Switch the default off first so ERPNext's single-default rule holds.
            frappe.db.set_value("BOM", result["previous"]["name"],
                                {k: v for k, v in result["previous"].items() if k != "name"})
        setup = production_setup.source(rev.get("erpnext_item"), bom)
        doc, left_out = production_setup.make(dict(result["payload"], **company), setup)
    finally:
        frappe.flags[SYNC_FLAG] = False
    frappe.db.set_value(BOM, name, "erpnext_bom", doc.name, update_modified=False)
    if left_out:
        _tell_left_out(bom, doc.name, setup, left_out)
    return _finish_bom(name, doc.name, result)


def _tell_left_out(bom, erp_bom, setup, left_out):
    from chatnext_plm.chatnext_plm import notifications

    what, reason = left_out
    notifications.production_settings_left_out(bom, _(
        "{0} was made without the {1} of {2}. Reason: {3} To add them, submit a new version of {0} in ERPNext."
    ).format(erp_bom, what, setup, reason.rstrip(".") + "."))


def _finish_bom(name, erp_bom, result):
    """Move the BOMs above and the Subcontracting BOMs to the new BOM. A refusal keeps the new BOM and is tried again."""
    errors = parent_boms.replace(erp_bom) + subcontracting_boms.move(erp_bom)
    if errors:
        _set_status(BOM, name, "Failed", "; ".join(errors))
        return dict(result, action="blocked", errors=errors)
    _set_status(BOM, name, "Synced")
    return result


def _check_bom(name, erp_bom, result):
    """The result if the submitted ERPNext BOM differs, which a retry cannot rewrite, else None.

    It runs before the BOMs above move: ERPNext does not cancel a BOM that others use.
    """
    from chatnext_plm.integration import bom_drift

    found = bom_drift.difference(name, erp_bom)
    if not found:
        return None
    errors = [_("{0} differs from PLM: {1}. Correct it in ERPNext, or cancel it there, then retry.").format(
        erp_bom, found[:800])]  # the status keeps 1000 characters
    _set_status(BOM, name, "Failed", errors[0])
    return dict(result, action="blocked", errors=errors)


def _replaced_erp_bom(item, bom):
    """The ERPNext BOM a release of ``bom`` replaces: PLM-made, of the same type and plant.

    Manufacturing for all plants replaces the current default; others are never the
    default, so theirs is the latest one still active.
    """
    if not item:
        return None
    default = takes_default(bom)
    filters = {"item": item, "docstatus": 1, "plm_bom": ["is", "set"],
               "is_default" if default else "is_active": 1}
    for erp in frappe.get_all("BOM", filters=filters, fields=["name", "plm_bom"], order_by="creation desc"):
        if erp.name == bom.get("erpnext_bom"):
            continue
        other = frappe.db.get_value("PLM BOM", erp.plm_bom, ["bom_type", "plant"], as_dict=True)
        if key(other or {}) == key(bom):
            return erp.name
    return None


def obsolete_bom(bom):
    """Retire the ERPNext BOM of an Obsolete PLM BOM.

    It stops being the default at once and is deactivated when no open order and no
    active BOM uses it any more; until then the sync is Failed and retried.
    """
    erp = bom.get("erpnext_bom") and frappe.db.get_value(
        "BOM", bom.erpnext_bom, ["name", "item", "docstatus"], as_dict=True)
    if not erp or erp.docstatus != 1:
        _set_status(BOM, bom.name, "Synced")
        return {"action": "noop", "errors": []}
    drop_default(erp.name, erp.item)
    errors = reasons_to_stay_active(bom, erp.item)
    if errors:
        _set_status(BOM, bom.name, "Failed", "; ".join(errors))
        return {"action": "blocked", "errors": errors}
    frappe.db.set_value("BOM", erp.name, "is_active", 0)
    _set_status(BOM, bom.name, "Synced")
    return {"action": "update", "errors": []}


def sync_released_boms(names):
    """Sync several BOMs children-first (sub-assembly BOMs before parents)."""
    boms = [frappe.get_doc(BOM, n).as_dict() for n in names]
    return {n: sync_bom(n) for n in plan.sync_order(boms)}

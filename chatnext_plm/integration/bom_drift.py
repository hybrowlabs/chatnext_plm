# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

"""Compare the ERPNext BOMs PLM made with what the sync would write today."""

from functools import cache

import frappe

from chatnext_plm.integration.service import resolve_component, takes_whole_numbers
from chatnext_plm.logic import drift, sync
from chatnext_plm.logic.bom_types import key

BOM = "PLM BOM"
REVISION = "PLM Item Revision"


def find():
    """(PLM BOM name, what differs) for each synced, Released BOM that drifted."""
    precision = int(frappe.db.get_single_value("System Settings", "float_precision") or 3)
    tolerance = 0.5 * 10 ** -precision + 1e-9
    current = _current_erp_boms()
    # Many BOMs use the same parts and units: look each one up once per run.
    resolve, whole_number = cache(resolve_component), cache(takes_whole_numbers)
    for row in frappe.get_all(
            BOM, filters={"state": "Released", "sync_status": "Synced", "erpnext_bom": ["is", "set"]},
            fields=["name", "erpnext_bom"]):
        actual = _erp_bom(row.erpnext_bom)
        if not actual:
            yield row.name, "Linked BOM no longer exists"
            continue
        bom = frappe.get_doc(BOM, row.name)
        rev = frappe.get_doc(REVISION, bom.item_revision)
        expected = _expected(bom, rev, resolve, whole_number)
        if not expected:
            continue
        fields = drift.BOM_FIELDS
        # A later BOM takes over the flags; an adopted part may keep another default.
        if row.erpnext_bom in current:
            fields += ("is_active",) if rev.get("adopted") else drift.BOM_FLAGS
        diffs = drift.diff_bom(expected, actual, fields, tolerance)
        if diffs:
            yield row.name, drift.summarize(diffs)


def _erp_bom(name):
    header = frappe.db.get_value(
        "BOM", name, [*drift.BOM_FIELDS, *drift.BOM_FLAGS, "docstatus"], as_dict=True)
    if not header or header.docstatus != 1:
        return None
    header["items"] = frappe.get_all(
        "BOM Item", filters={"parent": name}, fields=["item_code", *drift.LINE_FIELDS])
    return header


def _expected(bom, rev, resolve, whole_number):
    """The sync's own payload, or None when the sync could not build one."""
    plans = [
        sync.plan_bom_sync(
            dict(bom.as_dict(), revision=rev.revision), resolve, rev.get("erpnext_item"),
            scrap_sync_mode=mode, whole_number=whole_number)
        for mode in _modes()]
    if plans[0]["action"] != "create":
        return None
    payload = dict(plans[0]["payload"], uom=rev.get("stock_uom"))
    # The scrap setting may have changed since the BOM was made.
    for line, other in zip(payload["items"], plans[1]["payload"]["items"]):
        line["qty_options"] = [line["qty"], other["qty"]]
    return payload


def _modes():
    mode = frappe.db.get_single_value("PLM Settings", "scrap_sync_mode") or sync.REFERENCE_ONLY
    return (mode, sync.ADJUST_QTY if mode == sync.REFERENCE_ONLY else sync.REFERENCE_ONLY)


def _current_erp_boms():
    """The latest ERPNext BOM PLM made for each item, BOM type and plant."""
    erp = frappe.get_all(
        "BOM", filters={"plm_bom": ["is", "set"], "docstatus": 1},
        fields=["name", "item", "plm_bom", "creation"])
    keys = {
        b.name: key(b)
        for b in frappe.get_all(
            BOM, filters={"name": ["in", [e.plm_bom for e in erp] or [""]]},
            fields=["name", "bom_type", "plant"])}
    latest = {}
    for row in sorted(erp, key=lambda e: str(e.creation)):
        latest[(row.item, keys.get(row.plm_bom))] = row.name
    return set(latest.values())

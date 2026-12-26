# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

"""Compare the ERPNext BOMs PLM made with what the sync would write today."""

from functools import cache

import frappe

from chatnext_plm.integration import parent_boms
from chatnext_plm.integration.service import resolve_component, takes_whole_numbers, unit_conversion
from chatnext_plm.logic import drift, sync
from chatnext_plm.logic.bom_types import key

BOM = "PLM BOM"
REVISION = "PLM Item Revision"


def find():
    """(PLM BOM name, what differs) for each synced, Released BOM that drifted.

    The caller may commit after each one, which ends the snapshot of the database that a
    transaction reads. So each BOM is read together with all that it is compared with.
    """
    lookups = Lookups()
    for name in frappe.get_all(
            BOM, filters={"state": "Released", "sync_status": "Synced", "erpnext_bom": ["is", "set"]},
            pluck="name"):
        row = frappe.db.get_value(BOM, name, ["state", "sync_status", "erpnext_bom"], as_dict=True)
        if not row or row.state != "Released" or row.sync_status != "Synced" or not row.erpnext_bom:
            continue  # it moved on since the run began
        # Not part of difference(): a retry asks before ERPNext's queued job has moved the BOMs above.
        above = drift.summarize(drift.replaced_still_used(parent_boms.replaced_in_use(row.erpnext_bom)))
        found = "; ".join(filter(None, [difference(name, row.erpnext_bom, lookups), above]))
        if found:
            yield name, found


class Lookups:
    """Many BOMs use the same parts and units: look each one up once per run."""

    def __init__(self):
        precision = int(frappe.db.get_single_value("System Settings", "float_precision") or 3)
        self.tolerance = 0.5 * 10 ** -precision + 1e-9
        self.resolve, self.whole_number = cache(resolve_component), cache(takes_whole_numbers)
        self.conversion = cache(unit_conversion)


def difference(name, erp_name, lookups=None):
    """How the ERPNext BOM differs from what the sync would write for a PLM BOM, or ""."""
    lookups = lookups or Lookups()
    actual = _erp_bom(erp_name)
    if not actual:
        return "Linked BOM no longer exists or is not submitted"
    bom = frappe.get_doc(BOM, name)
    rev = frappe.get_doc(REVISION, bom.item_revision)
    expected = _expected(bom, rev, lookups.resolve, lookups.whole_number)
    if not expected:
        return ""
    # An adopted part may keep another default.
    flags = ("is_active",) if rev.get("adopted") else drift.BOM_FLAGS
    diffs = drift.diff_bom(expected, actual, drift.BOM_FIELDS + flags, lookups.tolerance)
    if any(d["field"] in flags for d in diffs) and not _is_latest(erp_name):
        # A later BOM took over the flags.
        diffs = [d for d in diffs if d["field"] not in flags]
    # A BOM older than its PLM BOM was adopted, so its factor was somebody's choice.
    if str(actual["creation"]) >= str(bom.creation):
        diffs += drift.diff_conversions(actual["items"], lookups.conversion)
    return drift.summarize(diffs)


def _erp_bom(name):
    header = frappe.db.get_value(
        "BOM", name, [*drift.BOM_FIELDS, *drift.BOM_FLAGS, "docstatus", "creation"], as_dict=True)
    if not header or header.docstatus != 1:
        return None
    header["items"] = frappe.get_all(
        "BOM Item", filters={"parent": name}, fields=["item_code", "conversion_factor", *drift.LINE_FIELDS])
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


def _is_latest(name):
    """Whether PLM made no later ERPNext BOM of the same type and plant for the item."""
    erp = frappe.get_all(
        "BOM", filters={"plm_bom": ["is", "set"], "docstatus": 1,
                        "item": frappe.db.get_value("BOM", name, "item")},
        fields=["name", "plm_bom", "creation"])
    keys = {
        b.name: key(b)
        for b in frappe.get_all(
            BOM, filters={"name": ["in", [e.plm_bom for e in erp] or [""]]},
            fields=["name", "bom_type", "plant"])}
    latest = {}
    for row in sorted(erp, key=lambda e: str(e.creation)):
        latest[keys.get(row.plm_bom)] = row.name
    return name in latest.values()

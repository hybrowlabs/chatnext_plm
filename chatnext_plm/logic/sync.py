# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Framework-free planning for the PLM -> ERPNext release sync.

The functions here take plain dicts and return *plans* (what to create or
change, or which blockers stop it). The Frappe-side service in
``chatnext_plm.integration`` applies the plan. Keeping the decisions here
makes the sync idempotent and testable without a site (docs/03 sections 3, 4).
"""

import math

from chatnext_plm.logic.bom_types import takes_default
from chatnext_plm.logic.bom import BOMCycleError, is_item
from chatnext_plm.logic.numbers import quantity

SYNC_STATUSES = ("Not Synced", "Queued", "Synced", "Failed")

#: Item fields a released revision may update in place.
UPDATABLE_ITEM_FIELDS = ("item_name", "description", "item_group")
#: Written only if the revision has a mass.
WEIGHT_FIELDS = ("weight_per_unit", "weight_uom")
#: Custom fields written on the Item (read-only in the ERPNext form).
ITEM_PLM_FIELDS = ("plm_item_revision", "plm_revision_label", "plm_lifecycle_state")
#: Custom fields written on the BOM.
BOM_PLM_FIELDS = ("plm_bom", "plm_revision_label")
#: Item fields a user may not edit directly on a PLM-managed Item.
PLM_CONTROLLED_ITEM_FIELDS = ITEM_PLM_FIELDS + UPDATABLE_ITEM_FIELDS + ("stock_uom", "disabled")


def item_values_from_revision(rev, disabled=0):
    """Item field values derived from a PLM Item Revision dict."""
    # A revision without a mass says nothing about the Item's weight.
    weight = {"weight_per_unit": rev["mass_kg"], "weight_uom": "Kg"} if rev.get("mass_kg") else {}
    return {
        **weight,
        "item_code": rev["part_number"],
        "item_name": rev.get("title") or rev["part_number"],
        "description": rev.get("description") or rev.get("title") or rev["part_number"],
        "item_group": rev.get("item_group"),
        "stock_uom": rev.get("stock_uom"),
        "disabled": 1 if disabled else 0,
        "plm_item_revision": rev["name"],
        "plm_revision_label": rev.get("revision"),
        "plm_lifecycle_state": rev.get("state"),
    }


def plan_item_sync(rev, item=None):
    """Plan the sync of a Released revision to its ERPNext Item.

    Returns ``{"action": "create"|"update"|"noop"|"blocked", "values": {...},
    "errors": [...]}``. ``values`` holds only fields that need writing, so
    running the plan twice yields ``noop`` the second time.
    """
    if rev.get("state") != "Released":
        return {"action": "blocked", "values": {}, "errors": ["Only a Released revision can be synced."]}
    wanted = item_values_from_revision(rev)
    if item is None:
        missing = [f for f in ("item_group", "stock_uom") if not wanted.get(f)]
        if missing:
            return {"action": "blocked", "values": {}, "errors": ["Missing field(s): " + ", ".join(missing)]}
        return {"action": "create", "values": wanted, "errors": []}

    errors = []
    if item.get("stock_uom") and wanted["stock_uom"] != item["stock_uom"]:
        errors.append("Stock UOM cannot change after the Item exists (%s -> %s); "
                      "create a new part number." % (item["stock_uom"], wanted["stock_uom"]))
    if errors:
        return {"action": "blocked", "values": {}, "errors": errors}

    fields = UPDATABLE_ITEM_FIELDS + ITEM_PLM_FIELDS + ("disabled",)
    fields += tuple(f for f in WEIGHT_FIELDS if f in wanted)
    changes = {f: wanted[f] for f in fields if item.get(f) != wanted[f]}
    return {"action": "update" if changes else "noop", "values": changes, "errors": []}


#: Quantities ERPNext keeps on Bin for open orders. It refuses a disabled Item when they are fulfilled.
OPEN_ORDER_QTY = {
    "ordered_qty": "on order from suppliers",
    "reserved_qty": "to deliver on Sales Orders",
    "reserved_qty_for_production": "needed by Work Orders",
    "reserved_qty_for_sub_contract": "to send to subcontractors",
}


def plan_item_obsolete(item, newer_released_exists, open_work_orders=0, stock_qty=0.0, open_qty=None,
                       used_by=""):
    """Plan the effect of obsoleting a revision on its Item (docs/03 section 3).

    ``open_qty`` has the ``OPEN_ORDER_QTY`` fields, added up over all warehouses.
    ``used_by`` lists the BOMs that have the Item as a component.
    """
    if newer_released_exists:
        return {"action": "noop", "values": {}, "blockers": []}
    blockers = []
    if open_work_orders:
        blockers.append("%d open Work Order(s) use this item" % open_work_orders)
    if stock_qty and stock_qty > 0:
        blockers.append("%s unit(s) on hand" % quantity(stock_qty))
    for field, what in OPEN_ORDER_QTY.items():
        qty = (open_qty or {}).get(field) or 0
        if qty > 0:
            blockers.append("%s unit(s) %s" % (quantity(qty), what))
    if used_by:
        blockers.append("These BOMs use it: %s. Release new BOMs without it for those parts, "
                        "or cancel the BOMs in ERPNext" % used_by)
    if blockers:
        return {"action": "blocked", "values": {}, "blockers": blockers}
    if item.get("disabled"):
        return {"action": "noop", "values": {}, "blockers": []}
    return {"action": "update", "values": {"disabled": 1, "plm_lifecycle_state": "Obsolete"}, "blockers": []}


REFERENCE_ONLY, ADJUST_QTY = "Reference Only", "Adjust Qty"


def plan_bom_sync(plm_bom, resolve_item, parent_item, existing_bom=None, previous_bom=None,
                  previous_has_open_work_orders=False, scrap_sync_mode=REFERENCE_ONLY, whole_number=lambda uom, item_code: False,
                  conversion=None, has_bom=lambda item_code: False):
    """Plan the ERPNext BOM created for a Released PLM BOM.

    ``resolve_item(component, component_type)`` returns an Item code or ``None``. If a BOM is
    already linked (``existing_bom``) the plan is ``noop`` so retries are safe.
    Only a Manufacturing BOM becomes the default. ``previous_bom`` is the BOM of the
    same type that this one replaces. The previous PLM-created BOM is deactivated unless open orders use it,
    in which case only its default flag moves (docs/03 section 4).
    Lines follow ``sequence``; with ``scrap_sync_mode`` "Adjust Qty" the quantity includes
    scrap, rounded up where ``whole_number(uom, item_code)`` says the unit takes no fractions.
    ``conversion(uom, item_code)`` returns the factor to the Item's stock unit, or ``None``, and
    that stock unit. A line without a factor blocks the sync, because ERPNext would take 1.
    ``has_bom(item_code)`` says whether ERPNext gives the line a BOM. Without one, ERPNext would
    leave a phantom out of the materials, so the line then keeps only the PLM mark.
    """
    if plm_bom.get("state") != "Released":
        return {"action": "blocked", "payload": None, "previous": None,
                "errors": ["Only a Released BOM can be synced."]}
    if existing_bom:
        return {"action": "noop", "payload": None, "previous": None, "errors": []}
    if not parent_item:
        return {"action": "blocked", "payload": None, "previous": None,
                "errors": ["Parent item has not been synced."]}

    unresolved, unconverted, items = [], [], []
    # Unnumbered lines keep their order after the numbered ones.
    ordered = sorted(plm_bom.get("lines") or [],
                     key=lambda l: (not l.get("sequence"), l.get("sequence") or 0))
    for i, line in enumerate(ordered, 1):
        code = resolve_item(line["component"], line.get("component_type"))
        if not code:
            unresolved.append(line["component"])
            continue
        qty = float(line.get("qty", 1) or 0)
        scrap = float(line.get("scrap_percent", 0) or 0)
        if scrap_sync_mode == ADJUST_QTY:
            adjusted = round(qty * (1 + scrap / 100.0), 9)
            if qty.is_integer() and whole_number(line.get("uom"), code):
                adjusted = float(math.ceil(adjusted))
            qty = adjusted
        items.append({"item_code": code, "qty": qty, "uom": line.get("uom"), "idx": i,
                      "plm_scrap_percent": scrap,
                      "plm_reference_designator": line.get("reference_designator"),
                      "plm_is_phantom": 1 if line.get("is_phantom") else 0,
                      "plm_find_number": line.get("find_number"),
                      "plm_notes": line.get("notes"),
                      "plm_bom_line_id": line.get("bom_line_id")})
        if line.get("is_phantom") and has_bom(code):
            items[-1].update(is_phantom_item=1, do_not_explode=0)  # ERPNext then plans its components instead
        if conversion and line.get("uom"):
            factor, stock_uom = conversion(line["uom"], code)
            if factor:
                items[-1]["conversion_factor"] = factor
            else:
                unconverted.append("%s from %s to %s" % (code, line["uom"], stock_uom))
    if unresolved:
        return {"action": "blocked", "payload": None, "previous": None,
                "errors": ["Unresolved component(s): " + ", ".join(sorted(set(unresolved)))]}
    if unconverted:
        return {"action": "blocked", "payload": None, "previous": None,
                "errors": ["ERPNext has no unit conversion for %s. Add it to the Item, then retry."
                           % ", ".join(sorted(set(unconverted)))]}
    if not items:
        return {"action": "blocked", "payload": None, "previous": None,
                "errors": ["BOM has no lines."]}
    payload = {
        "item": parent_item, "quantity": float(plm_bom.get("quantity", 1) or 1),
        "is_active": 1, "is_default": int(takes_default(plm_bom)),
        "items": items,
        "plm_bom": plm_bom["name"], "plm_revision_label": plm_bom.get("revision"),
    }
    previous = None
    if previous_bom and previous_bom != existing_bom:
        previous = ({"name": previous_bom, "is_default": 0} if previous_has_open_work_orders
                    else {"name": previous_bom, "is_default": 0, "is_active": 0})
    return {"action": "create", "payload": payload, "previous": previous, "errors": []}


def sync_order(boms):
    """Order PLM BOM names so sub-assembly BOMs come before their parents.

    ``boms`` is a list of dicts with ``name``, ``item_revision`` and ``lines``
    (each with ``component`` = item revision name). Components without a BOM in
    the list are ignored, and so are lines that name an ERPNext Item.
    Raises ``BOMCycleError`` on a loop.
    """
    parts = {b["name"]: {l["component"] for l in b.get("lines") or [] if not is_item(l)} for b in boms}
    by_rev = {b["item_revision"]: b["name"] for b in boms}
    deps = {b["name"]: sorted({by_rev[part] for part in parts[b["name"]]
                               if part in by_rev and by_rev[part] != b["name"]})
            for b in boms}
    for b in boms:
        if b["item_revision"] in parts[b["name"]]:
            raise BOMCycleError([b["item_revision"], b["item_revision"]])
    order, state = [], {}

    def visit(name, trail):
        if state.get(name) == 2:
            return
        if state.get(name) == 1:
            raise BOMCycleError(trail[trail.index(name):] + [name])
        state[name] = 1
        for d in deps[name]:
            visit(d, trail + [name])
        state[name] = 2
        order.append(name)

    for name in sorted(deps):
        visit(name, [])
    return order


def next_sync_status(current, event):
    """State machine for ``sync_status``. Events: queue, success, failure, reset."""
    table = {
        ("Not Synced", "queue"): "Queued", ("Failed", "queue"): "Queued",
        ("Synced", "queue"): "Queued", ("Queued", "queue"): "Queued",
        ("Queued", "success"): "Synced", ("Queued", "failure"): "Failed",
        ("Synced", "reset"): "Not Synced", ("Failed", "reset"): "Not Synced",
    }
    try:
        return table[(current or "Not Synced", event)]
    except KeyError:
        raise ValueError("Invalid sync transition: %s on %s" % (current, event)) from None


def guard_item_edit(changed_fields, plm_managed, from_sync=False):
    """Error messages for a direct edit of a PLM-managed Item."""
    if not plm_managed or from_sync:
        return []
    bad = sorted(set(changed_fields) & set(PLM_CONTROLLED_ITEM_FIELDS))
    return ["%s is controlled by PLM; change it through an ECO." % f for f in bad]


def guard_item_delete(plm_managed):
    return ["This Item is linked to a PLM revision and cannot be deleted."] if plm_managed else []


def guard_item_rename(part_number, new_code):
    """PLM names the Item after the part, so only that code is right. ``part_number`` is empty without PLM."""
    if not part_number or new_code == part_number:
        return []
    return ["This Item is linked to a PLM revision and cannot be renamed or merged."]


def bom_cancel_effect(plm_bom_name):
    """What to do on the PLM side when a PLM-managed ERPNext BOM is cancelled."""
    if not plm_bom_name:
        return None
    return {"plm_bom": plm_bom_name, "sync_status": "Failed",
            "sync_error": "ERPNext BOM was cancelled outside PLM (drift)."}


def state_change_action(before, after):
    """Sync action for a lifecycle state change: ``sync``, ``obsolete`` or ``None``."""
    if before == after:
        return None
    if after == "Released":
        return "sync"
    if after == "Obsolete" and before == "Released":
        return "obsolete"
    return None


def release_jobs(affected_rows):
    """Jobs for a released ECO from its affected-item rows (dicts).

    Returns ``{"items": [...], "boms": [...], "obsolete": [...]}`` with
    de-duplicated names in a stable order: new revisions are synced before
    their BOMs, and replaced revisions are obsoleted last. A ``bom_from`` with no
    ``bom_to`` is synced too, which retires its ERPNext BOM.
    """
    out = {"items": [], "boms": [], "obsolete": []}

    def add(key, name):
        if name and name not in out[key]:
            out[key].append(name)

    for row in affected_rows:
        add("items", row.get("item_revision_to"))
        add("boms", row.get("bom_to"))
        if not row.get("bom_to"):
            add("boms", row.get("bom_from"))  # retired with no replacement to take over its default
    for row in affected_rows:
        old = row.get("item_revision_from")
        if old and old not in out["items"]:
            add("obsolete", old)
    return out

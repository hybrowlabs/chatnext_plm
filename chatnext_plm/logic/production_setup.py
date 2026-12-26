# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Production settings of an ERPNext BOM that PLM does not hold.

A new ERPNext BOM starts as a copy of the one it replaces, so that operations, inspection and
the like stay. What PLM holds, and what ERPNext works out again, does not come from the copy.
"""

#: Child tables that PLM has no part in. ERPNext before version 16 has ``scrap_items``.
TABLES = ("operations", "secondary_items", "scrap_items")
#: ERPNext may refuse these, for example a disabled routing. The operations do not need them.
OPTIONAL = ("routing", "secondary_items", "scrap_items")
#: Settings of a line that PLM does not hold; they follow the Item.
LINE_FIELDS = ("operation", "source_warehouse", "allow_alternative_item", "include_item_in_manufacturing",
               "sourced_by_supplier", "do_not_explode")
#: ERPNext reads these from the Item, which the new revision may have changed.
_FROM_ITEM = ("item_name", "description", "image", "uom")
_WEBSITE = ("show_in_website", "route", "website_image", "thumbnail", "web_long_description")
#: The rest of the payload decides these, or ERPNext does.
_OWN = ("name", "owner", "creation", "modified", "modified_by", "docstatus", "idx", "amended_from",
        "company", "currency", "conversion_rate", "items", "exploded_items")
_CHILD = ("name", "owner", "creation", "modified", "modified_by", "docstatus", "parent", "parentfield",
          "parenttype", "doctype")
#: Amounts and quantities for one BOM quantity.
_PER_BOM = {"secondary_items": ("qty", "stock_qty", "cost"), "scrap_items": ("stock_qty",)}


def problem(source):
    """Why the settings of this BOM cannot be taken over, or None."""
    if source.get("track_semi_finished_goods"):
        return "Its operations make semi-finished goods, so its lines belong to single operations."
    return None


def carry(payload, source, per_batch=lambda operation: False):
    """The payload of a new ERPNext BOM with the production settings of the ``source`` BOM.

    ``per_batch(operation)`` tells that the time of an operation is for a batch, not for the
    quantity of the BOM.
    """
    ratio = payload["quantity"] / float(source.get("quantity") or 1)
    kept = {field: value for field, value in source.items()
            if value is not None and not isinstance(value, list) and not field.startswith("_")
            and field not in _OWN + _FROM_ITEM + _WEBSITE}
    if kept.get("operating_cost_per_bom_quantity"):
        kept["operating_cost_per_bom_quantity"] *= ratio
    for table in TABLES:
        if source.get(table):
            kept[table] = [_row(table, row, ratio, per_batch) for row in source[table]]
    return dict(kept, **dict(payload, items=_lines(payload["items"], source.get("items") or [])))


def without_optional(payload):
    return {field: value for field, value in payload.items() if field not in OPTIONAL}


def _row(table, row, ratio, per_batch):
    kept = {field: value for field, value in row.items()
            if value is not None and not field.startswith("_") and field not in _CHILD}
    scaled = _PER_BOM.get(table, ())
    if table == "operations" and not (row.get("fixed_time") or row.get("set_cost_based_on_bom_qty")
                                      or per_batch(row.get("operation"))):
        scaled = ("time_in_mins",)
    for field in scaled:
        if kept.get(field):
            kept[field] *= ratio
    return kept


def _lines(lines, old_lines):
    """Each new line with the settings of the old line of its Item, in order if there are more."""
    old = {}
    for line in old_lines:
        old.setdefault(line["item_code"], []).append(line)
    merged = []
    for line in lines:
        same = old.get(line["item_code"]) or [{}]
        settings = same.pop(0) if len(same) > 1 else same[0]
        merged.append(dict({field: settings[field] for field in LINE_FIELDS if settings.get(field) is not None},
                           **line))
    return merged

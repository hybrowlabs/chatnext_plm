# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Synthetic ERPNext Items and BOMs, to test and time adoption on a local site.

    bench --site <site> execute chatnext_plm.demo.catalogue.make --kwargs "{'items': 5000, 'boms': 500}"
    bench --site <site> execute chatnext_plm.demo.catalogue.make_variants
"""

import frappe

GROUP = "PLM Test Catalogue"
TEMPLATE_GROUP = "PLM Test Templates"
ATTRIBUTE = "PLM Test Colour"
COLOURS = {"Red": "RED", "Blue": "BLU", "Green": "GRN"}
LINES = 5
BATCH = 200
# make_variants adds five Items and three BOMs to these: 500 Items and 50 BOMs in all.
FIRST_HOUR = {"items": 495, "boms": 47}


def item_code(number):
    return "CAT-%05d" % number


def bom_rows(items, boms):
    """[(parent, components)]: the first ``boms`` Items are made from Items after them, so no loops."""
    if items < boms + LINES:
        raise ValueError("Needs at least %d Items for %d BOMs" % (boms + LINES, boms))
    bought = items - boms
    return [(item_code(n), [item_code(boms + (n * LINES + line) % bought) for line in range(LINES)])
            for n in range(boms)]


def make(items=5000, boms=500):
    """Create what is missing. For a test site only: nothing removes these records."""
    rows = bom_rows(items, boms)
    _make_group(GROUP)
    for number in range(items):
        _make_item(item_code(number), "Catalogue item %d" % number)
        _commit_batch(number)
    for number, (parent, components) in enumerate(rows):
        _make_bom(parent, components)
        _commit_batch(number)


def make_variants():
    """One template and a variant with a BOM for each colour. The template has a group of its own."""
    _make_group(GROUP)
    _make_group(TEMPLATE_GROUP)
    if not frappe.db.exists("Item Attribute", ATTRIBUTE):
        _insert({"doctype": "Item Attribute", "attribute_name": ATTRIBUTE, "item_attribute_values": [
            {"attribute_value": colour, "abbr": abbr} for colour, abbr in COLOURS.items()]})
    _make_item("CAT-SCREW", "Catalogue screw")
    _make_item("CAT-T", "Catalogue template", item_group=TEMPLATE_GROUP, has_variants=1,
               attributes=[{"attribute": ATTRIBUTE}])
    for colour, abbr in COLOURS.items():
        code = "CAT-T-" + abbr
        _make_item(code, "Catalogue template " + colour, variant_of="CAT-T",
                   attributes=[{"attribute": ATTRIBUTE, "attribute_value": colour}])
        _make_bom(code, ["CAT-SCREW"])
    frappe.db.commit()  # gate: ok - a shell command


def make_first_hour():
    """The company that scripts/first_hour_site.sh starts with. The app need not be installed."""
    make(**FIRST_HOUR)
    make_variants()
    print("%d Items, %d BOMs" % (frappe.db.count("Item"), frappe.db.count("BOM", {"docstatus": 1})))


def _make_group(name):
    if not frappe.db.exists("Item Group", name):
        root = frappe.get_all("Item Group", filters={"is_group": 1}, order_by="lft", pluck="name", limit=1)[0]
        _insert({"doctype": "Item Group", "item_group_name": name, "parent_item_group": root})


def _make_item(code, name, **values):
    if not frappe.db.exists("Item", code):
        _insert(dict({"doctype": "Item", "item_code": code, "item_name": name, "item_group": GROUP,
                      "stock_uom": "Nos", "is_stock_item": 1}, **values))


def _make_bom(parent, components):
    if not frappe.db.exists("BOM", {"item": parent, "docstatus": 1}):
        company = frappe.get_all("Company", pluck="name", limit=1)[0]
        _insert({"doctype": "BOM", "item": parent, "company": company, "quantity": 1,
                 "items": [{"item_code": code, "qty": 1, "uom": "Nos"} for code in components]}).submit()


def _insert(values):
    return frappe.get_doc(values).insert(ignore_permissions=True)


def _commit_batch(number):
    if number % BATCH == BATCH - 1:
        frappe.db.commit()  # gate: ok - a shell command that may create thousands of records

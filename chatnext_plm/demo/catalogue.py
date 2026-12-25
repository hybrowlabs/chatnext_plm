# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Synthetic ERPNext Items and BOMs, to test and time adoption on a local site.

    bench --site <site> execute chatnext_plm.demo.catalogue.make --kwargs "{'items': 5000, 'boms': 500}"
"""

import frappe

GROUP = "PLM Test Catalogue"
LINES = 5
BATCH = 200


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
    company = frappe.get_all("Company", pluck="name", limit=1)[0]
    if not frappe.db.exists("Item Group", GROUP):
        root = frappe.get_all("Item Group", filters={"is_group": 1}, order_by="lft", pluck="name", limit=1)[0]
        _insert({"doctype": "Item Group", "item_group_name": GROUP, "parent_item_group": root})
    for number in range(items):
        code = item_code(number)
        if not frappe.db.exists("Item", code):
            _insert({"doctype": "Item", "item_code": code, "item_name": "Catalogue item %d" % number,
                     "item_group": GROUP, "stock_uom": "Nos", "is_stock_item": 1})
        _commit_batch(number)
    for number, (parent, components) in enumerate(rows):
        if not frappe.db.exists("BOM", {"item": parent, "docstatus": 1}):
            _insert({"doctype": "BOM", "item": parent, "company": company, "quantity": 1,
                     "items": [{"item_code": code, "qty": 1, "uom": "Nos"} for code in components]}).submit()
        _commit_batch(number)


def _insert(values):
    return frappe.get_doc(values).insert(ignore_permissions=True)


def _commit_batch(number):
    if number % BATCH == BATCH - 1:
        frappe.db.commit()  # gate: ok - a shell command that may create thousands of records

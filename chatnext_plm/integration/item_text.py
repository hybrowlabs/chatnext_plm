# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""The description of an Item as ERPNext stores it.

With "Convert Item description to clean HTML in transactions" in Stock Settings, on by default,
ERPNext rewrites the description on each save. Compared with the text in PLM it would always differ.
"""

import frappe


def as_stored(description, item_name):
    # ERPNext leaves a description alone that only repeats the name.
    if not description or description == item_name:
        return description
    if not frappe.db.get_single_value("Stock Settings", "clean_description_html"):
        return description
    from frappe.utils.html_utils import clean_html

    return clean_html(description)

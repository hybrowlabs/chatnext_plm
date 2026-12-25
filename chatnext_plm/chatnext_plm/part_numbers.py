# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""The part number series, and whether a number is free."""

import frappe

DEFAULT_SERIES = "PN-.#####"  # when PLM Settings has none
PREVIEW_TRIES = 100


def series_in_use():
    return frappe.db.get_single_value("PLM Settings", "part_number_series") or DEFAULT_SERIES


def is_used(number):
    """Whether a part or an ERPNext Item already has this number."""
    return bool(frappe.db.exists("PLM Item Revision", {"part_number": number})
                or frappe.db.exists("Item", number))


def preview(series=None):
    """The number a new part would get, without taking it. None when the next hundred are all used."""
    from frappe.model.naming import NamingSeries, parse_naming_series

    from chatnext_plm.chatnext_plm.doctype.plm_settings.plm_settings import check_part_number_series

    series = check_part_number_series(series) or series_in_use()
    last = NamingSeries(series).get_current_value()
    for count in range(last + 1, last + 1 + PREVIEW_TRIES):
        number = parse_naming_series(
            series, number_generator=lambda _prefix, digits, count=count: str(count).zfill(digits))
        if not is_used(number):
            return number
    return None

# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

import frappe
from frappe import _
from frappe.utils.nestedset import NestedSet

from chatnext_plm.logic import part_class as logic


class PLMPartClass(NestedSet):
    """A node of the part class tree, with the attributes its parts fill in."""

    nsm_parent_field = "parent_plm_part_class"

    def validate(self):
        errors = logic.schema_errors([row.as_dict() for row in self.attributes])
        if errors:
            frappe.throw("<br>".join(_(message).format(frappe.utils.escape_html(name))
                                     for message, name in errors))

# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""One PLM Supplier Share per supplier and part."""

import frappe

SHARE = "PLM Supplier Share"


def delete_repeats(key, filters=None):
    """Of the shares with the same key, keep the acknowledged one, else the oldest."""
    seen = set()
    shares = frappe.get_all(SHARE, filters=filters or {},
                            fields=["name", "user", "item_revision", "acknowledged", "creation"])
    for share in sorted(shares, key=lambda share: (not share.acknowledged, share.creation)):
        if key(share) in seen:
            frappe.delete_doc(SHARE, share.name, force=True, ignore_permissions=True)
        seen.add(key(share))


def before_user_rename(doc, method=None, old=None, new=None, merge=False):
    """A merge moves the shares of one user to the other, who may already have the same part."""
    if merge:
        delete_repeats(lambda share: share.item_revision, {"user": ["in", [old, new]]})

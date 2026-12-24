# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

"""BOM types. A revision holds at most one BOM of each; Manufacturing is what gets built."""

MANUFACTURING = "Manufacturing"
CODES = {MANUFACTURING: "MFG", "Engineering": "ENG"}


def kind(bom_type):
    """The type of a BOM; records from before types existed are Manufacturing."""
    return bom_type or MANUFACTURING


def is_manufacturing(bom_type):
    return kind(bom_type) == MANUFACTURING


def bom_name(item_revision, bom_type):
    return "BOM-%s-%s" % (item_revision, CODES[kind(bom_type)])


def preferred(boms):
    """The BOM standing for its revision where one is needed: Manufacturing if there is
    one. A Cancelled BOM only stands for it when there is nothing else."""
    boms = list(boms)
    boms = [b for b in boms if b.get("state") != "Cancelled"] or boms
    return next((b for b in boms if is_manufacturing(b.get("bom_type"))), boms[0] if boms else None)

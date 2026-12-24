# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

"""BOM types and plants. A revision holds at most one BOM of each type and plant, a blank
plant standing for all of them. The Manufacturing BOM without a plant is what gets built."""

MANUFACTURING = "Manufacturing"
CODES = {MANUFACTURING: "MBOM", "Engineering": "EBOM", "Service": "SBOM", "Software": "SWBOM",
         "Process": "PBOM"}


def kind(bom_type):
    """The type of a BOM; records from before types existed are Manufacturing."""
    return bom_type or MANUFACTURING


def is_manufacturing(bom_type):
    return kind(bom_type) == MANUFACTURING


def key(bom):
    """What a revision has at most one BOM of, and what a newer BOM replaces."""
    return kind(bom.get("bom_type")), bom.get("plant") or ""


def takes_default(bom):
    """ERPNext has one default BOM per Item, so only a Manufacturing BOM for all plants."""
    return is_manufacturing(bom.get("bom_type")) and not bom.get("plant")


def bom_name(item_revision, bom_type, plant=None):
    name = "BOM-%s-%s" % (item_revision, CODES[kind(bom_type)])
    return "%s-%s" % (name, plant) if plant else name


def preferred(boms):
    """The BOM standing for its revision where one is needed: Manufacturing before other
    types, then all plants before one. A Cancelled BOM only stands for it when there is
    nothing else."""
    boms = list(boms)
    boms = [b for b in boms if b.get("state") != "Cancelled"] or boms
    return min(boms, default=None,
               key=lambda b: (not is_manufacturing(b.get("bom_type")), bool(b.get("plant"))))

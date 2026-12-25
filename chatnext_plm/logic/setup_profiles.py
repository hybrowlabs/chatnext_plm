# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""The change types a new site can start with, as data. Nothing here imports frappe."""

DESIGN, DOCUMENT, QUALITY = "Design Change", "Document Only", "Quality"
NEEDS_IMPACT = (DESIGN, QUALITY)

# Each role approves every change type of its profile, in any order.
PROFILES = {
    "small_team": {
        "title": "Small team",
        "description": "One change type. A PLM Manager approves it.",
        "eco_types": (DESIGN,), "approver_roles": ("PLM Manager",)},
    "standard": {
        "title": "Standard",
        "description": "Separate types for design and document changes. A PLM Approver approves them.",
        "eco_types": (DESIGN, DOCUMENT), "approver_roles": ("PLM Approver",)},
    "regulated": {
        "title": "Regulated",
        "description": "Adds quality changes. A PLM Approver and a PLM Quality Manager both approve every change.",
        "eco_types": (DESIGN, DOCUMENT, QUALITY),
        "approver_roles": ("PLM Approver", "PLM Quality Manager")},
}


def eco_types(key):
    """The PLM ECO Type records of a profile. None releases on its own."""
    profile = PROFILES[key]
    return [{"type_name": name,
             "requires_impact_analysis": int(name in NEEDS_IMPACT),
             "auto_release": 0,
             "approver_roles": [{"role": role} for role in profile["approver_roles"]]}
            for name in profile["eco_types"]]


def is_applied(key, roles_by_type):
    """Whether the site has every type of the profile, with the approvers the profile gives it."""
    profile = PROFILES[key]
    return all(roles_by_type.get(name) == set(profile["approver_roles"]) for name in profile["eco_types"])

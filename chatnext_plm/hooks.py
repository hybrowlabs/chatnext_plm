# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

app_name = "chatnext_plm"
app_title = "Chatnext PLM"
app_publisher = "Hybrowlabs"
app_description = "Product lifecycle management for ERPNext: item and BOM revisions, engineering changes, controlled documents"
app_email = "plm@example.com"
app_license = "AGPLv3"
required_apps = ["erpnext"]

# Fixtures are filtered by the owning module/app so exports stay reproducible.
# Keep literal (tests parse this file); tests/test_roles_permissions.py checks it
# against permissions_matrix.ROLES.
fixtures = [
    {
        "dt": "Role",
        "filters": [
            [
                "name",
                "in",
                [
        "PLM Engineer",
        "PLM Approver",
        "PLM Manager",
        "PLM Sync",
        "PLM Viewer",
        "PLM Planner",
        "PLM Quality Manager",
        "PLM Supplier",
        "PLM Document Controller",
        "PLM Administrator",
                ],
            ]
        ],
    },
    {"dt": "Workflow State", "filters": [["name", "in", ["Draft", "Submitted", "In Approval", "Approved", "Released", "Rejected", "Cancelled"]]]},
    {"dt": "Workflow Action Master", "filters": [["name", "in", ["Submit for Approval", "Cancel", "Approve", "Reject", "Release", "Reopen"]]]},
    {"dt": "Workflow", "filters": [["name", "in", ["PLM ECO Workflow"]]]},
]

# doc_events, scheduler_events, role_home_page and permission hooks are added
# by the feature modules that need them; keep this file declarative.
doc_events = {
	"PLM ECO": {"on_update": "chatnext_plm.chatnext_plm.notifications.on_eco_update"},
}
scheduler_events = {
	"daily": ["chatnext_plm.chatnext_plm.notifications.remind_aging_approvals"],
}
role_home_page = {}

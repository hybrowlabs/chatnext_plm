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
    {
        "dt": "Custom Field",
        "filters": [["module", "=", "Chatnext PLM"], ["fieldname", "like", "plm\\_%"]],
    },
    {"dt": "Workflow State", "filters": [["name", "in", ["Draft", "Submitted", "In Approval", "Approved", "Released", "Rejected", "Cancelled"]]]},
    {"dt": "Workflow Action Master", "filters": [["name", "in", ["Submit for Approval", "Cancel", "Approve", "Reject", "Release", "Reopen"]]]},
    {"dt": "Workflow", "filters": [["name", "in", ["PLM ECO Workflow"]]]},
]

after_install = "chatnext_plm.install.after_install"
before_uninstall = "chatnext_plm.install.before_uninstall"

# doc_events, scheduler_events, role_home_page and permission hooks are added
# by the feature modules that need them; keep this file declarative.
doc_events = {
    "Item": {
        "validate": "chatnext_plm.integration.guards.item_validate",
        "on_trash": "chatnext_plm.integration.guards.item_on_trash",
    },
    "BOM": {"on_cancel": "chatnext_plm.integration.guards.bom_on_cancel"},
    "PLM ECO": {"on_update": "chatnext_plm.chatnext_plm.notifications.on_eco_update"},
}
scheduler_events = {
    "hourly": ["chatnext_plm.sync_jobs.retry_due_syncs"],
    "daily": [
        "chatnext_plm.chatnext_plm.notifications.remind_aging_approvals",
        "chatnext_plm.sync_jobs.daily_drift_check",
    ],
}
# {doctype: dotted path}; each handler(name) performs the ERPNext sync, raises on failure.
plm_sync_handlers = {}
role_home_page = {}

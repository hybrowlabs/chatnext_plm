# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

app_name = "chatnext_plm"
app_title = "Chatnext PLM"
app_publisher = "Hybrowlabs"
app_description = "Product lifecycle management for ERPNext: item and BOM revisions, engineering changes, controlled documents"
app_email = "plm@example.com"
app_license = "AGPLv3"
required_apps = ["erpnext"]

# Log rows outlive the records they name, and do not block deleting them.
ignore_links_on_delete = ["PLM Document Download Log", "PLM Sync Log"]

# No "route": the desk then opens the first page of the app that the user may see.
add_to_apps_screen = [
    {
        "name": "chatnext_plm",
        "logo": "/assets/chatnext_plm/images/chatnext-plm-logo.svg",
        "title": "Chatnext PLM",
        "has_permission": "chatnext_plm.api.common.has_desk_app_permission",
    },
]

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
    {"dt": "Workflow State", "filters": [["name", "in", ["Draft", "Submitted", "In Approval", "Approved", "Released", "Rejected", "Cancelled", "In Review", "Obsolete"]]]},
    {"dt": "Workflow Action Master", "filters": [["name", "in", ["Submit for Approval", "Cancel", "Approve", "Reject", "Release", "Reopen", "Submit for Review", "Return to Draft", "Obsolete"]]]},
    {"dt": "Workflow", "filters": [["name", "in", ["PLM ECO Workflow", "PLM Item Revision Workflow", "PLM ECR Workflow"]]]},
]

app_include_js = [
    "/assets/chatnext_plm/js/cad_viewer.js",
    "/assets/chatnext_plm/js/form_sections.js",
]
extend_bootinfo = "chatnext_plm.extensions.extend_bootinfo"
doctype_js = {
    "PLM Item Revision": "public/js/sync_status.js",
    "PLM BOM": "public/js/sync_status.js",
}

after_install = ["chatnext_plm.install.after_install", "chatnext_plm.cad.install.fill_settings"]
before_uninstall = ["chatnext_plm.install.before_uninstall", "chatnext_plm.cad.sign_in.stop"]

# doc_events, scheduler_events, role_home_page and permission hooks are added
# by the feature modules that need them; keep this file declarative.
doc_events = {
    "Item": {
        "before_validate": "chatnext_plm.integration.variant_items.before_validate",
        "on_update": "chatnext_plm.integration.variant_items.on_update",
        "validate": "chatnext_plm.integration.guards.item_validate",
        "on_trash": "chatnext_plm.integration.guards.item_on_trash",
        "before_rename": "chatnext_plm.integration.guards.item_before_rename",
    },
    "BOM": {
        # Only a Manufacturing PLM BOM may be the default; ERPNext also picks one by itself.
        "before_validate": [
            "chatnext_plm.integration.guards.bom_forget_other_item",
            "chatnext_plm.integration.guards.bom_refuse_default",
        ],
        # An update after submit ("Set as default") does not run before_validate.
        "before_update_after_submit": "chatnext_plm.integration.guards.bom_refuse_default",
        "on_submit": [
            "chatnext_plm.integration.guards.bom_drop_default",
            "chatnext_plm.integration.guards.bom_take_over",
        ],
        "on_update_after_submit": "chatnext_plm.integration.guards.bom_drop_default",
        "on_cancel": [
            "chatnext_plm.integration.guards.bom_on_cancel",
            "chatnext_plm.integration.guards.bom_drop_default",
        ],
    },
    "Version": {"before_insert": "chatnext_plm.integration.guards.version_before_insert"},
    "Work Order": {"before_validate": "chatnext_plm.integration.guards.work_order_warning"},
    "Purchase Order": {"before_validate": "chatnext_plm.integration.guards.buying_warning"},
    "Subcontracting Order": {"before_validate": "chatnext_plm.integration.guards.subcontracting_warning"},
    "Material Request": {"before_validate": "chatnext_plm.integration.guards.buying_warning"},
    "File": {
        "before_validate": "chatnext_plm.integration.version_files.before_validate",
        "on_trash": "chatnext_plm.integration.version_files.on_trash",
    },
    "User": {"before_rename": "chatnext_plm.chatnext_plm.shares.before_user_rename"},
    "PLM ECO Type": {"before_validate": "chatnext_plm.samples.protect_mark"},
    "PLM ECO": {"before_validate": "chatnext_plm.samples.protect_mark",
                "validate": "chatnext_plm.extensions.validate_document", "on_update": [
        "chatnext_plm.chatnext_plm.notifications.on_eco_update",
        "chatnext_plm.extensions.on_update",
    ]},
    "PLM Document": {"before_validate": "chatnext_plm.samples.protect_mark",
                     "validate": "chatnext_plm.extensions.validate_document", "on_update": [
        "chatnext_plm.extensions.on_update",
        "chatnext_plm.chatnext_plm.notifications.on_document_update",
        "chatnext_plm.cad.integration.checkout.forget_ended",
    ]},
    "PLM ECR": {"before_validate": "chatnext_plm.chatnext_plm.authorship.refuse_own_approval",
                "on_update": "chatnext_plm.chatnext_plm.notifications.on_ecr_update"},
    "PLM Supplier Share": {"on_update": "chatnext_plm.chatnext_plm.notifications.on_share_update"},
    "PLM Item Revision": {"before_validate": ["chatnext_plm.chatnext_plm.authorship.refuse_own_approval",
                                              "chatnext_plm.samples.protect_mark"],
                "validate": "chatnext_plm.extensions.validate_document", "on_update": [
        "chatnext_plm.extensions.on_update",
        "chatnext_plm.integration.triggers.on_state_change",
        "chatnext_plm.chatnext_plm.notifications.on_revision_update",
        "chatnext_plm.chatnext_plm.buyers.on_revision_update",
        "chatnext_plm.chatnext_plm.notifications.on_review_update",
    ]},
    "PLM BOM": {"before_validate": "chatnext_plm.samples.protect_mark",
                "validate": "chatnext_plm.extensions.validate_document", "on_update": [
        "chatnext_plm.extensions.on_update",
        "chatnext_plm.integration.triggers.on_state_change",
        "chatnext_plm.chatnext_plm.notifications.on_bom_update",
        "chatnext_plm.chatnext_plm.notifications.on_review_update",
    ]},
}
scheduler_events = {
    "hourly": ["chatnext_plm.sync_jobs.retry_due_syncs"],
    "daily": [
        "chatnext_plm.chatnext_plm.notifications.remind_aging_approvals",
        "chatnext_plm.chatnext_plm.notifications.remind_waiting_requests",
        "chatnext_plm.chatnext_plm.notifications.remind_due_tasks",
        "chatnext_plm.chatnext_plm.notifications.remind_stock_questions",
        "chatnext_plm.chatnext_plm.notifications.remind_waiting_reviews",
        "chatnext_plm.chatnext_plm.notifications.remind_stale_checkouts",
        "chatnext_plm.chatnext_plm.notifications.remind_documents_to_release",
        "chatnext_plm.chatnext_plm.doctype.plm_eco.plm_eco.release_due_ecos",
    ],
    # Goes through every synced part and BOM, which can outlast the default queue's time limit.
    "daily_long": [
        "chatnext_plm.sync_jobs.daily_drift_check",
        "chatnext_plm.sync_jobs.retire_idle_boms",
        "chatnext_plm.sync_jobs.disable_idle_items",
        "chatnext_plm.cad.integration.uploads.delete_unused",
    ],
}
# {doctype: dotted path}; each handler(name) performs the ERPNext sync, raises on failure.
plm_sync_handlers = {
    "PLM Item Revision": "chatnext_plm.integration.service.sync_item_revision",
    "PLM BOM": "chatnext_plm.integration.service.sync_bom",
}
# Landing pages in the exported Studio app (studio/plm/); tests check this against
# logic/persona.py. Frappe would pick the first role the database returns; it asks
# get_website_user_home_page before this map, which applies the priority.
get_website_user_home_page = "chatnext_plm.api.common.get_home_page"
role_home_page = {
    "PLM Administrator": "/plm/admin",
    "PLM Manager": "/plm/manager",
    "PLM Approver": "/plm/approver",
    "PLM Engineer": "/plm/engineer",
    "PLM Document Controller": "/plm/doccontrol",
    "PLM Planner": "/plm/planner",
    "PLM Quality Manager": "/plm/quality",
    "PLM Supplier": "/plm/supplier",
    "PLM Viewer": "/plm/viewer",
}

# Without this, "/" opens the Viewer page for every persona.
website_path_resolver = ["chatnext_plm.root_redirect.resolve"]

permission_query_conditions = {
    "File": "chatnext_plm.integration.version_files.query",
    "PLM Item Revision": "chatnext_plm.permissions.item_revision_query",
    "PLM BOM": "chatnext_plm.permissions.bom_query",
    "PLM Document": "chatnext_plm.permissions.document_query",
    "PLM ECO": "chatnext_plm.permissions.eco_query",
    "PLM Supplier Share":
        "chatnext_plm.chatnext_plm.doctype.plm_supplier_share.plm_supplier_share.permission_query_conditions",
    "PLM CAD File": "chatnext_plm.cad.access.file_query",
    "PLM CAD Checkout": "chatnext_plm.cad.access.checkout_query",
    "PLM CAD Reference": "chatnext_plm.cad.access.reference_query",
    "PLM CAD Check-in": "chatnext_plm.cad.access.checkin_query",
}

has_permission = {
    "File": "chatnext_plm.integration.version_files.has_permission",
    "PLM Item Revision": "chatnext_plm.permissions.item_revision_has_permission",
    "PLM BOM": "chatnext_plm.permissions.bom_has_permission",
    "PLM Document": "chatnext_plm.permissions.document_has_permission",
    "PLM ECO": "chatnext_plm.permissions.eco_has_permission",
    "PLM Supplier Share":
        "chatnext_plm.chatnext_plm.doctype.plm_supplier_share.plm_supplier_share.has_permission",
    "PLM CAD File": "chatnext_plm.cad.access.may_read",
    "PLM CAD Checkout": "chatnext_plm.cad.access.may_read",
    "PLM CAD Reference": "chatnext_plm.cad.access.may_read",
    "PLM CAD Check-in": "chatnext_plm.cad.access.may_read_checkin",
}

extend_doctype_class = {"File": ["chatnext_plm.integration.version_files.VersionFile"]}

# Both addresses: Frappe looks an override up once, so its own alias would skip ours.
override_whitelisted_methods = {
    "frappe.core.api.file.zip_files": "chatnext_plm.integration.version_files.zip_files",
    "frappe.core.doctype.file.file.zip_files": "chatnext_plm.integration.version_files.zip_files",
}

plm_webhook_events = ["chatnext_plm.webhooks.deliver"]

plm_release_guards = [
    "chatnext_plm.chatnext_plm.part_classes.release_guard",
    "chatnext_plm.chatnext_plm.doctype.plm_item_revision.plm_item_revision.release_guard",
    "chatnext_plm.cad.integration.release.guard",
]

plm_lifecycle_events = ["chatnext_plm.cad.integration.follow.state_changed"]

# Called with the ECO document after its affected items were released.
chatnext_plm_on_eco_release = [
    "chatnext_plm.integration.triggers.on_eco_release",
    "chatnext_plm.chatnext_plm.notifications.tell_planners",
    "chatnext_plm.chatnext_plm.notifications.tell_reshare_after_eco",
    "chatnext_plm.chatnext_plm.buyers.tell_after_eco",
]

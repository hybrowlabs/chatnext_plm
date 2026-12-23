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
fixtures = []

# doc_events, scheduler_events, role_home_page and permission hooks are added
# by the feature modules that need them; keep this file declarative.
doc_events = {}
scheduler_events = {}
role_home_page = {}

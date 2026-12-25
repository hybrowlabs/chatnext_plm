#!/bin/sh
# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
# The site the "setup in one hour" test starts from: ERPNext set up, 500 synthetic Items
# (a template and its variants among them) and 50 BOMs. Chatnext PLM is NOT installed on it,
# because installing it is the first step of the hour.
# Run from a bench directory that has erpnext and chatnext_plm in apps/, with MariaDB and
# Redis running. It asks for the new Administrator password unless ADMIN_PASSWORD is set.
#   DB_ROOT_PASSWORD=... sh apps/chatnext_plm/scripts/first_hour_site.sh first-hour.localhost
# NEW_SITE_ARGS adds `bench new-site` options, as in bench_check.sh.
# Delete the site afterwards: bench drop-site first-hour.localhost
set -eu
SITE=${1:?name the site to create}
: "${DB_ROOT_PASSWORD:?set DB_ROOT_PASSWORD to the MariaDB root password}"
[ -d apps/chatnext_plm ] && [ -d apps/erpnext ] || {
    echo "Run from a bench directory with apps/erpnext and apps/chatnext_plm" >&2
    exit 2
}
[ ! -e "sites/$SITE" ] || { echo "sites/$SITE already exists" >&2; exit 2; }

bench new-site "$SITE" --db-root-password "$DB_ROOT_PASSWORD" \
    ${ADMIN_PASSWORD:+--admin-password "$ADMIN_PASSWORD"} ${NEW_SITE_ARGS:-}
bench --site "$SITE" set-config allow_tests true
bench --site "$SITE" install-app erpnext
# bench execute only runs methods of installed apps, so these are imported instead.
cd sites
../env/bin/python - "$SITE" <<'PYTHON'
import sys

import frappe

frappe.init(site=sys.argv[1])
frappe.connect()
from chatnext_plm import bench_check
from chatnext_plm.demo import catalogue

bench_check.setup_site()
catalogue.make_first_hour()
frappe.destroy()
PYTHON
cd ..
bench --site "$SITE" set-config allow_tests false
echo "ready: $SITE. The hour starts with: bench --site $SITE install-app chatnext_plm"

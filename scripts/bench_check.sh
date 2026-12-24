#!/bin/sh
# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
# The real-site check: install, migrate twice, demo data, sync, CAD preview, a browser
# check of the CAD viewer and a 50 MB download, uninstall.
# Run from a bench directory that has erpnext and the chatnext_plm commit to test
# in apps/, with MariaDB and Redis running. It makes a new site and drops it.
#   DB_ROOT_PASSWORD=... sh apps/chatnext_plm/scripts/bench_check.sh
# NEW_SITE_ARGS adds `bench new-site` options, e.g. when MariaDB is on another host:
#   NEW_SITE_ARGS=--mariadb-user-host-login-scope=%
# The browser check runs when BROWSER_PYTHON (default env/bin/python) has Playwright;
# otherwise the PASS line says it was skipped. CHROMIUM names a browser binary if
# Playwright's own is not installed, PORT the web server's port (default 8899).
set -eu
: "${DB_ROOT_PASSWORD:?set DB_ROOT_PASSWORD to the MariaDB root password}"
[ -d apps/chatnext_plm ] && [ -d apps/erpnext ] || {
    echo "Run from a bench directory with apps/erpnext and apps/chatnext_plm" >&2
    exit 2
}
SITE="plm-gate-$$.localhost"
[ ! -e "sites/$SITE" ] || { echo "sites/$SITE already exists" >&2; exit 2; }
BROWSER_PYTHON=${BROWSER_PYTHON:-env/bin/python}
PORT=${PORT:-8899}
SERVER=
ADMIN_PASSWORD=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')

cleanup() {
    [ -z "$SERVER" ] || kill "$SERVER" || true
    bench drop-site "$SITE" --force --no-backup --db-root-password "$DB_ROOT_PASSWORD" || true
}
trap cleanup EXIT

site() { bench --site "$SITE" "$@"; }

bench new-site "$SITE" --db-root-password "$DB_ROOT_PASSWORD" --admin-password "$ADMIN_PASSWORD" \
    ${NEW_SITE_ARGS:-}
site set-config allow_tests true
site install-app erpnext
site install-app chatnext_plm
# bench execute only runs methods of installed apps, so this follows the install.
site execute chatnext_plm.bench_check.setup_site
site migrate
site migrate
bench build --app chatnext_plm
for bundle in cad_3d.bundle.js cad_dxf.bundle.js; do
    grep -q "$bundle" sites/assets/assets.json || { echo "$bundle was not built" >&2; exit 1; }
done
site execute chatnext_plm.demo.synthetic.generate_demo_data
site execute chatnext_plm.demo.synthetic.generate_demo_data
site execute chatnext_plm.bench_check.records
site execute chatnext_plm.bench_check.release
bench worker --queue default --burst
site execute chatnext_plm.bench_check.synced
site execute chatnext_plm.bench_check.cad_preview
NOTE=" (browser check skipped)"
if "$BROWSER_PYTHON" -c "import playwright"; then
    site execute chatnext_plm.bench_check.large_cad
    # CI=1 turns the debugger and reloader off.
    CI=1 bench --site "$SITE" serve --port "$PORT" --noreload &
    SERVER=$!
    ADMIN_PASSWORD="$ADMIN_PASSWORD" "$BROWSER_PYTHON" apps/chatnext_plm/scripts/viewer_check.py \
        "http://127.0.0.1:$PORT"
    site execute chatnext_plm.bench_check.downloads_logged
    NOTE=
fi
site uninstall-app chatnext_plm --yes --no-backup
left=$(site execute frappe.db.count --args "['Custom Field', {'fieldname': ['like', 'plm_%']}]")
[ "${left:-0}" = 0 ] || { echo "$left custom fields left after uninstall" >&2; exit 1; }
items=$(site execute frappe.db.count --args "['Item']")
[ "${items:-0}" -gt 0 ] || { echo "uninstall removed the ERPNext Items" >&2; exit 1; }
echo "bench check PASS: $(git -C apps/chatnext_plm rev-parse HEAD)$NOTE"

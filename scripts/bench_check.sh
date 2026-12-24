#!/bin/sh
# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
# The real-site check: install, migrate twice, demo data, sync, CAD preview, a browser
# check of the persona pages, the CAD viewer and a 50 MB download, three persona flows
# (approve, release, supplier view), uninstall.
# Run from a bench directory that has erpnext and the chatnext_plm commit to test
# in apps/, with MariaDB and Redis running. It makes a new site and drops it.
#   DB_ROOT_PASSWORD=... sh apps/chatnext_plm/scripts/bench_check.sh
# NEW_SITE_ARGS adds `bench new-site` options, e.g. when MariaDB is on another host:
#   NEW_SITE_ARGS=--mariadb-user-host-login-scope=%
# The browser check runs only with BROWSER_CHECKS=1, so not on every pull request, and needs
# Playwright in BROWSER_PYTHON (default env/bin/python). Without the variable the PASS line says
# it was skipped. CHROMIUM names a browser binary if
# Playwright's own is not installed, PORT the web server's port (default 8899).
# SCREENSHOTS_DIR=<directory> also retakes the README screenshots into it.
# PAGE_SHOTS_DIR=<directory> also opens every page at desktop and phone width, saves a picture
# of each there and fails on a broken one. With UPGRADE_FROM and a change under studio/ or
# chatnext_plm/public/ since that commit, the pages are opened even without BROWSER_CHECKS.
# UPGRADE_FROM=<commit> installs that commit first, makes demo data, then migrates to the
# commit under test. The clone in apps/ needs that commit in its history.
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
APP=apps/chatnext_plm
UPGRADE_FROM=${UPGRADE_FROM:-}
HEAD_REF=
UI_CHANGED=
if [ -n "$UPGRADE_FROM" ]; then
    git -C "$APP" rev-parse -q --verify "$UPGRADE_FROM^{commit}" >/dev/null || {
        echo "UPGRADE_FROM $UPGRADE_FROM is not in the history of $APP" >&2; exit 2; }
    HEAD_REF=$(git -C "$APP" symbolic-ref -q --short HEAD || git -C "$APP" rev-parse HEAD)
    git -C "$APP" diff --quiet "$UPGRADE_FROM" HEAD -- studio chatnext_plm/public || UI_CHANGED=1
fi
SERVER=
ADMIN_PASSWORD=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')

cleanup() {
    [ -z "$HEAD_REF" ] || git -C "$APP" checkout -q "$HEAD_REF" || true
    [ -z "$SERVER" ] || kill "$SERVER" || true
    bench drop-site "$SITE" --force --no-backup --db-root-password "$DB_ROOT_PASSWORD" || true
}
trap cleanup EXIT

site() { bench --site "$SITE" "$@"; }

bench new-site "$SITE" --db-root-password "$DB_ROOT_PASSWORD" --admin-password "$ADMIN_PASSWORD" \
    ${NEW_SITE_ARGS:-}
site set-config allow_tests true
site install-app erpnext
[ -z "$HEAD_REF" ] || git -C "$APP" checkout -q "$UPGRADE_FROM"
site install-app chatnext_plm
# bench execute only runs methods of installed apps, so this follows the install.
site execute chatnext_plm.bench_check.setup_site
if [ -n "$HEAD_REF" ]; then
    # Data made by the old code, for the patches and the migrate to carry over.
    site execute chatnext_plm.demo.synthetic.generate_demo_data
    git -C "$APP" checkout -q "$HEAD_REF"
    env/bin/pip install -q -e "$APP"
fi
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
if [ "${BROWSER_CHECKS:-}" = 1 ]; then
    # Asked for, so a missing Playwright is a failure, not a skip.
    "$BROWSER_PYTHON" -c "import playwright"
    site execute chatnext_plm.bench_check.large_cad
    # CI=1 turns the debugger and reloader off.
    CI=1 bench --site "$SITE" serve --port "$PORT" --noreload &
    SERVER=$!
    ADMIN_PASSWORD="$ADMIN_PASSWORD" "$BROWSER_PYTHON" apps/chatnext_plm/scripts/viewer_check.py \
        "http://127.0.0.1:$PORT"
    site execute chatnext_plm.bench_check.downloads_logged
    # Before the flows, which change the demo records.
    if [ -n "${SCREENSHOTS_DIR:-}" ]; then
        SCREENSHOT_PASSWORD=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')
        export SCREENSHOT_PASSWORD
        site execute chatnext_plm.bench_check.screenshot_setup
        ADMIN_PASSWORD="$ADMIN_PASSWORD" "$BROWSER_PYTHON" apps/chatnext_plm/scripts/capture_screens.py \
            "http://127.0.0.1:$PORT" "$SCREENSHOTS_DIR"
    fi
    if [ -n "${PAGE_SHOTS_DIR:-}$UI_CHANGED" ]; then
        ADMIN_PASSWORD="$ADMIN_PASSWORD" "$BROWSER_PYTHON" apps/chatnext_plm/scripts/page_shots.py \
            "http://127.0.0.1:$PORT" "${PAGE_SHOTS_DIR:-$(mktemp -d)}"
    fi
    FLOW_PASSWORD=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')
    export FLOW_PASSWORD
    site execute chatnext_plm.bench_flows.setup
    bench worker --queue default --burst
    "$BROWSER_PYTHON" apps/chatnext_plm/scripts/flow_check.py "http://127.0.0.1:$PORT"
    bench worker --queue default --burst
    site execute chatnext_plm.bench_flows.released
    NOTE=
elif [ -n "$UI_CHANGED" ]; then
    # A broken page must fail the pull request that changes it (#515).
    "$BROWSER_PYTHON" -c "import playwright"
    CI=1 bench --site "$SITE" serve --port "$PORT" --noreload &
    SERVER=$!
    ADMIN_PASSWORD="$ADMIN_PASSWORD" "$BROWSER_PYTHON" apps/chatnext_plm/scripts/page_shots.py \
        "http://127.0.0.1:$PORT" "${PAGE_SHOTS_DIR:-$(mktemp -d)}"
    NOTE=" (UI changed: pages opened, other browser checks skipped)"
fi
[ -z "$HEAD_REF" ] || NOTE="$NOTE (upgraded from $UPGRADE_FROM)"
site uninstall-app chatnext_plm --yes --no-backup
left=$(site execute frappe.db.count --args "['Custom Field', {'fieldname': ['like', 'plm_%']}]")
[ "${left:-0}" = 0 ] || { echo "$left custom fields left after uninstall" >&2; exit 1; }
items=$(site execute frappe.db.count --args "['Item']")
[ "${items:-0}" -gt 0 ] || { echo "uninstall removed the ERPNext Items" >&2; exit 1; }
echo "bench check PASS: $(git -C apps/chatnext_plm rev-parse HEAD)$NOTE"

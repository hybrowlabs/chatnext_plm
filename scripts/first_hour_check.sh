#!/bin/sh
# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
# The "setup in one hour" test: from an ERPNext site with 500 Items to one released change that
# is back in ERPNext, clicked in a browser by an administrator, an engineer and a manager.
# For major releases, not for every pull request. It makes a new site and drops it.
# Run from a bench directory that has erpnext and the chatnext_plm commit to test
# in apps/, with MariaDB and Redis running. Its worker takes the jobs of every site on the
# bench, so use a bench on which no other site is busy.
#   DB_ROOT_PASSWORD=... sh apps/chatnext_plm/scripts/first_hour_check.sh
# NEW_SITE_ARGS, BROWSER_PYTHON, CHROMIUM and PORT work as in bench_check.sh.
# HOUR_SHOT=<file.png> keeps a picture of the page on which it stopped.
set -eu
: "${DB_ROOT_PASSWORD:?set DB_ROOT_PASSWORD to the MariaDB root password}"
[ -d apps/chatnext_plm ] && [ -d apps/erpnext ] || {
    echo "Run from a bench directory with apps/erpnext and apps/chatnext_plm" >&2
    exit 2
}
SITE="plm-hour-$$.localhost"
[ ! -e "sites/$SITE" ] || { echo "sites/$SITE already exists" >&2; exit 2; }
BROWSER_PYTHON=${BROWSER_PYTHON:-env/bin/python}
PORT=${PORT:-8899}
"$BROWSER_PYTHON" -c "import playwright"
SERVER= WORKER=
ADMIN_PASSWORD=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')
export ADMIN_PASSWORD

cleanup() {
    [ -z "$SERVER" ] || kill "$SERVER" || true
    [ -z "$WORKER" ] || kill "$WORKER" || true
    bench drop-site "$SITE" --force --no-backup --db-root-password "$DB_ROOT_PASSWORD" || true
}
trap cleanup EXIT

sh apps/chatnext_plm/scripts/first_hour_site.sh "$SITE"
started=$(date +%s)
bench --site "$SITE" install-app chatnext_plm
bench build --app chatnext_plm
echo "Installing the app took $(($(date +%s) - started)) s"
# CI=1 turns the debugger and reloader off.
CI=1 bench --site "$SITE" serve --port "$PORT" --noreload &
SERVER=$!
bench worker --queue short,default,long &
WORKER=$!
"$BROWSER_PYTHON" apps/chatnext_plm/scripts/first_hour_check.py "http://127.0.0.1:$PORT"
echo "first hour PASS: $(git -C apps/chatnext_plm rev-parse HEAD)"

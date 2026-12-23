#!/bin/sh
# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
# The one check to run before opening a PR, locally or in CI.
set -e
cd "$(dirname "$0")/.."
"${PYTHON:-python3}" -m coverage run --source=chatnext_plm -m pytest -q
"${PYTHON:-python3}" -m coverage report --skip-covered --fail-under=70

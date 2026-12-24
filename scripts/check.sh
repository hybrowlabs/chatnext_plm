#!/bin/sh
# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
# The one check to run before opening a PR, locally or in CI.
set -e
cd "$(dirname "$0")/.."
# CI checks out only the newest commit; the roadmap test needs the branch point.
if [ -n "$GITHUB_BASE_REF" ]; then
  git fetch -q --unshallow origin 2>/dev/null || true
  git fetch -q origin "+refs/heads/$GITHUB_BASE_REF:refs/remotes/origin/$GITHUB_BASE_REF"
fi
"${PYTHON:-python3}" scripts/ui_rules.py
"${PYTHON:-python3}" -m ruff check --no-cache .
"${PYTHON:-python3}" scripts/quality_gate.py
"${PYTHON:-python3}" -m coverage run --source=chatnext_plm -m pytest -q
"${PYTHON:-python3}" -m coverage report --skip-covered --fail-under=70

# Chatnext PLM

Product lifecycle management for ERPNext, built only on Frappe and ERPNext primitives:
item and BOM revisions, engineering change requests and orders, controlled documents with
check-out/check-in, approval workflows, where-used and BOM comparison.

Target: Frappe and ERPNext v16. Licence: AGPL-3.0 (see `LICENSE`).

## Requirements

- ERPNext v16 (`required_apps`).
- Frappe 16.60.0 or later on `version-16`. The persona pages in `studio/` are Frappe Studio pages,
  and Frappe Studio is part of the framework (`frappe.studio`) from 16.60.0, so there is no separate
  Studio app or branch to fetch. Installing with the standalone `studio` app has not been tested.

## Install

    bench get-app https://git.hybrowlabs.com/chatnext-plm/chatnext-plm
    bench --site <site> install-app chatnext_plm

## Layout

- `chatnext_plm/hooks.py` – app metadata and hooks.
- `chatnext_plm/chatnext_plm/doctype/` – DocTypes (module "Chatnext PLM").
- `chatnext_plm/logic/` – framework-free business logic, unit-tested without a site.
- `chatnext_plm/fixtures/`, `chatnext_plm/patches/` – fixtures and patches.
- `docs/` – specifications. `tests/` – tests, see `tests/README.md`.

## Test

    pip install -r requirements-dev.txt && sh scripts/check.sh

## Contributing

Tests come first; see `CONTRIBUTING.md`.

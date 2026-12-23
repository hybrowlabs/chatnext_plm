# Chatnext PLM

Product lifecycle management for ERPNext, built only on Frappe and ERPNext primitives:
item and BOM revisions, engineering change requests and orders, controlled documents with
check-out/check-in, approval workflows, where-used and BOM comparison.

Target: Frappe and ERPNext v15. Licence: AGPL-3.0 (see `LICENSE`).

## Install

    bench get-app https://git.hybrowlabs.com/chatnext-plm/chatnext-plm
    bench --site <site> install-app chatnext_plm

## Layout

- `chatnext_plm/hooks.py` – app metadata and hooks.
- `chatnext_plm/chatnext_plm/doctype/` – DocTypes (module "Chatnext PLM").
- `chatnext_plm/chatnext_plm/logic/` – framework-free business logic, unit-tested without a site.
- `chatnext_plm/fixtures/`, `chatnext_plm/patches/` – fixtures and patches.
- `docs/` – specifications. `tests/` – tests, see `tests/README.md`.

## Test

    pip install -r requirements-dev.txt && python -m pytest

## Contributing

Small focused PRs; one claim per issue; synthetic data only; no secrets.

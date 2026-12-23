# Tests

All tests here run **without a bench or site**: plain `pytest` or `unittest`.

    python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
    .venv/bin/python -m pytest          # or: python3 -m unittest discover -s tests -t .

## Conventions

- Business rules (revision numbering, BOM cycle detection, where-used, BOM diff,
  approval routing, state machines) live in framework-free modules under
  `chatnext_plm/logic/`. They must not import `frappe`. Tests import them directly.
- DocType, Workflow, Workspace, Number Card and Dashboard Chart JSON is validated
  structurally (valid JSON, required keys, link targets exist).
- Controllers and whitelisted APIs keep `frappe` imports inside functions or
  behind thin wrappers, so permission-check logic can be tested with stubs.
- Every Python file carries the AGPL header; `test_skeleton.py` enforces it and
  also checks that no banned product names appear anywhere in the repository.

`fake_frappe.py` stands in for `frappe` when testing APIs and reports. `sh scripts/check.sh`
runs the suite with the coverage floor.

## Needs a real bench (not covered here)

- Installing the app (`bench get-app`, `bench install-app`), migrate, fixtures import.
- Controller hooks against a database, real permission evaluation, Workflow transitions.
- Sync into ERPNext Item/BOM, Work Order and stock queries, background jobs, scheduler.
- Studio app import, page rendering, row and button scripts, role landing, Workspace and dashboard rendering.
- CAD viewer in a browser, and CAD files read through the File DocType.

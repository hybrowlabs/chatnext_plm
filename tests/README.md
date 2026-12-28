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
- Tests must pass in any file order. `conftest.py` undoes the app modules that a test loads.
  Undo any other change to a shared module yourself, for example with `mock.patch.object`.

`fake_frappe.py` stands in for `frappe` when testing APIs and reports. `sh scripts/check.sh`
runs the lint step, then the suite with the coverage floor.

## Real bench check

`scripts/bench_check.sh` runs on a bench, on a new site that it drops afterwards: ERPNext
and setup, install (or, with `UPGRADE_FROM=<commit>`, install that commit, make demo data and
migrate to the one under test), migrate twice, asset build, demo data twice, every shipped record
present, release and sync of a part and its BOM through a worker, a repeated sync, an STL
preview, a browser check, uninstall. The browser check (`scripts/viewer_check.py`) serves the
site, opens **View CAD** in the desk until the 3D renderer draws, downloads a 50 MB STL and
looks for both download log rows. Then `scripts/flow_check.py` signs in as three personas: an
approver approves a change order on their page, a manager releases it from the release screen, and a
supplier sees the shared part and no other. Afterwards the new revision must be on the ERPNext Item.
Before the viewer check it opens, as Administrator, every persona page whose
address needs no record, and fails on a page error or a call that fails or is missing. It needs Playwright in `env/`; without it the PASS line
ends with `(browser check skipped)`. It stops at the first failure and ends with `bench check PASS: <commit>`.

    DB_ROOT_PASSWORD=... sh apps/chatnext_plm/scripts/bench_check.sh

With `BROWSER_CHECKS=1`, as the release job sets it, it also runs
`scripts/page_shots.py`: every page at 1440 px and 390 px, failing on a script error, a call that
answers an error, sideways scrolling, an empty page, or a page the site has no record for. It also fails on the layout faults in
`scripts/layout_check.py`: text or controls that overlap, a cut-off title or button, a header on two
lines, and a raw date. A second run with `--roles` opens each role's home as a user with that role
and compares the phone's tabs with the mock-up. The supplier also opens the part shared with them. Tabs that are still missing are listed under
`phone-tabs` in `scripts/ui_known_failures.json`; delete a line when you fix it. `PAGE_SHOTS_DIR=<directory>` keeps one
picture of each. Compare them with
`docs/design/mockups/screens` before merging a UI change. Against a site that is already served:

    ADMIN_PASSWORD=... python scripts/page_shots.py http://127.0.0.1:8899 shots

`UI_REVIEW_API_KEY=... python3 scripts/ui_review.py shots` sends each picture and its mock-up to a
vision model and prints what it finds. It is advice: it never fails. Use it for synthetic data only.

`scripts/first_hour_site.sh` makes the site for the "setup in one hour" test: ERPNext set up, 500
synthetic Items (a template and three variants among them) and 50 BOMs, without Chatnext PLM, because
installing it is the first step of the hour. Drop the site yourself afterwards.

    DB_ROOT_PASSWORD=... sh apps/chatnext_plm/scripts/first_hour_site.sh first-hour.localhost

The bench check needs Frappe >=16.60.0, ERPNext version-16, MariaDB and Redis. In CI only the release job
(`.gitea/workflows/release.yml`) runs it, on every push to a `Release.X.Y.Z` branch
(cut every 50 merged pull requests), and without `UPGRADE_FROM`: CI does not test an upgrade of an existing site. Pull
requests are merged on peer review and the site-less tests.

## Tests on a site

The unit tests of the CAD records use a small stand-in for Frappe (`tests/cad/stand_in.py`). Rights and unique names also need a
database. On a new test site, never one with data:

    bench --site <test site> set-config allow_tests true
    bench --site <test site> run-tests --module chatnext_plm.cad.test_cad_permissions
    bench --site <test site> run-tests --module chatnext_plm.cad.test_cad_connector
    bench --site <test site> run-tests --module chatnext_plm.cad.test_cad_checkin
    bench --site <test site> run-tests --module chatnext_plm.cad.test_cad_open
    bench --site <test site> run-tests --module chatnext_plm.cad.test_cad_revise

## Needs a real bench (not covered here)

The browser check opens one desk form and the Studio pages with a fixed address, as Administrator
only: no page of one record, no per-role permissions, no button, and no STEP, GLB or DXF file.

- Installing the app (`bench get-app`, `bench install-app`), migrate, fixtures import.
- Controller hooks against a database, real permission evaluation, Workflow transitions.
- Sync into ERPNext Item/BOM, Work Order and stock queries, background jobs, scheduler.
- Studio app import, page rendering, row and button scripts, role landing, Workspace and dashboard rendering.
- CAD viewer in a browser, and CAD files read through the File DocType.

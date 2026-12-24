# Contributing

Small focused PRs; one issue per PR; synthetic data only; no secrets.

## Test first

1. Write a test for the new behaviour or the bug, and run it to see it fail.
2. Make it pass with the smallest change.
3. Tidy up with the tests green.

Say in the PR what failed before the change.

- Rules go in framework-free modules under `chatnext_plm/logic/` and are tested directly.
- Whitelisted APIs, reports and jobs are tested with `tests/fake_frappe.py`.
- The stub does not imitate real permissions, the database or Workflow. List what
  still needs a bench in the PR; see `tests/README.md`.

## Before opening a PR

    pip install -r requirements-dev.txt
    sh scripts/check.sh

It runs the suite and fails if line coverage drops below 70%.

## Screenshots in the README

If a change alters a screen, retake its picture on a test site with synthetic data, replace the
file in `docs/images/`, run `python3 scripts/readme_screens.py docs/images/<name>.png` and remove
the older-screen note under it. Without a site, add that note instead; the tests print the exact
line. A new page or form script needs a picture or an entry in `docs/images/screens.json`.

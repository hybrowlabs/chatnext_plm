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

## Roadmap

Every PR adds `docs/progress/<issue>.md`, one line `M<n>: what changed`, and updates the milestone
and backlog statuses it changes in `docs/04-roadmap.md`. One file per issue avoids merge conflicts.

## Before opening a PR

    pip install -r requirements-dev.txt
    sh scripts/check.sh

It lints for errors with ruff, runs the suite and fails if line coverage drops below 70%.

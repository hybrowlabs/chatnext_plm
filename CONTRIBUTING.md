# Contributing

Thank you for your interest in Chatnext PLM.

## How to contribute

**We do not accept pull requests on GitHub.** To contribute, please create an issue.

A useful issue has:

- a description of the problem or the idea, with enough detail to act on it;
- screenshots and, where possible, a video;
- for a problem: the steps to reproduce it, what you expected and what happened.

Best of all, explain the business use case with an example workflow: who does the work, the steps
they take, and the result they need.

Issues are public. Remove customer data, personal data, passwords and keys from text, screenshots
and videos before you attach them.

## For maintainers

The rest of this page is for the people who build the app. Small focused PRs; one issue per PR;
synthetic data only; no secrets.

### Test first

1. Write a test for the new behaviour or the bug, and run it to see it fail.
2. Make it pass with the smallest change.
3. Tidy up with the tests green.

Say in the PR what failed before the change.

- Rules go in framework-free modules under `chatnext_plm/logic/` and are tested directly.
- Whitelisted APIs, reports and jobs are tested with `tests/fake_frappe.py`.
- The stub does not imitate real permissions, the database or Workflow. List what
  still needs a bench in the PR; see `tests/README.md`.

### Roadmap

Every PR adds `docs/progress/<issue>.md`, one line `M<n>: what changed`, and updates the milestone
and backlog statuses it changes in `docs/04-roadmap.md`. One file per issue avoids merge conflicts.

### Before opening a PR

    pip install -r requirements-dev.txt
    sh scripts/check.sh

It lints for errors with ruff, runs the suite and fails if line coverage drops below 70%. `scripts/quality_gate.py`
refuses manual commits, built SQL strings, guest methods, `eval` and untranslated messages; a line
that is safe says why with `# gate: ok - <reason>`.

### Screenshots in the README

If a change alters a screen, retake its picture on a test site with synthetic data, replace the
file in `docs/images/`, and run `python3 scripts/readme_screens.py docs/images/<name>.png`, which also
removes the older-screen note under it. Without a site, add that note instead; the tests print the exact
line. A new page or form script needs a picture or an entry in `docs/images/screens.json`.
The release job retakes the pictures with `scripts/capture_screens.py`; a new picture needs a function
there. With a model set, `scripts/release_agent.py` checks the pictures and writes the release notes.

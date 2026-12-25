# Contributing

## How to contribute

**We do not accept pull requests on GitHub.** To contribute, open an issue with:

- **Details:** what happened or what you need, what you expected, and the steps to reproduce it.
- **Screenshots and videos:** show the screen or the sequence of steps.

The most useful contribution is a business use case with an example workflow: who does the work,
what they do step by step, what they need to see or decide at each step, and what the result must be.

Use made-up data. Remove customer names, personal data, passwords and keys from text, screenshots
and videos before you attach them.

## Development workflow (project team)

The rest of this page is for the project team, who work in the team's own repository.

Small focused PRs; one issue per PR; synthetic data only; no secrets.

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

It first checks the generated pages against the layout rules in `scripts/ui_rules.py`: no Back button, no
sentence under the header, one primary and at most two header actions, a side bar of Studio Sidebar
components, no stored dates and no repeated heading. Failures older than their rule are listed in
`scripts/ui_known_failures.json`, which may only shrink: fix the page, then delete its line.

It then lints for errors with ruff, runs the suite and fails if line coverage drops below 70%. `scripts/quality_gate.py`
refuses manual commits, built SQL strings, guest methods, `eval` and untranslated messages; a line
that is safe says why with `# gate: ok - <reason>`.

### Releases

Pull requests merge to `main` on review and green checks. Releases are cut on `Release.X.Y.Z` branches
every 50 merged pull requests, or by hand for a security or stability fix or a deadline:

    git push origin origin/main:refs/heads/Release.X.Y.Z

The checks on the branch install the app on a site, open its pages and keep the screenshots; someone
reviews the screens and their usability. One person owns that review and says who on the release issue.
A release is blocked by these, not by taste:

- a page errors or will not load;
- a control is clipped or cannot be reached at desktop or phone width;
- a role sees or does something it must not;
- a key task cannot be finished.

Differences of spacing or wording become ordinary issues. Open an issue titled `URGENT: ...` for each
blocking problem, fix it on `main`, then `git cherry-pick -x` only that commit (`-m 1` for a merge) into
the release branch.

Only one release is open at a time: none is cut while a `Release.*` branch has no tag; delete the branch
to give it up. A fix after the tag needs a new `Release.X.Y.Z` branch. After a release with cherry-picked
fixes, `deploy` is no longer an ancestor of `main`: to move it by hand, merge `main` into it.

`.gitea/workflows/release.yml` does this. If no branch is cut when one is due, the next two merges try again.
Only an administrator can change that file: propose a change in
[release-workflow.yml](docs/design/release-workflow.yml) and open an issue.

### Screenshots in the README

If a change alters a screen, retake its picture on a test site with synthetic data, replace the
file in `docs/images/`, and run `python3 scripts/readme_screens.py docs/images/<name>.png`, which also
removes the older-screen note under it. Without a site, add that note instead; the tests print the exact
line. A new page or form script needs a picture or an entry in `docs/images/screens.json`.
The release job retakes the pictures with `scripts/capture_screens.py`; a new picture needs a function
there. With a model set, `scripts/release_agent.py` checks the pictures and writes the release notes.

The release job saves the pictures on the `release` branch only, because it does not write to `main`.
**After every release**, the person who reviewed the release brings them to `main` in a
pull request of their own:

```sh
git fetch origin
python3 scripts/readme_screens.py --release origin/release
```

The command also puts the older-screen note under a picture whose screen has changed since the release.

A release must not carry that note. After retaking the pictures on a release branch, run
`python3 scripts/readme_screens.py --check`; it fails while a note is left.

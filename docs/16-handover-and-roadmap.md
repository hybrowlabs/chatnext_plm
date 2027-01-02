# Handover and future roadmap

Status checked on 2 January 2027. Tracking issue: [#1013](https://git.hybrowlabs.com/chatnext-plm/main/issues/1013).

This document covers the public application and both private CAD repositories. It does not certify production readiness or authorize VM deletion.

## Delivered application

The public app runs on Frappe and ERPNext v16. The current README replaces the original v15 target.

| Capability | Delivered behavior | Evidence |
| --- | --- | --- |
| Parts and BOMs | Revisions, release controls, variants, multi-level BOMs, cycles, where-used and comparison | [README](../README.md), [data model](02-data-model.md) |
| Engineering changes | Requests, change orders, approval routing, frozen submitted changes, impact and release | [User guide](08-user-guide.md), [1.1.0 notes](releases/v1.1.0.md) |
| Controlled documents | Versions, check-out/check-in, release, obsolescence and restricted supplier shares | [User guide](08-user-guide.md) |
| ERPNext integration | Release sync, retry, drift checks, adoption, stock and production impact | [Mapping](06-frappe-mapping.md), [1.1.0 notes](releases/v1.1.0.md) |
| Nine personas | Role fixtures, Workspaces, Studio pages, permission-checked APIs and role home pages | [Personas](07-personas-and-studio.md) |
| Setup | Setup profiles, sample records, invitations, background adoption and first-change practice | [First hour](15-your-first-hour.md), PRs [824](https://git.hybrowlabs.com/chatnext-plm/main/pulls/824) and [827](https://git.hybrowlabs.com/chatnext-plm/main/pulls/827) |
| CAD server APIs | Sign-in, registration, status, locks, check-in, assembly BOM, search, structure, download, revise and neutral copies | [Connector guide](15-solidworks-connector.md), PR [994](https://git.hybrowlabs.com/chatnext-plm/main/pulls/994) |

The server connector is off by default. Server APIs do not mean that the Windows add-in is ready.

## Repository boundaries and release heads

Use the existing Gitea repositories. Do not copy private source or private specifications into public main.

| Repository or ref | Verified head | Meaning |
| --- | --- | --- |
| `chatnext-plm/main`, `main` before this documentation PR | `02be89e6a53a61fcd06e3f3004370317bc664519` | Delivered application and corrected release notes |
| `chatnext-plm/main`, tag `v1.1.0` | `a6139708095f313252d243ead244d6d0ffe68789` | Published 1.1.0, including the connector server |
| `chatnext-plm/main`, `release` | `a97c72d2d8a7c6d162a5f9ab2ae115eed492d02a` | Release-generated material, including screenshots |
| `chatnext-plm/main`, `deploy` | `9ed14b8cfbfcedc6b41e3779693da83a7fb4dd89` | Deployment ref, not proof of the hosted site's installed version |
| Private `chatnext-plm/chatnext_plm_cad`, `main` | `e35fbc7746ea6caa18a8a8f6150a9ee6a7855841` | Historical private server repository |
| Private `chatnext-plm/chatnext-plm-solidworks`, `main` | `88de3d7efa6e486a4efae2d86f4950ec34c50948` | Private add-in specification and plan |
| Private `chatnext-plm/chatnext-plm-solidworks`, `feat/test-addin` | `5ea83ad1d997d8a64546209f2b86d69e599d559f` | Open PR 6, unproved Windows prototype |
| Private `chatnext-plm/chatnext_plm_cad`, `wip/worker2-closeout-tools` | `b29deaae9dcf54641b2c71596d31804a03facf93` | Untested, sanitized local helper archive, not product code |

The server implementation moved into public main with the owner's permission. The private server repository remains historical evidence. Do not merge its old branches into the public app.

The private `chatnext-plm/chatnext-plm-solidworks` repository contains the proprietary C# add-in work. Its PR 6 is a test prototype, not a released plugin. It needs independent code review and a test on Windows with SolidWorks. The planned production commands and installer remain unfinished. Use that repository's issues and `docs/proof-test.md` for the test procedure. Preserve private access controls.

## Test evidence and failures

| Scope | Result | Evidence and limits |
| --- | --- | --- |
| Public main `02be89e6` | CI test passed | [Run 5052](https://git.hybrowlabs.com/chatnext-plm/main/actions/runs/5052), checked again on 2 January |
| Public main `02be89e6` | Release-cut check passed | [Run 5051](https://git.hybrowlabs.com/chatnext-plm/main/actions/runs/5051). Release job skipped as expected |
| Connector integration before merge | 3,095 tests passed, 1 skipped | Local plain-Python suite at the combined integration head. Ruff passed. This does not replace site tests |
| Connector check-in/open/revise on v16 | 31 site tests passed | Worker4 reported 17 check-in, 5 open and 9 revise tests at `846b41ca`. Earlier connector tests ran at earlier heads |
| 1.1.0 release | Site check passed, deploy failed | [Run 5027](https://git.hybrowlabs.com/chatnext-plm/main/actions/runs/5027). Frappe Cloud answered HTTP 401 |
| Windows add-in | Not proved in SolidWorks | Stand-in compilation and unit tests do not prove COM registration, menus, real assembly reading or Windows sign-in |

The test stub does not evaluate real Frappe permissions, Workflow or database locking. See [tests/README.md](../tests/README.md).

Run the public checks from a clean checkout:

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.txt
sh scripts/check.sh
```

Use the live v16 bench gate in issue [110](https://git.hybrowlabs.com/chatnext-plm/main/issues/110) before merging application changes. Keep protected workflow files unchanged.

## Future roadmap

No new feature work belongs in this closeout. Resume only after the owner chooses a new scope.

| Priority | Work | Dependency or acceptance evidence |
| --- | --- | --- |
| P0 | Repair hosted deployment, issue [1012](https://git.hybrowlabs.com/chatnext-plm/main/issues/1012) | An administrator checks the deployment credential, reruns deployment and verifies the installed version. Never put credentials in Git |
| P0 | Complete remote preservation and decide raw-study retention, issue [1013](https://git.hybrowlabs.com/chatnext-plm/main/issues/1013) | Verify both workers' remote heads. Keep the VM until excluded evidence has an approved retention decision |
| P1 | Prove the Windows prototype | A person with SolidWorks, Windows and a v16 test site follows private `docs/proof-test.md`. An independent reviewer checks private PR 6 |
| P1 | Prove the first-hour guide, issue [796](https://git.hybrowlabs.com/chatnext-plm/main/issues/796) | A person unfamiliar with the app completes the guide on a clean site. Parent issue 784 remains open |
| P1 | Plan production add-in commands and installer | Follow the prototype proof. Track scope in private issues 2, 3 and 4. Do not label the prototype usable |
| P1 | Finish release-screen and sidebar acceptance | Review issues 541, 504 and parent 453 against the documented mock-ups on a real site |
| P2 | Finish shared layout review | Review issue 542. Keep remaining defects separate from completed page fixes |
| P2 | Resolve phone toast overlap, issue 959 | Requires Studio using frappe-ui 1.3.0 or later. Retest phone navigation after upgrade |
| P2 | Repair CI scheduling and release workflow copy | Admin issues 595, 522 and 470. PR 545 cannot change protected workflow paths |
| Owner scope | Spreadsheet adoption and Frappe Cloud install packaging | Issues 794 and 795 are reserved for the product manager. Do not start them without reassignment |
| Ongoing | Release and live-site review | Issues 490, 460, 426 and 572. Bring reviewed release screenshots into main through a PR |

Issue 47 still tracks v16 install support acceptance. The README's current version requirement does not close that acceptance task.

## Install, deploy and recover

### Restore the source

1. Clone `chatnext-plm/main` from the team's Gitea server.
2. Fetch all branches and tags.
3. Check out `v1.1.0` for the published release, or an explicitly reviewed main commit.
4. Install development dependencies and run the checks above.
5. Clone each private repository separately if your role requires it.
6. Keep private archives out of public remotes.

WIP branches are preservation copies only. Do not deploy or merge them without a new review and tests.

### Install on a site

Use ERPNext v16 and Frappe 16.60.0 or later on `version-16`. Complete the ERPNext setup wizard first.

```sh
bench get-app https://git.hybrowlabs.com/chatnext-plm/main.git
bench --site <site> install-app chatnext_plm
bench build --app chatnext_plm
```

The app has no required environment variables. Set business options in **PLM Settings**. Keep workers, Redis and the scheduler running. Follow [Your first hour](15-your-first-hour.md).

For updates, back up the database and public/private files before migration. Save the site configuration and encryption key in approved secret storage. Read the [1.1.0 migration notes](releases/v1.1.0.md) before changing records.

After updating the app, run `bench --site <site> migrate` and `bench build --app chatnext_plm`. Verify `/plm/sync`, one release, permissions and background jobs.

If installation stopped halfway, retry `install-app` first. Do not run `migrate` first. See the README's install warning.

### Hosted deployment

The release pipeline tags releases and attempts Frappe Cloud deployment. Publication of 1.1.0 succeeded, but deployment failed with HTTP 401. Do not claim the hosted site runs 1.1.0 until an administrator verifies it.

An administrator must inspect the protected deployment credential and rerun the approved pipeline. Do not bypass release review or commit a replacement credential. Changes after an existing tag require a new release branch, not a moved tag.

### Recover a site

1. Stop application writes and background jobs under the site's operations procedure.
2. Restore a matched database backup, public files and private files with the supported bench restore procedure.
3. Restore the matching site configuration and encryption key from approved secret storage.
4. Restore the same Frappe, ERPNext and app versions as the backup.
5. Run migration and build only under the recovery procedure for those versions.
6. Verify authentication, permissions, document downloads, release sync and scheduler jobs before reopening writes.

A Git checkout is not a database backup. No database or secret backup is included in these repositories. This closeout did not perform a restore drill.

## Worker4 preservation inventory

Worker4 inspected 60 worktrees or clones in 18 Git stores. Their preservation evidence is in [issue 1013](https://git.hybrowlabs.com/chatnext-plm/main/issues/1013#issuecomment-36212).

- Nine historical public branch heads are verified under `wip/archive-worker4-20270102/*`.
- Another 91 abandoned rehearsal, stash and rebase tips are verified under `wip/archive-worker4-orphan-20270102/<hash>`.
- Private CAD model WIP and four private orphan tips remain in the private repository.
- Private CAD draft PR 11 preserves recovery notes, 16 helpers, five framework patches and manifests.
- Its branch is `wip/archive-worker4-closeout-20270102`, verified head `7df423fa764886f95b036690acfc409a8f0e56b1`.
- Worker4 reports its checks passed: 49 tests and 92% coverage. These tests do not certify the Windows add-in.
- Public probes are preserved on `wip/archive-worker4-probes-20270102`, head `4dd413ddae1f0bb7553acc71589807e348096675`, draft PR 1015.
- Worker4 reports the public archive full check passed: 3,095 tests, one skipped, 91% coverage, and clean UI, Ruff and quality gates.
- Worker4 verified hashes for 926 public helper texts and 16 private helper texts against their manifests. No local-only source remains on their VM.
- Both archive PRs remain drafts and must not merge. Combined handover CI and the raw-study retention decision still block overall archive readiness.
- An empty private add-in access-check commit `719432c5d441248a9bca7dcbd2fdeb808d7b1d3c` is preserved on a private orphan WIP branch.

Public archive index at the preserved commit:

- [README and exclusions](https://git.hybrowlabs.com/chatnext-plm/main/src/commit/4dd413ddae1f0bb7553acc71589807e348096675/archive/worker4-20270102/README.md)
- [Named branch heads](https://git.hybrowlabs.com/chatnext-plm/main/src/commit/4dd413ddae1f0bb7553acc71589807e348096675/archive/worker4-20270102/preserved-heads.json)
- [Orphan commit heads](https://git.hybrowlabs.com/chatnext-plm/main/src/commit/4dd413ddae1f0bb7553acc71589807e348096675/archive/worker4-20270102/orphan-heads.json)
- [Loose-file manifest](https://git.hybrowlabs.com/chatnext-plm/main/src/commit/4dd413ddae1f0bb7553acc71589807e348096675/archive/worker4-20270102/files.json)

Runtime credentials, databases, dependencies, generated responses and caches are excluded. The private recovery supplement lists those exclusions and the restoration limits. Do not copy it into public main.

## Worker2 preservation inventory

Worker2 inspected 23 existing Git worktrees across `/work`, `/tmp` and home. All were clean except an abandoned integration review in `/work/w824`. No ordinary branch commits were missing from fetched remote refs. Additional detached and bundle-only review commits needed preservation.

The following branches were pushed to public main and verified with `git ls-remote`. They are historical WIP, not release candidates.

| Branch under `wip/worker2-` | Head |
| --- | --- |
| `closeout-integration` | `929f9a5284ec51a283f1183936c149e7b4181a31` |
| `review-958` | `309380d4146bdacf62505194e61b253257f18087` |
| `review-963` | `655ed597641e081c3cb3f6fcfdf403bfc2bfcaee` |
| `review-notifications` | `6b697fdb9aac40df06eac17f8881e023d4ff774b` |
| `bundle-batch-ui-3` | `1f1374726691fe5d6b0c3888bd1a2430dee3bd86` |
| `bundle-rev519` | `847582366d9e1437a39aa06e8cc95c1fa54551c5` |
| `bundle-rev525` | `94d2653276d3784119e2a1e9c1866b21094b216b` |
| `bundle-rev527` | `07b16e378c89442273b7f0ecc651c971ee411255` |
| `bundle-scratch` | `0cb180011b804f962d8f96b537a49694e6a49187` |
| `bundle-trial-keep` | `f02252e1eb230bf84bbdcc17e670fdb888e07d5f` |
| `unreachable-review-history` | `0277f3b52454a8caffda213a8a8813b1eece83da` |

The last branch retains 209 abandoned Git commits through 78 parent tips. Its tree equals the delivered main tree. Do not merge it.

The private helper archive contains 484 sanitized helper files plus a README and manifest. Its manifest records original paths and hashes. Read it before using a helper. It is not tested product code.

Local-only files remain in these categories:

- Credentials, environment files and browser state. Never commit them. Transfer necessary secrets through the owner's approved secret store.
- Raw vendor study material under `~/w2-study`. Never commit it. The original written study is on private SolidWorks issue 5.
- Installed dependencies, framework downloads, caches and package files. Recreate these from documented requirements.
- Synthetic screenshots and temporary logs. Relevant results were attached to issues and PRs. Local copies are not authoritative release evidence.
- Old source snapshots and mutation trees. `/tmp/keep` files match existing Git blobs. Other copied trees contain historical code or deliberate test mutations.

**Worker2 is not READY FOR ARCHIVE while the handover review and raw-study retention decision remain open.** No VM deletion or unrelated project change is part of this work.

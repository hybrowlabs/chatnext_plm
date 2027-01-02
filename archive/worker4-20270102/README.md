# Worker4 historical probe archive

This WIP branch preserves local work before VM closeout on January 2, 2027.
It is not a release, supported test suite, or request to merge these probes into main.
The authoritative project handover is maintained by worker2 under issue #1013.

## Contents

`loose/` contains 926 historical scripts, patching drafts, synthetic site probes, and review notes.
Each filename ends in `.txt` to prevent accidental execution or test collection.
`files.json` records the original path, original hash, archive path, and archived hash.
Fixed local bench passwords were replaced with `ARCHIVE_PASSWORD_REQUIRED`.
The probes refer to disposable sites and obsolete paths. Do not run them against production.

Private CAD helpers and local framework adaptations are preserved separately in the private CAD repository.
No private specification, credentials, database, dependency folders, screenshots, or runtime site files belong here.
The private extracted source matched existing private Git blobs and did not need another copy.

## Evidence

The public CAD stack merged through PR #994 at a6139708095f313252d243ead244d6d0ffe68789.
The full check on its reviewed head 846b41ca455b6f9c087eb02ba710bce6ebf5405d passed: 3095 tests, one skipped.
Three v16 site modules passed on that head: check-in 17 tests, open 5 tests, revise 9 tests.
The throwaway site was removed. MariaDB and Redis were stopped afterward.
Corrected release notes merged through PR #1011 on main 02be89e6a53a61fcd06e3f3004370317bc664519.

Nine historical review heads are preserved under `wip/archive-worker4-20270102/*`.
Those heads are not new finished functionality and must not be merged without review and checks.

## Restore

1. Clone the public repository from the existing Gitea service.
2. Fetch this branch and inspect `files.json`.
3. Read the desired text file before extracting it outside the application tree.
4. Replace paths and supply fresh synthetic credentials through the environment.
5. Use the main repository setup documentation for a supported installation.

Do not restore the old bench by copying a database or local credentials.
Hosted deployment failed with HTTP 401 in issue #1012. Successful production deployment remains unverified.

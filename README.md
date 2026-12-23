# Chatnext PLM

Product lifecycle management for ERPNext: know which revision of an item, bill of materials or
document is current, what a change affects, and who approved it. Built only on Frappe and ERPNext
primitives.

Target: Frappe and ERPNext v16. Licence: AGPL-3.0-or-later.

**Status:** first build. The suite runs without a site; several behaviours have not been checked on
a real bench (see [Known limits](#known-limits)).

Contents: [Features](#features) · [How it works](#how-it-works) · [Requirements](#requirements) ·
[Install](#install) · [Configuration](#configuration) · [Usage](#usage) ·
[Development](#development) · [Known limits](#known-limits) ·
[Licence and support](#licence-and-support)

## Features

- **Item and BOM revisions** with lettered revisions, one Released revision per item and
  cycle detection in BOMs.
- **Engineering changes** (change request through to order, as one PLM ECO record): affected items,
  impact analysis against open Work Orders and stock, role-based approvals, release.
- **Controlled documents** with check-out, check-in and version history.
- **CAD preview** for STL, OBJ, DXF, STEP and GLB files ([details](docs/09-cad.md)).
- **ERPNext sync** of released records to Item and BOM, with a log, retries and a daily drift check.
- **Persona home pages** in Frappe Studio, with role-based landing.
- **Supplier access** limited to Released documents shared with that supplier.
- **Reports:** PLM Where Used, PLM BOM Compare, PLM Open ECOs, PLM ECO History and
  PLM Superseded BOM Work Orders.

## How it works

```mermaid
flowchart LR
    subgraph PLM["Chatnext PLM"]
        DOC[PLM Document] --- REV[PLM Item Revision]
        REV --- BOM[PLM BOM]
        ECO[PLM ECO] -->|release| REV
        ECO -->|release| BOM
    end
    subgraph ERP["ERPNext"]
        ITEM[Item]
        EBOM[BOM]
        WO[Work Order and Stock]
    end
    REV -->|sync on release| ITEM
    BOM -->|sync on release| EBOM
    WO -.->|impact analysis| ECO
```

Item revision lifecycle:

```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> InReview: Submit for Review
    InReview --> Draft: Return to Draft
    InReview --> Released: Release
    Released --> Obsolete: Obsolete
    Draft --> Cancelled: Cancel
    InReview --> Cancelled: Cancel
    state "In Review" as InReview
```

Change order lifecycle:

```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> InApproval: Submit for Approval
    InApproval --> Approved: Approve
    InApproval --> Rejected: Reject
    Rejected --> Draft: Reopen
    Approved --> Released: Release
    Draft --> Cancelled: Cancel
    InApproval --> Cancelled: Cancel
    Approved --> Cancelled: Cancel
    state "In Approval" as InApproval
```

Rules live in `chatnext_plm/logic/`, which does not import Frappe; controllers, APIs, reports and
jobs call it. The specifications are in `docs/`: [overview](docs/00-overview.md),
[functions](docs/01-functional-spec.md), [data model](docs/02-data-model.md),
[ERPNext integration](docs/03-erpnext-integration.md),
[mapping to Frappe primitives](docs/06-frappe-mapping.md) and
[personas](docs/07-personas-and-studio.md).

## Requirements

- ERPNext v16 (`required_apps`).
- Frappe 16.60.0 or later on `version-16`. The persona pages in `studio/` are Frappe Studio pages,
  and Frappe Studio is part of the framework (`frappe.studio`) from 16.60.0, so there is no separate
  Studio app or branch to fetch. Installing with the standalone `studio` app has not been tested.
- Python 3.10 or later, and whatever your Frappe version itself requires.
- The CAD viewers need the JavaScript packages pinned in [package.json](package.json).

## Install

On a bench that already has ERPNext v16:

    bench get-app https://git.hybrowlabs.com/chatnext-plm/chatnext-plm
    bench --site <site> install-app chatnext_plm
    bench --site <site> migrate
    bench build --app chatnext_plm

If an install stops half way, Frappe may already list the app as installed while roles, workflows,
jobs or dashboards are missing. Update the app, then run
`bench --site <site> install-app chatnext_plm --force` and `migrate` again. This recovery path has
not been tested on a bench.

## Configuration

Give users their roles. Each role has a home page under `/plm/`.

| Role | For |
| --- | --- |
| PLM Engineer | Creates and revises items, BOMs, documents and changes |
| PLM Approver | Reviews and approves changes |
| PLM Manager | Releases, unblocks approvals, adopts ERPNext data |
| PLM Planner | Sees released data and Work Order impact |
| PLM Quality Manager | Approves quality-relevant changes |
| PLM Document Controller | Manages document versions and locks |
| PLM Supplier | External; sees only what is shared with them |
| PLM Viewer | Read-only |
| PLM Administrator | Settings and sync health |
| PLM Sync | Technical role for synchronisation; do not give it to people |

**PLM Settings** holds:

| Setting | Default |
| --- | --- |
| Stale Check-out After (days) | 7 |
| Approval Reminder After (days) | 3 |
| Copy PLM Managers on Stale Check-out Reminders | off |
| Sync Released Records to ERPNext | on |

The app reads no environment variables. Each **PLM ECO Type** sets the approver roles, whether
impact analysis is required before release, and whether an approved change releases automatically.

## Usage

1. Create a **PLM Item Revision** (`PN-0001` gets revision `A`, record `PN-0001-A`), submit it for
   review and have a manager release it.
2. Build a **PLM BOM** for it. *PLM Where Used* shows which parents use a component, for example
   a `Level` of 1 for a direct parent with the `Path` from the component upwards.
3. To change something released, raise a **PLM ECO**, list the affected revisions and BOMs, press
   **Refresh Impact** and submit it for approval. Changing the affected items of a Draft ECO clears
   the stored summary, so refresh it again.
4. To bring existing ERPNext data under PLM control, a PLM Manager or Administrator calls
   `chatnext_plm.integration.adopt.adopt_existing`; it is a dry run unless `dry_run=0`.

Demo data is synthetic. In `bench --site <site> console`, on a test site only:

    from chatnext_plm.demo.synthetic import load
    load(frappe)
    frappe.db.commit()

The full walk-through is the [user guide](docs/08-user-guide.md).

## Development

No bench or site is needed for the tests (Python 3.10 or later; the form script tests also use
`node` and are skipped without it):

    python3 -m venv .venv && . .venv/bin/activate
    pip install -r requirements-dev.txt
    sh scripts/check.sh

Tests come first and coverage must stay at 70% or more; see [CONTRIBUTING.md](CONTRIBUTING.md) and
[tests/README.md](tests/README.md). To change a Studio page, edit
`chatnext_plm/logic/studio_pages.py`, bump `MODIFIED` and run `python scripts/build_studio.py`.
To contribute, open an issue, branch from `main` and send one pull request per issue.

## Known limits

- Not checked on a real bench: the items listed in [tests/README.md](tests/README.md), and in
  particular Frappe Cloud installs, the **Refresh Impact** button and the OBJ and GLB previews.
- Native formats of proprietary CAD systems and binary DXF are not supported, and Items or BOMs
  are not created from a STEP assembly.
- There are no screenshots yet.
- Open decisions are listed in [docs/05-open-questions.md](docs/05-open-questions.md).

## Licence and support

AGPL-3.0-or-later; see [LICENSE](LICENSE). Maintained by Hybrowlabs. Report problems as issues on
the repository, with the Frappe and ERPNext versions, the commit installed and the full traceback.
Report security problems to the maintainers privately, not in an issue.

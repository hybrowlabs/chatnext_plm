# 04 – Roadmap and backlog

Priority: P0 = must for the milestone, P1 = should, P2 = could. Each backlog item is also a Gitea issue titled `[Mx][Pn] ...`. Scope assumptions: 00-overview and 05-open-questions.

## Milestones

Status is one of **Done**, **In progress** or **Not started**. Done means merged to `main` with tests; it does not mean every behaviour has been tried on a live site.

| Milestone | Scope | Status | Remaining |
|---|---|---|---|
| M0 | Foundations: app scaffold, CI, roles, permissions, test data generator | In progress | A lint step in the checks (B1) |
| M1 | Revision control: PLM Item Revision, naming, lifecycle states, PLM Document with versioned files | Done | — |
| M2 | BOM management: PLM BOM with multi-level lines, compare, where-used | Done | — |
| M3 | Change management: PLM ECO, approval workflow, impact analysis, release | Done | — |
| M4 | ERPNext sync: Item and BOM release sync, drift checks, retry, sync log | Done | — |
| M5 | Polish and reporting: dashboards, adoption of existing data, variants, audit export | Done | — |
| M6 | Custom UI: own screens for seven roles, desktop and phone | In progress | Follow-up mock-ups (3D view, BOM comparison), APIs per role, the role screens (the side bar and shared part page are built) |

## Prioritised backlog

| ID | Milestone | Pri | Item | Status |
|---|---|---|---|---|
| B1 | M0 | P0 | Scaffold Frappe app, packaging, lint and test CI | In progress |
| B2 | M0 | P0 | Roles and permission matrix (Engineer, Approver, PLM Manager, PLM Sync, Viewer) | Done |
| B3 | M0 | P1 | Synthetic data generator for tests and demos | Done |
| B4 | M1 | P0 | PLM Item Revision DocType with naming series and lifecycle states | Done |
| B5 | M1 | P0 | PLM Document DocType with file versioning and check-out/check-in | Done |
| B6 | M1 | P1 | Revision history view and revision compare | Done |
| B7 | M2 | P0 | PLM BOM DocType with child lines and multi-level explosion | Done |
| B8 | M2 | P0 | Where-used report | Done |
| B9 | M2 | P1 | BOM compare between revisions | Done |
| B10 | M3 | P0 | PLM ECO DocType with type, reason, affected items | Done |
| B11 | M3 | P0 | Approval workflow with configurable approver roles | Done |
| B12 | M3 | P1 | ECO impact analysis from ERPNext Work Orders and stock | Done |
| B13 | M3 | P1 | Notifications and assignments for approvers | Done |
| B14 | M4 | P0 | Item sync on release (create/update/disable) | Done |
| B15 | M4 | P0 | BOM sync on release, with default-BOM switch | Done |
| B16 | M4 | P0 | Custom-field fixtures and edit guards on ERPNext Item/BOM | Done |
| B17 | M4 | P1 | Async sync queue, retry and PLM Sync Log | Done |
| B18 | M4 | P1 | Daily drift check between PLM and ERPNext | Done |
| B19 | M5 | P1 | Dashboards: ECOs by state, aging approvals | Done |
| B20 | M5 | P2 | Adopt existing ERPNext Items/BOMs into PLM | Done |
| B21 | M5 | P2 | Variants support | Done |
| B22 | M5 | P2 | Export / audit report for ECO history | Done |
| B23 | M6 | P0 | Mock-ups for the seven roles, reviewed by the owner | In progress |
| B24 | M6 | P0 | Server APIs the role screens need | In progress |
| B25 | M6 | P0 | Role screens, desktop and phone | In progress |

## Dependencies

B1 precedes everything. B4 → B7 → B10 → B14/B15. B2 precedes B11. B16 precedes B14.

## Progress log

Every pull request adds `docs/progress/<issue>.md`, one line `M<n>: what changed`, and updates the statuses above when they change. A test fails if a change brings no such file. See [docs/progress](progress/).

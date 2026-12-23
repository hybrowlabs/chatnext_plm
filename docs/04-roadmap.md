# 04 – Roadmap and backlog

Priority: P0 = must for the milestone, P1 = should, P2 = could. Each backlog item is also a Gitea issue titled `[Mx][Pn] ...`. Scope assumptions: 00-overview and 05-open-questions.

## Milestones

- **M0 – Foundations**: app scaffold, CI, roles, permissions, test data generator.
- **M1 – Revision control**: PLM Item Revision, naming, lifecycle states, PLM Document with versioned files.
- **M2 – BOM management**: PLM BOM with multi-level lines, compare, where-used.
- **M3 – Change management**: PLM ECO, approval workflow, impact analysis, release.
- **M4 – ERPNext sync**: Item and BOM release sync, drift checks, retry, sync log.
- **M5 – Polish and reporting**: dashboards, adoption of existing data, variants, audit export.

## Prioritised backlog

| ID | Milestone | Pri | Item |
|---|---|---|---|
| B1 | M0 | P0 | Scaffold Frappe app, packaging, lint and test CI |
| B2 | M0 | P0 | Roles and permission matrix (Engineer, Approver, PLM Manager, PLM Sync, Viewer) |
| B3 | M0 | P1 | Synthetic data generator for tests and demos |
| B4 | M1 | P0 | PLM Item Revision DocType with naming series and lifecycle states |
| B5 | M1 | P0 | PLM Document DocType with file versioning and check-out/check-in |
| B6 | M1 | P1 | Revision history view and revision compare |
| B7 | M2 | P0 | PLM BOM DocType with child lines and multi-level explosion |
| B8 | M2 | P0 | Where-used report |
| B9 | M2 | P1 | BOM compare between revisions |
| B10 | M3 | P0 | PLM ECO DocType with type, reason, affected items |
| B11 | M3 | P0 | Approval workflow with configurable approver roles |
| B12 | M3 | P1 | ECO impact analysis from ERPNext Work Orders and stock |
| B13 | M3 | P1 | Notifications and assignments for approvers |
| B14 | M4 | P0 | Item sync on release (create/update/disable) |
| B15 | M4 | P0 | BOM sync on release, with default-BOM switch |
| B16 | M4 | P0 | Custom-field fixtures and edit guards on ERPNext Item/BOM |
| B17 | M4 | P1 | Async sync queue, retry and PLM Sync Log |
| B18 | M4 | P1 | Daily drift check between PLM and ERPNext |
| B19 | M5 | P1 | Dashboards: ECOs by state, aging approvals |
| B20 | M5 | P2 | Adopt existing ERPNext Items/BOMs into PLM |
| B21 | M5 | P2 | Variants support |
| B22 | M5 | P2 | Export / audit report for ECO history |

## Dependencies

B1 precedes everything. B4 → B7 → B10 → B14/B15. B2 precedes B11. B16 precedes B14.

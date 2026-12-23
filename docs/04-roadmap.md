# Chatnext PLM — Roadmap and Backlog

Priorities: P0 must-have for v1, P1 important, P2 nice-to-have. Each backlog item is a Gitea issue (numbers filled in after creation; see the issue tracker, label-free titles prefixed `[BL-n]`).

## Milestones
- **M0 Foundations**: app skeleton, roles, PLM Settings, CI, fixtures. (BL-1, BL-2)
- **M1 Items and revisions**: PLM Item, Item Revision, lifecycle workflow, immutability. (BL-3, BL-4)
- **M2 BOMs**: PLM BOM, lines, cycle check, where-used, compare. (BL-5, BL-6)
- **M3 Documents**: versions, check-out/in, links. (BL-7)
- **M4 Change control**: ECO, approvals, implementation. (BL-8, BL-9)
- **M5 ERPNext release**: sync Item/BOM, logs, retry, edit blocking. (BL-10, BL-11)
- **M6 Reporting and hardening**: reports, audit, permissions tests, docs. (BL-12, BL-13, BL-14)

## Backlog
| ID | Title | Priority | Milestone |
|---|---|---|---|
| BL-1 | App skeleton, roles, hooks, CI test command | P0 | M0 |
| BL-2 | PLM Settings single doctype | P0 | M0 |
| BL-3 | PLM Item and PLM Item Revision doctypes + lifecycle workflow | P0 | M1 |
| BL-4 | Released-record immutability and permission matrix | P0 | M1 |
| BL-5 | PLM BOM and BOM Line with cycle validation | P0 | M2 |
| BL-6 | Where-used report and BOM comparison view | P1 | M2 |
| BL-7 | PLM Document: versions, check-out/check-in, hash | P0 | M3 |
| BL-8 | PLM ECO doctype, affected items, workflow | P0 | M4 |
| BL-9 | ECO approvals (roles, optional Approval Matrix) and implementation | P0 | M4 |
| BL-10 | Release sync to ERPNext Item and BOM (idempotent, queued) | P0 | M5 |
| BL-11 | Sync log, retry job, ERPNext edit blocking for PLM-managed fields | P1 | M5 |
| BL-12 | Open ECO and superseded-BOM Work Order reports | P1 | M6 |
| BL-13 | Notifications and stale check-out reminders | P2 | M6 |
| BL-14 | Test suite with synthetic data, user guide | P1 | M6 |

Order of work follows milestones; BL-1 blocks everything, BL-3 blocks BL-5/7/8, BL-8 blocks BL-9, BL-9 and BL-5 block BL-10.

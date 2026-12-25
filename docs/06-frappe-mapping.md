# 06 – Feature to Frappe / ERPNext mapping

Every Chatnext PLM feature is built from stock Frappe or ERPNext primitives. Nothing outside the Frappe/ERPNext stack is used. The right-hand column says where ERPNext already covers the need and what PLM adds.

| Feature | Frappe / ERPNext primitive | ERPNext already covers? | What PLM adds |
|---|---|---|---|
| Item master | ERPNext `Item` | Yes: item_code, group, UOM, disabled flag | `plm_*` custom fields (fixtures), edit guards, link to `PLM Item Revision` |
| Item revisions | DocType `PLM Item Revision`, naming via `autoname`, `track_changes` | No (Item has no revision history) | Revision label sequencing (framework-free module `revision.py`), lifecycle state, single Released revision per part |
| Revision history and compare | `Version` log, whitelisted method, Script Report | Partly (Version log on Item) | Field-level diff between two revisions |
| BOM | ERPNext `BOM` (multi-level, default/active flags) | Yes, for execution | `PLM BOM` with engineering state and revision; release pushes a submitted ERPNext BOM |
| BOM explosion | whitelisted method over `PLM BOM Line` | Yes (BOM Explosion Item) for ERPNext BOMs | Same for unreleased PLM BOMs; cycle detection |
| BOM compare | Script Report `BOM Compare` | No | Added / removed / changed lines between two PLM BOMs |
| Where-used | Script Report `PLM Where Used` | Partly (BOM "where used" report, ERPNext BOMs only) | Multi-level traversal across PLM BOMs including drafts |
| Documents and check-out/check-in | DocType `PLM Document` with child `PLM Document Version`, `File` attachments, whitelisted `check_out` / `check_in` | `File` attachments only, no locking | Lock owner, version counter, version list |
| ECR / ECO | DocTypes `PLM ECO`, `PLM ECO Type`, child tables | No | Affected items, type-specific approvers, impact summary, release step |
| Approval workflow | Frappe `Workflow` (fixture) plus `PLM ECO Approval` rows | Generic Workflow engine exists | Roles per ECO type, release as system transition via `doc_events` |
| Impact analysis | whitelisted method reading `Work Order`, `Bin` | Data exists | Aggregated open-WO and stock view on the ECO |
| Release sync | `doc_events` `on_update_after_submit` / state change, `frappe.enqueue`, `PLM Sync Log` | ERPNext Item and BOM are the targets | Idempotent create/update, default-BOM switch, retry |
| Drift check | scheduler event (`daily`) | No | Compare PLM links to ERPNext state |
| Notifications and to-dos | `Notification` fixtures, `assign_to`, `ToDo` | Yes (engine) | Templates and rules for approvers |
| Roles and permissions | `Role` fixtures, DocPerm, permission query conditions, `has_permission` hook | Engine only | Persona roles, field-level permlevels, supplier restriction |
| Dashboards | `Number Card`, `Dashboard Chart`, `Dashboard` fixtures | Engine only | ECOs by state, approval ageing, released vs draft |
| Workspaces | `Workspace` JSON per persona | Engine only | Shortcuts, cards, charts per persona |
| Persona UI | Exported Frappe Studio app (`studio/plm/`) calling whitelisted methods | No | See docs/07 |
| Landing page by role | `role_home_page` hook | Engine only | Role to Studio page or workspace route |
| Audit | `track_changes`, `Version`, `Activity Log` | Yes | Enabled on all PLM DocTypes |
| Guided first change and practice mode | Studio page `/plm/first-change`, whitelisted methods in `api/first_change.py`, `practice_mode` Check on PLM Settings, `practice` Check on PLM ECO Approval; the rule is in `chatnext_plm/practice.py` | n/a | Off by default; the author of a change may approve it only when every record in it is sample data |
| Sample data | plain Python generator using `frappe.get_doc`; `is_sample` Check field, `before_validate` doc_event, whitelisted methods in `api/samples.py`, buttons on PLM Settings | n/a | Synthetic data only; removal deletes marked records only |
| Install / upgrade | `after_install`, `patches.txt`, fixtures | Engine only | Roles, custom fields, workflows, workspaces |

## Where logic lives

Business rules (revision numbering, cycle detection, where-used traversal, BOM diff, approval routing, state machines) are written as framework-free Python in `chatnext_plm/logic/`. Controllers and whitelisted methods are thin wrappers. This keeps the rules unit-testable without a site.

## Not used

No external services, no non-Frappe front end, no extra databases. Studio pages are data (exported JSON) calling whitelisted methods.

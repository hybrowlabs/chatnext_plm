# Chatnext PLM — Overview

Status: draft (spec-only phase). No product code exists yet. This is original
text; no code or wording is taken from OdooPLM, Odoo PLM, Cascadia-App or any
other project (licence decision pending, see `05-open-questions.md`).

## 1. What it is
Chatnext PLM is a Frappe app for product lifecycle management. It keeps the
engineering view of a product (revisions, engineering BOMs, drawings and
files, change orders, approvals) and publishes released data to ERPNext
(Item, BOM, Work Order, Stock) so manufacturing only ever consumes approved data.

## 2. Scope of v1
1. Revision-controlled engineering items (`PLM Item`, `PLM Item Revision`) with
   a lifecycle: Draft -> In Review -> Released -> Obsolete.
2. Engineering BOMs (`PLM BOM`) with revisions, effectivity dates, where-used
   and BOM comparison.
3. Document control (`PLM Document`): file versioning, check-out/check-in lock,
   links to items and ECOs.
4. Engineering Change Orders (`PLM ECO`) with affected items, approval workflow,
   and implementation (releasing new revisions, obsoleting old).
5. Approvals through Frappe Workflow, with e-signature-style audit trail
   (user, time, comment).
6. One-way release from PLM to ERPNext: create/update Item and BOM; block
   edits in ERPNext of PLM-managed fields.
7. Roles/permissions, audit log, basic reports (where-used, open ECOs, BOM diff).

## 3. Users and roles
| Role | Does |
|---|---|
| PLM User | Read released data, search, view where-used. |
| PLM Engineer | Create/edit drafts of items, BOMs, documents; raise ECOs; check files out/in. |
| PLM Reviewer | Approve or reject steps in review workflows. |
| PLM Change Manager | Owns ECOs: assigns approvers, schedules and implements changes. |
| PLM Manager | Configures settings, lifecycle states, numbering, approval matrices. |
| Manufacturing / Stock User (ERPNext) | Consumes synced Items/BOMs; no PLM write access. |
| System Manager | Installation and technical administration. |

## 4. Out of scope for v1
- CAD authoring-tool plug-ins (SolidWorks, AutoCAD, etc.) and CAD-specific
  assembly structure extraction; only generic file upload is supported.
- Two-way sync: ERPNext does not push Item/BOM edits back into PLM.
- Simulation, requirements management, quality/CAPA, supplier collaboration portal.
- Multi-site vault replication, 3D viewers, PDF stamping/redlining.
- Cost roll-up beyond what ERPNext BOM costing already does.
- Migration of data from other PLM systems.

## 5. Principles
- ERPNext is the system of record for manufacturing; PLM is the system of record
  for engineering definition and change history.
- Released revisions are immutable; change only through an ECO.
- Prefer standard Frappe features (Workflow, Permissions, File, Comments,
  Version) over custom machinery.
- Synthetic data only in fixtures and tests; no secrets in the repository.

## 6. Document map
00 overview, 01 functional spec, 02 data model, 03 ERPNext integration,
04 roadmap, 05 open questions.

# 01 – Functional specification

Features are described by what a user sees and does, in our own words. Framework references point to the public Frappe and ERPNext documentation. All behaviour is specified in our own words.

Sources used:
- [S3] ERPNext BOM documentation: https://docs.erpnext.com/docs/user/manual/en/bill-of-materials
- [S4] ERPNext Item documentation: https://docs.erpnext.com/docs/user/manual/en/item
- [S5] Frappe Workflow documentation: https://docs.frappe.io/framework/user/en/desk/workflows
- [S6] Frappe document versioning (track changes): https://docs.frappe.io/framework/user/en/basics/doctypes

## F1 Item revisions

**Behaviour.** A user opens a part and sees its current revision label, state and a history list of earlier revisions. A "New Revision" action on a Released revision creates a Draft copy with the next label; the Released one stays untouched until the change is approved. A released revision is locked; changes are made through a change order that creates a new revision.
**Acceptance.** Released revisions have no editable fields; New Revision is the only way to change them; exactly one Released revision per part; the previous one becomes Obsolete on release.

## F2 Multi-level BOM with revisions

**Behaviour.** A BOM shows lines (component, quantity, UOM, scrap). An "Explode" view expands sub-assemblies into a tree. ERPNext BOMs are multi-level, have a default flag and an active flag, and are submitted/cancelled rather than edited [S3]. Chatnext PLM ties BOM revisions to ECOs.
**Acceptance.** Tree view to arbitrary depth; cycle attempts are rejected with a message; a component must be Released before its parent BOM can be.

## F3 Compare and where-used

**Behaviour.** A user picks two revisions of a BOM and sees added, removed and changed lines with quantity differences highlighted. A where-used view lists every parent assembly (all levels) that uses a chosen component. ERPNext offers a BOM "where used" style report [S3].
**Acceptance.** Compare shows three groups (added/removed/changed); where-used is filterable by state.

## F4 Engineering Change Order

**Behaviour.** A user creates an ECO: title, type, reason, and a list of affected items (from revision → to revision). They submit it. Approvers see it in their to-do list, open it, read the impact section, and click Approve or Reject with a comment. When all required approvals are in, the ECO can be Released: new revisions become Released, old ones Obsolete. ECOs have a type, stages, approvals and a final "apply changes" step.
**Acceptance.** ECO states follow 02; rejection returns it to Draft with comment visible; release is impossible while any approval is pending.

## F5 Approval workflow

**Behaviour.** Approver roles per ECO type are configured by the PLM Manager. The form shows a status bar of states and only the actions the user's role may take. Frappe's Workflow engine supplies this: states, transitions, allowed roles, and state-based document status [S5].
**Acceptance.** Users without the role never see the action button; every transition is recorded with user and time.

## F6 Document control

**Behaviour.** A user uploads a drawing or spec as a PLM Document and links it to a revision. "Check out" locks it so others see who holds it; "Check in" uploads a new file, bumps the version and keeps the old file in a version list. Controlled documents keep a full version history.
**Acceptance.** Only the holder can check in; a manager can force a check-in; the current version downloadable by everyone who can read the document, earlier ones by those who can change it; released documents are read-only.

## F7 Impact analysis

**Behaviour.** On the ECO form, an "Impact" section lists open Work Orders using the affected items/BOMs, and stock on hand with quantities. Planners decide stock disposition per line (use as is / rework / scrap). ERPNext supplies Work Order and stock data [S3][S4].
**Acceptance.** Impact is refreshed on demand and frozen into the approval request at submission.

## F8 Release to ERPNext

**Behaviour.** After release the user sees a "Sync status" chip on revision/BOM (Synced, Queued, Failed). A failed one shows the reason and a Retry button. In ERPNext, the Item/BOM shows revision label and a link back to PLM, read-only. Details: 03.
**Acceptance.** ERPNext is never updated by a Draft; failure never undoes an approval.

## F9 Audit trail and notifications

**Behaviour.** Every PLM record shows a timeline of changes (who, when, what) using Frappe's change tracking [S6]. Approvers receive notifications and assignments when an ECO needs their action.
**Acceptance.** Timeline entries cannot be edited; notification sent on submit and on decision.

## F10 Search and reports

**Behaviour.** List views filter by state, part number, ECO; reports: Where Used, ECOs by state, Aging approvals (roadmap M2/M5).

## Non-functional

English UI with translatable strings; role-based permissions (02); works on Frappe v16; background jobs for sync; synthetic test data only.

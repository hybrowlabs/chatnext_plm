# Chatnext PLM — Functional Specification

Behaviour is described as what a user sees and does, in our own words.
Each finding cites the public documentation page it was learned from.
No code is reproduced. Note: the build environment could not fetch external
sites, so the URLs below are public documentation pages cited from memory;
a reviewer must re-verify them before the licence decision
(tracked in `05-open-questions.md`).

Source key:
- [S1] Odoo PLM docs — https://www.odoo.com/documentation/17.0/applications/manufacturing/plm.html
- [S2] OdooPLM (OmniaGit) project page — https://github.com/OmniaGit/odooplm
- [S3] ERPNext manual, Bill of Materials — https://docs.erpnext.com/docs/user/manual/en/bill-of-materials
- [S4] Frappe Workflow docs — https://docs.frappe.io/framework/user/en/desk/workflows
- [S5] Cascadia-App public page — https://github.com/Cascadia-App (behavioural overview only)

## F1. Items and revisions
- A user creates a PLM Item with code, name, UoM, type; it starts as *Draft* revision A. [S2]
- Only Draft revisions are editable. Releasing locks the revision; the form turns read-only and shows a status banner.
- "Revise" on a Released revision creates the next revision (A -> B) as a Draft copy; the earlier one stays Released until the change is implemented, then becomes Obsolete. Pattern: ECO-driven revisioning. [S1]
- A revision-history table lists every revision with status, date, author.

## F2. Engineering BOM
- A BOM belongs to an item revision and lists components (item, qty, UoM, reference designator, optional sub-BOM). [S1][S3]
- Components are added via search; cyclic references are rejected with a message.
- "Where used" on an item shows every parent BOM (and revision) containing it.
- "Compare BOMs" shows two revisions side by side: added, removed, changed-qty rows highlighted. [S2]
- Effectivity: a released BOM revision has a from-date; the latest effective one is current.
- Released BOMs are read-only; changing them requires an ECO.

## F3. Documents and files
- A Document holds one or more file versions; users upload a new version rather than overwrite. [S2]
- Check-out locks the document for one user; others see who holds it and can only download. Check-in releases the lock with an optional comment. A manager can force-unlock (logged).
- Documents link to items/revisions; an item page lists its documents with the version that applies to the revision.
- Document lifecycle mirrors items: Draft, In Review, Released, Obsolete.

## F4. Engineering Change Order (ECO)
- A user raises an ECO with title, reason, type (Item, BOM, Document), priority.
- The ECO lists affected objects; for each, the proposed new revision is created as a Draft linked to the ECO. [S1]
- ECO states: Draft -> In Review -> Approved -> Implemented (or Rejected / Cancelled).
- Implementing an approved ECO releases all proposed revisions at once and obsoletes the superseded ones; any failure rolls everything back.
- The ECO form shows old-vs-new comparison per affected object and a timeline of approvals and comments.

## F5. Approvals
- Review steps use Frappe Workflow: each transition names the allowed role. [S4]
- An approver sees an "Awaiting my approval" list and approves/rejects; a comment is mandatory on rejection.
- Every transition is stored with user, time, comment (non-editable).
- Optional approval matrix: required approver roles depend on ECO type/priority.
- Next approvers are notified through Frappe notifications.

## F6. Release to ERPNext
- Releasing a revision (directly or via ECO) creates or updates the matching ERPNext Item / BOM. The user sees a "Synced" indicator and a link. [S3]
- If sync fails, the release is rolled back and the error shown; a retry action exists on the sync log.
- Details in `03-erpnext-integration.md`.

## F7. Search, reports, dashboards
- Global search by item code/name; filters by status and revision.
- Reports: Where-Used, Open ECOs, BOM Compare, Documents Checked Out, Aging Reviews.
- Workspace page with counts: my drafts, awaiting my approval, open ECOs.

## F8. Permissions and audit
- Role-based per DocType (see overview); released records deny edit to everyone except via ECO. Field changes tracked with Frappe's version log.

## F9. Acceptance examples (synthetic)
1. Create item "TEST-ASSY-001" rev A, add a BOM with two synthetic components, submit for review, approve, release -> ERPNext Item and BOM exist.
2. Raise an ECO on that item, revise to B, approve, implement -> A obsolete, B released, ERPNext BOM updated.
3. User X checks out a drawing; user Y's edit attempt is refused, naming X.

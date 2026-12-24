# Chatnext PLM user guide

## Setup
1. `bench get-app https://github.com/hybrowlabs/chatnext_plm` then `bench --site <site> install-app chatnext_plm` (needs ERPNext v16 and Frappe 16.60.0 or later, the first release found to include Frappe Studio; no separate Studio app is needed).
   If an install fails part way, update the app and run `bench --site <site> install-app chatnext_plm` again. **Do not run `bench migrate` first:** on a half-installed site it deletes the app's DocTypes (installing again restores them).
2. Assign PLM roles to users (Engineer, Approver, Manager, Planner, Quality Manager, Supplier, Document Controller, Viewer, Administrator). Each role lands on its own Studio home page.
3. Open **PLM Settings** to tune reminders (stale check-out days, approval reminder days) and switch ERPNext release sync on or off.
4. Existing ERPNext Items and BOMs are brought under PLM control with **Adopt ERPNext Items** on PLM Settings (Manager/Administrator). It shows what would be created and what is skipped, then asks before writing. Each run adopts up to 500 new Items, so repeat it until the preview shows nothing new. PLM keeps one BOM per revision: the default (else active) ERPNext BOM is adopted and the others are listed as skipped, as are variants and part numbers PLM already holds.

## Everyday tasks
- **Revise an item**: create a PLM Item Revision (next letter is assigned automatically), edit while Draft, submit for review. Only one revision per item is Released at a time. A new revision has no BOM yet: on the Draft, **Copy Previous BOM** creates a Draft BOM with the previous revision's lines for you to edit (or opens the BOM it already has). Components are copied as they were, so update any that have since been revised before releasing.
- **Find where a part is used**: **Where Used** on the part's form lists the assemblies above it, bought-in parts included.
- **Find what belongs to a part**: **Connections** on a part revision lists its BOM and its supplier shares, as far as your role may see them.
- **Build a BOM**: create a PLM BOM with lines; cycles are rejected on save. On a saved BOM, **Explode** lists every level with total quantities (scrap included) and **Where Used** opens the report for its item revision. The **Actions** menu moves the BOM through Submit for Review, Release, Return to Draft, Cancel and Make Obsolete, offering only what your role may do. Use the *PLM Where Used* and *PLM BOM Compare* reports to inspect structures. **Compare with Previous** opens PLM BOM Compare against the BOM of the previous part revision.
- **Raise a change from a new revision**: **Raise Change Order** on the Draft revision opens a change order with both revisions filled in.
- **Change something released**: raise a PLM ECO, list affected items (only one new revision per part; the new one is Draft or In Review and replaces a Released revision of the same part), use **Refresh Impact** on the ECO form (open Work Orders and stock; ECO types that require impact analysis cannot be released without it), collect approvals. ECO types with **Auto Release When Approved** release themselves after the last approval; if they cannot, a comment on the ECO says why. One with a future Effective Date is released by the daily job on that date. Release applies the new revisions and BOMs, obsoletes the replaced ones and queues the ERPNext sync. Only a Draft ECO can be deleted. Type, reason and affected items are fixed once the ECO leaves Draft (planners can still set the stock disposition). Rejecting needs a reason; **Reject** on the form asks for it. Approvals are recorded only by deciding, and a reassigned approval can only be decided by the person named, who must hold the approver role of that row (Managers and Administrators: **Reassign Approver** on the ECO form while it is In Approval). If nobody can decide an approval (a holder of the row's role who also has the PLM Approver, PLM Quality Manager or PLM Manager role and is not the creator or requester), submitting says so; grant the role to someone. Pending approvers get an assignment, which closes when the decision is no longer theirs. Submitting records the impact for the approvers; after that it is not refreshed. The requester is mailed the decision with a link; a rejection names who rejected it and why.
- **Rework a rejected ECO**: move it back to Draft. The approvals start again; who decided what, with their comments, stays on the ECO's timeline.
- **Controlled documents**: check out a PLM Document, upload the new file, check in to create a version. Stale check-outs trigger a daily reminder; Managers and Document Controllers can force check-in. The file of a version cannot be deleted, replaced, moved to another record or have its privacy changed; upload it as private before checking in if it must stay private.
- **Released drawings in ERPNext**: released documents linked to a released part are attached to its ERPNext Item and removed again when made obsolete. Anyone who can read the Item can open them. Files you attach to an Item yourself are left alone.
- **Share a part with a supplier**: **Share with Supplier** on a Released revision (Managers, Document Controllers, Administrators). Pick a user with the PLM Supplier role and add a note if useful. They see the revision and its Released documents marked visible to outside parties, and can confirm receipt. Pointing a share at another revision or user clears the confirmation.
- **Suppliers** see only Released documents shared with them.

## Reports
PLM ECO History (audit), PLM Open ECOs, PLM Aging Approvals (one line per pending approval, counted from submission), PLM Superseded BOM Work Orders (open Work Orders still on an obsolete BOM), PLM Outdated Supplier Shares (suppliers who were given an earlier revision and not the current one; they no longer see the part until it is shared again), PLM Where Used, PLM BOM Compare.

PLM Superseded BOM Work Orders reads ERPNext Work Orders, so the user also needs an ERPNext role that can read them (for example Manufacturing User).

Saving a Work Order whose BOM belongs to a superseded revision shows a warning naming the newer revision. The warning itself does not block the save; if the old ERPNext BOM has been deactivated, ERPNext refuses the Work Order.

## Sync problems
Check **PLM Sync Log**. Failed syncs retry hourly with back-off, and the record's owner is mailed when the retries are used up; a daily drift check compares PLM with ERPNext. Fix the cause (for example a missing Item Group) and the next retry succeeds. The form of a failed part or BOM offers **Retry Sync** to Managers and Administrators.

## Tests
See `tests/README.md`. The suite runs without a site; Studio page import and ERPNext sync need a real bench.

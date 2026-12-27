# 12 - Custom UI mockups

Status: **proposal for review**. Nothing here is built into the app. All names and numbers are made up.

Seven roles get their own screens, and the Administrator gets the guided setup. The journey follows one change, a thicker bracket plate, from the engineer to the supplier and the viewer (steps 1 to 13).

**Try it:** download `design/mockups/index.html` and open it in a browser. Pick a role, or follow the main buttons; narrow the window to see the phone layout.

The look follows Frappe UI: its neutral palette, type sizes, Inter, a light side bar, a page header with breadcrumbs and the main action, black primary buttons, subtle status badges and segmented view switches. The HTML uses Inter if it is installed and the system font otherwise; the screenshots use Inter.

Common to all screens: a side bar on desktop (search, notifications, the role's own pages with counts of what waits, then the shared Library of parts, changes and documents). The side bar collapses to icons (Collapse at its foot; names show as tooltips and counts become dots), and the prototype remembers the choice. On phones it becomes a bottom bar, the main action sits above it, tables become cards, and there is one main action per screen.

**Table, Gantt and Calendar** are offered where records have dates: changes (Library, the manager's Schedule, the planner's Upcoming) from submission to decision or effective date, and Work Orders by their planned dates. Phones get a card list for the table, a stacked Gantt, and a month with dots plus an agenda list for the calendar.

"Already there" is what the app has on main. "New" is what building the screen would add; each new method needs its own permission check and tests.

| Side bar open | Collapsed |
|---|---|
| <img src="design/mockups/screens/desktop-manager-schedule-gantt.png" alt="Side bar open, desktop" width="420"> | <img src="design/mockups/screens/desktop-manager-schedule-gantt-collapsed.png" alt="Side bar collapsed to icons, desktop" width="420"> |

## Design engineer

Find or create a part, edit its BOM, check in the drawing, raise and submit the change.

| Screen | Shows | Already there | New |
|---|---|---|---|
| home | Own drafts, check-outs, open and rejected changes | `engineer.get_workbench` | rejection reason on the card |
| parts | Search any part | `viewer.search_parts` (Released only, viewer role) | search including drafts for engineers |
| part | One revision: details, documents, BOM, history | `get_revision_history`, `new_revision` | read and save one revision; create a part |
| bom | Edit lines and compare with the previous revision | `copy_previous`, `explode`, BOM compare report | read and save BOM lines; component search |
| document | Upload and check in | `check_out`, `check_in`, `undo_check_out` | upload on the page |
| change | Raise a change from the Draft revision | the Desk form pre-fill | create and submit a change order |
| change-status | Where the change is | ECO approval rows | requester's read of one change |

### Design engineer: home

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-engineer-home.png" alt="Own drafts, check-outs, open and rejected changes, desktop" width="640"> | <img src="design/mockups/screens/phone-engineer-home.png" alt="Own drafts, check-outs, open and rejected changes, phone" width="200"> |

### Design engineer: parts

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-engineer-parts.png" alt="Search any part, desktop" width="640"> | <img src="design/mockups/screens/phone-engineer-parts.png" alt="Search any part, phone" width="200"> |

### Design engineer: part

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-engineer-part.png" alt="One revision: details, documents, BOM, history, desktop" width="640"> | <img src="design/mockups/screens/phone-engineer-part.png" alt="One revision: details, documents, BOM, history, phone" width="200"> |

### Design engineer: compare

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-engineer-compare.png" alt="BOM comparison with the 3D model, desktop" width="640"> | <img src="design/mockups/screens/phone-engineer-compare.png" alt="BOM comparison with the 3D model, phone" width="200"> |

### Design engineer: bom

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-engineer-bom.png" alt="Edit lines and compare with the previous revision, desktop" width="640"> | <img src="design/mockups/screens/phone-engineer-bom.png" alt="Edit lines and compare with the previous revision, phone" width="200"> |

### Design engineer: document

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-engineer-document.png" alt="Upload and check in, desktop" width="640"> | <img src="design/mockups/screens/phone-engineer-document.png" alt="Upload and check in, phone" width="200"> |

### Design engineer: change

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-engineer-change.png" alt="Raise a change from the Draft revision, desktop" width="640"> | <img src="design/mockups/screens/phone-engineer-change.png" alt="Raise a change from the Draft revision, phone" width="200"> |

### Design engineer: change-status

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-engineer-change-status.png" alt="Where the change is, desktop" width="640"> | <img src="design/mockups/screens/phone-engineer-change-status.png" alt="Where the change is, phone" width="200"> |

## ECO approver and quality manager

Open the queue, read the differences and impact, decide.

| Screen | Shows | Already there | New |
|---|---|---|---|
| home | Pending changes, oldest first | `approver.get_queue` | one queue for both roles |
| review | Part field, BOM and document differences, impact, approvals | `approver.get_eco_review`, BOM line changes, `compare_revisions` | document differences in the review |
| reject | Reject with a reason | `approver.decide` | - |
| decided | Own past decisions | mail to the manager on approval | list of past decisions |

### ECO approver and quality manager: home

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-reviewer-home.png" alt="Pending changes, oldest first, desktop" width="640"> | <img src="design/mockups/screens/phone-reviewer-home.png" alt="Pending changes, oldest first, phone" width="200"> |

### ECO approver and quality manager: review

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-reviewer-review.png" alt="BOM and document differences, impact, approvals, desktop" width="640"> | <img src="design/mockups/screens/phone-reviewer-review.png" alt="BOM and document differences, impact, approvals, phone" width="200"> |

### ECO approver and quality manager: reject

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-reviewer-reject.png" alt="Reject with a reason, desktop" width="640"> | <img src="design/mockups/screens/phone-reviewer-reject.png" alt="Reject with a reason, phone" width="200"> |

### ECO approver and quality manager: decided

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-reviewer-decided.png" alt="Own past decisions, desktop" width="640"> | <img src="design/mockups/screens/phone-reviewer-decided.png" alt="Own past decisions, phone" width="200"> |

## PLM manager

Release what is approved, unblock what is stuck, watch the sync.

| Screen | Shows | Already there | New |
|---|---|---|---|
| home | Ready to release, waiting, failed syncs | `manager.get_stuck_ecos`, `admin.get_health` (administrator) | ready-to-release and in-review lists |
| release | What release will do, and checks | ECO `release` | preview of the effects |
| stuck | Changes waiting too long | `manager.get_stuck_ecos` | - |
| reassign | Give a pending approval to someone else | `manager.reassign_approver` | list of eligible approvers |
| schedule | All changes as Table, Gantt or Calendar | ECO dates | list of changes with dates for the page |
| sync | Result of the release in ERPNext | `admin.retry_sync` (administrator) | sync status and retry for the manager |

### PLM manager: home

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-manager-home.png" alt="Ready to release, waiting, failed syncs, desktop" width="640"> | <img src="design/mockups/screens/phone-manager-home.png" alt="Ready to release, waiting, failed syncs, phone" width="200"> |

### PLM manager: release

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-manager-release.png" alt="What release will do, and checks, desktop" width="640"> | <img src="design/mockups/screens/phone-manager-release.png" alt="What release will do, and checks, phone" width="200"> |

### PLM manager: stuck

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-manager-stuck.png" alt="Changes waiting too long, desktop" width="640"> | <img src="design/mockups/screens/phone-manager-stuck.png" alt="Changes waiting too long, phone" width="200"> |

### PLM manager: reassign

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-manager-reassign.png" alt="Give a pending approval to someone else, desktop" width="640"> | <img src="design/mockups/screens/phone-manager-reassign.png" alt="Give a pending approval to someone else, phone" width="200"> |

### PLM manager: schedule

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-manager-schedule.png" alt="Change schedule as a table, desktop" width="640"> | <img src="design/mockups/screens/phone-manager-schedule.png" alt="Change schedule as a table, phone" width="200"> |

### PLM manager: schedule-gantt

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-manager-schedule-gantt.png" alt="Change schedule as a Gantt, desktop" width="640"> | <img src="design/mockups/screens/phone-manager-schedule-gantt.png" alt="Change schedule as a Gantt, phone" width="200"> |

### PLM manager: schedule-calendar

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-manager-schedule-calendar.png" alt="Change schedule as a calendar, desktop" width="640"> | <img src="design/mockups/screens/phone-manager-schedule-calendar.png" alt="Change schedule as a calendar, phone" width="200"> |

### PLM manager: sync

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-manager-sync.png" alt="Result of the release in ERPNext, desktop" width="640"> | <img src="design/mockups/screens/phone-manager-sync.png" alt="Result of the release in ERPNext, phone" width="200"> |

## Document controller

Release the new version, share it, keep files unlocked.

| Screen | Shows | Already there | New |
|---|---|---|---|
| home | To release, to re-share, stale check-outs | `doccontrol.get_checkouts`, outdated shares report | to-release and to-re-share lists |
| release | Check the file and release | document `release` | file preview on the page |
| share | Share a revision with a supplier | the Share with Supplier button | share method for the page |
| shares | Who has confirmed | PLM Supplier Share records | shares list on the page |
| checkouts | Release a stale lock | `doccontrol.force_release_lock` | - |

### Document controller: home

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-controller-home.png" alt="To release, to re-share, stale check-outs, desktop" width="640"> | <img src="design/mockups/screens/phone-controller-home.png" alt="To release, to re-share, stale check-outs, phone" width="200"> |

### Document controller: release

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-controller-release.png" alt="Check the file and release, desktop" width="640"> | <img src="design/mockups/screens/phone-controller-release.png" alt="Check the file and release, phone" width="200"> |

### Document controller: share

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-controller-share.png" alt="Share a revision with a supplier, desktop" width="640"> | <img src="design/mockups/screens/phone-controller-share.png" alt="Share a revision with a supplier, phone" width="200"> |

### Document controller: shares

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-controller-shares.png" alt="Who has confirmed, desktop" width="640"> | <img src="design/mockups/screens/phone-controller-shares.png" alt="Who has confirmed, phone" width="200"> |

### Document controller: checkouts

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-controller-checkouts.png" alt="Release a stale lock, desktop" width="640"> | <img src="design/mockups/screens/phone-controller-checkouts.png" alt="Release a stale lock, phone" width="200"> |

## Production planner

See what a change touches, decide on stock, follow open Work Orders.

| Screen | Shows | Already there | New |
|---|---|---|---|
| home | Changes needing a decision | `planner.get_impact_table` | counts per kind |
| impact | Stock and Work Orders, decision | `planner.save_dispositions` | quantities per Work Order |
| orders | Work Orders on a replaced BOM | superseded BOM Work Orders report | that list on the page |
| upcoming | Approved changes with an effective date | `planner.get_upcoming_releases` | - |

### Production planner: home

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-planner-home.png" alt="Changes needing a decision, desktop" width="640"> | <img src="design/mockups/screens/phone-planner-home.png" alt="Changes needing a decision, phone" width="200"> |

### Production planner: impact

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-planner-impact.png" alt="Stock and Work Orders, decision, desktop" width="640"> | <img src="design/mockups/screens/phone-planner-impact.png" alt="Stock and Work Orders, decision, phone" width="200"> |

### Production planner: orders

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-planner-orders.png" alt="Work Orders on a replaced BOM, desktop" width="640"> | <img src="design/mockups/screens/phone-planner-orders.png" alt="Work Orders on a replaced BOM, phone" width="200"> |

### Production planner: upcoming

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-planner-upcoming.png" alt="Approved changes with an effective date, desktop" width="640"> | <img src="design/mockups/screens/phone-planner-upcoming.png" alt="Approved changes with an effective date, phone" width="200"> |

### Production planner: orders-gantt

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-planner-orders-gantt.png" alt="Work Orders as a Gantt, desktop" width="640"> | <img src="design/mockups/screens/phone-planner-orders-gantt.png" alt="Work Orders as a Gantt, phone" width="200"> |

### Production planner: orders-calendar

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-planner-orders-calendar.png" alt="Work Orders as a calendar, desktop" width="640"> | <img src="design/mockups/screens/phone-planner-orders-calendar.png" alt="Work Orders as a calendar, phone" width="200"> |

### Production planner: upcoming-gantt

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-planner-upcoming-gantt.png" alt="Upcoming releases as a Gantt, desktop" width="640"> | <img src="design/mockups/screens/phone-planner-upcoming-gantt.png" alt="Upcoming releases as a Gantt, phone" width="200"> |

### Production planner: upcoming-calendar

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-planner-upcoming-calendar.png" alt="Upcoming releases as a calendar, desktop" width="640"> | <img src="design/mockups/screens/phone-planner-upcoming-calendar.png" alt="Upcoming releases as a calendar, phone" width="200"> |

## Supplier (external)

Read what changed, download, confirm. Built today; mock-up shows it in the shared style.

| Screen | Shows | Already there | New |
|---|---|---|---|
| home | Parts to confirm and confirmed | `supplier.get_shared_parts` | - |
| part | Files of one part, confirm | `supplier.download`, `supplier.acknowledge` | - |
| done | Confirmation | the sharer is mailed | - |

### Supplier (external): home

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-supplier-home.png" alt="Parts to confirm and confirmed, desktop" width="640"> | <img src="design/mockups/screens/phone-supplier-home.png" alt="Parts to confirm and confirmed, phone" width="200"> |

### Supplier (external): part

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-supplier-part.png" alt="Files of one part, confirm, desktop" width="640"> | <img src="design/mockups/screens/phone-supplier-part.png" alt="Files of one part, confirm, phone" width="200"> |

### Supplier (external): done

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-supplier-done.png" alt="Confirmation, desktop" width="640"> | <img src="design/mockups/screens/phone-supplier-done.png" alt="Confirmation, phone" width="200"> |

## Read-only stakeholder

Search released parts and open one.

| Screen | Shows | Already there | New |
|---|---|---|---|
| home | Search released parts | `viewer.search_parts` | - |
| part | The shared part page below | `explode`, Where Used report | released part detail |

### Read-only stakeholder: home

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-viewer-home.png" alt="Search released parts, desktop" width="640"> | <img src="design/mockups/screens/phone-viewer-home.png" alt="Search released parts, phone" width="200"> |

### Read-only stakeholder: part

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-viewer-part.png" alt="Shared part page as the viewer sees it, desktop" width="640"> | <img src="design/mockups/screens/phone-viewer-part.png" alt="Shared part page as the viewer sees it, phone" width="200"> |

## Administrator

Setting up a new site (#784). The wizard at `/plm/setup` has five steps. Any step can be skipped, and opened again from the numbered row.

- A tick means that the step is done on the site itself, worked out from its records. Skipping a step leaves no tick.
- Progress is kept on the server, so a reload or another administrator continues at the same step.
- A step is left out of the row until the app can do it, so the row can be shorter than in the pictures.
- The admin home shows the message and its two actions until setup is finished or dismissed.

| Screen | Already there | New |
|---|---|---|
| Admin home | Failed syncs, sync log | Setup message, Continue setup, Dismiss setup |
| Setup wizard | Part number series in PLM Settings, preview of ERPNext Items to adopt | The page and its saved progress (#787); site check (#786), setup profiles (#785), background adoption (#790), sample data (#792), invitations (#789), guided first change (#793) |

### Administrator: home

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-admin-home.png" alt="Setup is not finished, desktop" width="640"> | <img src="design/mockups/screens/phone-admin-home.png" alt="Setup is not finished, phone" width="200"> |

### Administrator: check the site

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-admin-setup-site.png" alt="Setup step 1, check the site, desktop" width="640"> | <img src="design/mockups/screens/phone-admin-setup-site.png" alt="Setup step 1, check the site, phone" width="200"> |

### Administrator: choose a setup

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-admin-setup-profile.png" alt="Setup step 2, choose a setup, desktop" width="640"> | <img src="design/mockups/screens/phone-admin-setup-profile.png" alt="Setup step 2, choose a setup, phone" width="200"> |

### Administrator: bring in data

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-admin-setup-data.png" alt="Setup step 3, bring in data, desktop" width="640"> | <img src="design/mockups/screens/phone-admin-setup-data.png" alt="Setup step 3, bring in data, phone" width="200"> |

### Administrator: invite people

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-admin-setup-people.png" alt="Setup step 4, invite people, desktop" width="640"> | <img src="design/mockups/screens/phone-admin-setup-people.png" alt="Setup step 4, invite people, phone" width="200"> |

### Administrator: finish

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-admin-setup-finish.png" alt="Setup step 5, finish, desktop" width="640"> | <img src="design/mockups/screens/phone-admin-setup-finish.png" alt="Setup step 5, finish, phone" width="200"> |

## Shared library

The same three lists for every internal role, limited by that role's permissions. The supplier and the viewer do not get it.

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-engineer-lib-parts.png" alt="Library parts, desktop" width="640"> | <img src="design/mockups/screens/phone-engineer-lib-parts.png" alt="Library parts, phone" width="200"> |
| <img src="design/mockups/screens/desktop-engineer-lib-changes.png" alt="Library changes, desktop" width="640"> | <img src="design/mockups/screens/phone-engineer-lib-changes.png" alt="Library changes, phone" width="200"> |
| <img src="design/mockups/screens/desktop-engineer-lib-docs.png" alt="Library docs, desktop" width="640"> | <img src="design/mockups/screens/phone-engineer-lib-docs.png" alt="Library docs, phone" width="200"> |
| <img src="design/mockups/screens/desktop-engineer-lib-changes-gantt.png" alt="Library changes as a gantt, desktop" width="640"> | <img src="design/mockups/screens/phone-engineer-lib-changes-gantt.png" alt="Library changes as a gantt, phone" width="200"> |
| <img src="design/mockups/screens/desktop-engineer-lib-changes-calendar.png" alt="Library changes as a calendar, desktop" width="640"> | <img src="design/mockups/screens/phone-engineer-lib-changes-calendar.png" alt="Library changes as a calendar, phone" width="200"> |

### Shared part page

One page for a Released part, used by every internal role (from Library, Parts) and by the read-only viewer: 3D model, components, documents, where used and revisions. Only the main action differs: engineer New revision, document controller Share with supplier, planner Work Orders, manager Change history; approver and viewer read only.

### Shared: lib-part

| Desktop | Phone |
|---|---|
| <img src="design/mockups/screens/desktop-engineer-lib-part.png" alt="Shared part page as the engineer sees it, desktop" width="640"> | <img src="design/mockups/screens/phone-engineer-lib-part.png" alt="Shared part page as the engineer sees it, phone" width="200"> |

## 3D models and BOM comparison

- The model view is on the shared part page, the engineer's part page, the BOM comparison, the approver's review, the controller's release and the supplier's part. It turns by dragging or with the view buttons. A supplier sees only the models of Released documents shared with them.
- The BOM comparison switches the model between Rev B, Rev C and Changes, filters the lines, and picking a line opens its detail and highlights it on the model.
- **The mockup's model is a hand-drawn sketch, not a reading of a STEP file.** The app already shows STEP, STL and GLB models on the PLM Document form (three.js and `occt-import-js`, already in `package.json`), so no new dependency is needed for viewing. The part page, the BOM comparison, the approver's review, the controller's release and the supplier's part now open the model in place. The comparison switches revisions and lights up a BOM line on the real model when the parts in the file carry the line's name (docs/09).

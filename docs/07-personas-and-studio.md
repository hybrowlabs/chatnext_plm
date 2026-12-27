# 07 – Personas and Studio experiences

The UI is a set of persona-specific experiences. Each persona gets: a Role (fixture), a Workspace, a Frappe Studio page, whitelisted API methods the pages call, Number Cards / Dashboard Charts, and a role-based landing page set via the `role_home_page` hook.

## Conventions

- Role names: `PLM Engineer`, `PLM Manager`, `PLM Approver`, `PLM Planner`, `PLM Quality Manager`, `PLM Supplier`, `PLM Document Controller`, `PLM Viewer`, `PLM Administrator`, plus the technical `PLM Sync` (docs/02). Roles are created by the fixtures `role.json`.
- API module: `chatnext_plm.api.<persona>` with methods `@frappe.whitelist()`, or `@frappe.whitelist(methods=["POST"])` when they change data. Every method calls `frappe.has_permission` or a role check first and returns only fields the persona may see. Logic lives in `chatnext_plm/logic/`.
- Studio pages: one exported (standard) Studio app, route `plm`, under `studio/plm/` at the repository root, with one page per persona. Frappe v16 imports these files on app install and `bench migrate`. Each page calls only whitelisted API methods.
- Editing pages: change `chatnext_plm/logic/studio_pages.py`, run `python scripts/build_studio.py` and commit the result. The build gives each file whose record changed a newer `modified` stamp (Frappe re-imports a file only then) and leaves the others alone. If a generated file conflicts with `main`, take the version from `main` and build again; never pick a stamp by hand. A test fails if the files and the definitions differ. Pages edited in Studio's editor are overwritten by the next build, so copy such changes back into the definitions.
- Landing: hook `role_home_page = {"PLM Engineer": "/plm/engineer", ...}`, one `/plm/<persona key>` route per role. From that map alone, Frappe takes the first role the database returns, so the hook `get_website_user_home_page` (`chatnext_plm.api.common.get_home_page`) answers first, by the priority below. A user's default workspace or a `home_page` set on a Role takes precedence over the hook. Frappe serves that page at `/` without redirecting, so a `website_path_resolver` hook (`chatnext_plm.root_redirect`) redirects `/` and `/plm` there; otherwise Studio shows the Viewer page to everyone.
- Desk menu: one `Sidebar` record (`chatnext_plm/chatnext_plm/sidebar/`) groups the module's entries into Parts and BOMs, Changes, Documents, ERPNext, Reports and Setup, each with an icon. Entries a user may not open are not shown. Persona workspaces stay in the app's dock.
- Page layout, beside the side bar (using the full width), as in docs/12:
  1. a header with the page title and its main action;
  2. one bordered strip of counts, then the work. On the engineer home the work is in tables with a state badge per row; on phones each row wraps into a block. Other pages still show one card per entry and move to tables one by one.
  Every list has loading, empty and load-error messages; an empty one is a single line of text, and no sentence sits under the header. Colours are theme tokens, so dark mode follows.
- Work that can be finished on the page: approve or reject a change (approver, quality), set the stock decision (planner), release a stuck check-out after a confirmation (document controller), retry a failed sync (administrator), download shared files, acknowledge and sign out (supplier). The supplier home lists parts to confirm apart from confirmed ones, asks for no confirmation until the revision has a file to download, and says when a new revision replaces one the supplier had confirmed.
- The wireframes below are the design targets. Where they show more than the page layout above lists (charts, calendars, reassigning from the page), the pages do not have it yet.
- Pages for personas with desk access open records in the desk (`/desk/...`). The supplier page has no desk links.
- **Unverified until run on a real site:** the files follow the v16 export format (checked by reading Frappe's source and by structure tests), but import, rendering, event scripts and landing have not been exercised on a bench.
- No-code means configurable in Studio/Workspace/Number Card using list/report data sources. "API" means it needs a whitelisted method. "Client script" means a DocType form script.
- **Navigation:** every persona page carries the same side bar, built from Studio's `Sidebar` components. Its head shows the app name and the user's name, and opens a menu with Sign out. Below it are the pages the user's roles give, under the role's name (the current page is marked): each role's home, and under it the manager's Stuck, Schedule and Sync, the document controller's Shares and Check-outs and the planner's Work orders. A user with one role sees the home under its page name, for example My work or Today. Then come Parts, BOMs, Changes and Documents under Library for desk users who may read them. Sign out and Collapse are at the foot. The collapse choice is not yet remembered across pages. On a phone the side bar is replaced by a row of tabs fixed to the bottom. Internal roles get one Library tab, and the Parts, BOMs, Changes and Documents pages have a row to switch between the lists; a user who is only an engineer gets Parts, Changes and Documents as tabs instead. The tabs are hidden when the page is all the user has, as for a supplier. In the phone's page heading, the initials open an account menu with Sign out. The main action is in a bar above the tabs and the other actions are in a More menu. A home has at most one primary action in its header; any other action that does something is in a More menu on desktop and phone, and pages the side bar links have no header button. The data comes from `chatnext_plm.api.common.get_navigation` and `get_user_name`. `_Page.sidebar`, `_Page.tab_bar` and `_Page.shell` in `logic/studio_pages.py` build these, and new screens reuse them. Search, at the top of the side bar, opens the Parts page. The number beside a page, a badge on phones, is what waits there: `chatnext_plm.api.counts.get_counts` gives it for the pages of the caller's own roles, and `COUNTERS` in that module says what each one counts. Zero shows nothing, and more than 99 shows 99+. When the side bar is collapsed the numbers are hidden. Notifications, below Search, opens `/plm/notifications`: the caller's own messages about PLM records, from Frappe's Notification Log, newest first. A click marks a message as read and opens its record. Every mail the app sends is also listed there. On phones the link is in the account menu.
- **Document release** (`/plm/document-release/<document>`): the Document Controller home opens it from the To release list and from the list of documents without a part. It shows the file, its size and who checked it in, a viewer for drawings and models, and whether suppliers will see it. A document without a part can be linked to a Draft revision here (`search_draft_parts`, `link_document`). Release asks first and shows once a file is checked in. Not checked on a site.
- **Share a part** (`/plm/share`): opened from More on the Document Controller home and from Shares. **Shares** (`/plm/shares`) and **Check-outs** (`/plm/checkouts`): in the Document Controller menu. The share page finds a Released revision by part number or title (the 20 released last that match), lists the supplier users, and shows the documents the supplier will receive. Check-outs lists who holds each document and for how long, with Release lock. Neither is checked on a site.
- **Impact** (`/plm/impact/<change>`) and **Work orders** (`/plm/work-orders`): the Production Planner home shows the changes that hit stock or production as a table, and a row opens the impact page: stock by warehouse, open Work Orders, and the stock decision for each line. Work orders lists the open orders still on a replaced BOM as a table, a Gantt chart from planned start to planned end, or a calendar with each order on its start day; an order opens the ERPNext Work Order. **Upcoming** (`/plm/upcoming`) shows the open changes with an effective date in the same three views, from submission to effective date, and a change opens its impact page. None of these is checked on a site.
- **Manager home** (Today): four tables (ready to release, submitted with no change order, change requests, waiting too long). Each row opens an app page, and Check and release in the header opens the first ready change. New change still opens the desk form. Not checked on a site.
- **Change list** (`/plm/changes`): the change orders each internal role may read (the 200 most recently changed), as a table, a Gantt chart or a month calendar. A cancelled change is only in the table. The side bar's Changes entry and the approver and quality homes open it, and the quality list and the review page no longer send anyone to the desk. A row opens `/plm/change/<change>`, which every internal role may read; only the engineer's roles can submit there. Under it, the change requests the role may read (`common.get_requests`; empty for a role with no read on them), each opening `/plm/request/<request>`. Not checked on a site.
- **Documents** (`/plm/documents`): the documents the role may read (the 200 most recently changed), with version, state, who holds the check-out and a download of the current file. The side bar's Documents entry opens it. Engineers and supervisors can also open a row on the document page; other desk users who may edit documents (the controller, the quality manager) get the desk form until the app has a page for them. Not checked on a site.
- **First change** (`/plm/first-change`): six steps on a sample part, from a new revision to the updated ERPNext Item, with the state of each step, whose turn it is and a link to its normal page. A PLM Administrator or System Manager also turns practice mode on or off here, and a banner shows while it is on. Every internal role that raises, approves or releases changes can open it.
- **Sync log** (`/plm/sync-log`): the latest 200 attempts to reach ERPNext, for the administrator; a part opens its page. The administrator home opens it instead of the desk list. Not checked on a site.
- **Part page** (`/plm/part/<revision>`): one page for every role that may read parts, not one per persona. Breadcrumbs lead back to Parts, and the actions are in the page heading. Tabs show the BOM, what changed since the previous revision (filtered by added, removed, changed), documents with download and the assemblies that use it. The next step and the revision history stand in a narrow column beside them, below them on a phone. Components: Studio `Breadcrumbs`, `Badge`, `TabButtons`, `List`, `Alert`. A part in the viewer's search or the engineer's drafts opens here. It reads `engineer.get_part` and `engineer.get_bom`, which apply each reader's record permissions; a role without BOM access is told so. The supplier has no part page. The first linked model or drawing (STL, OBJ, DXF, STEP, GLB) stands open above the tabs, with Iso, Front, Top and Side buttons and a file picker when there are several; a part without one shows nothing there. It uses `cad.get_preview` and the desk's viewer code (`studio/plm/components/CadView.vue`, a custom component, so the site needs `bench build`). GLB, STEP, STL, OBJ and DXF were drawn in a standalone Vite build with stand-in data; the new view has not been checked on a site.

Journeys across personas, and where they stall: [11-journeys.md](11-journeys.md).

## Persona overview

| # | Persona | Role | Landing page | Landing priority |
|---|---|---|---|---|
| 1 | Design engineer | PLM Engineer | `/plm/engineer` | 4 |
| 2 | PLM manager | PLM Manager | `/plm/manager` | 2 |
| 3 | ECO approver / reviewer | PLM Approver | `/plm/approver` | 3 |
| 4 | Manufacturing / production planner | PLM Planner | `/plm/planner` | 5 |
| 5 | Quality manager | PLM Quality Manager | `/plm/quality` | 5 |
| 6 | Purchasing / supplier collaborator (external) | PLM Supplier | `/plm/supplier` | 6 |
| 7 | Document controller | PLM Document Controller | `/plm/doccontrol` | 4 |
| 8 | Read-only stakeholder | PLM Viewer | `/plm/viewer` | 7 |
| 9 | Administrator | PLM Administrator | `/plm/admin` | 1 |

Planner, Quality and Supplier roles are additive to the base permission matrix of docs/02: Planner reads Released data plus Work Order impact; Quality reads Released data and approves ECOs of quality-relevant types; Supplier sees only what is shared with it.

## 1. Design engineer

**Goal:** create and revise parts and BOMs, raise changes, keep documents current.

Home wireframe:
```
+--------------------------------------------------------------+
| My drafts (n)   | My ECOs in approval (n) | Checked-out docs (n)|  <- Number Cards
+--------------------------------------------------------------+
| My work queue (table)             | Quick actions            |
|  Item rev | State | Updated       |  [New part] [New BOM]    |
|  ...                              |  [New ECO] [Check in]    |
+--------------------------------------------------------------+
| Rejected ECOs needing rework (list)                           |
+--------------------------------------------------------------+
```
Key task flow: New part -> add documents -> build BOM -> Submit for review -> (if released part needs change) New Revision -> raise ECO listing affected items -> Submit.

| Reads | Writes |
|---|---|
| PLM Item Revision (part_number, revision, title, state, owner), PLM BOM and lines, PLM Document (checked_out_by, version), PLM ECO (state, title) | PLM Item Revision (drafts), PLM BOM + PLM BOM Line (drafts), PLM Document (check-out/in), PLM ECO + PLM ECO Item (own drafts) |

Actions: New Revision, Check out / Check in, Submit for Review, Create ECO from revision, Compare with previous revision.
No-code: cards, lists, quick-action buttons that open forms. API: `chatnext_plm.api.engineer.get_workbench` (counts + queues, own records only), `new_revision(item_revision)`. For the custom screens of docs/12 (no pages use them yet): `search_parts`, `get_part`, `save_part`, `get_bom`, `get_bom_levels` (every level with totals for one unit), `save_bom`, `search_components`, `create_change`, `submit_change`, `get_change`; upload and check-in use Frappe's file upload and `PLM Document.check_in`. `get_part` and `get_bom` also serve the other internal roles (the shared part page); document permissions decide what each sees. Client script: Compare and Raise Change Order buttons on the revision form (the latter, on a Draft, opens a new ECO with both revisions filled in).

`/plm/new-change/<revision>` raises a change from a Draft revision (title, change type, reason, optional effective date) as a draft or straight into approval. A revision already on an open change links to it instead; a second one is refused. `/plm/change/<change>` shows its state, affected items and decisions, why it was rejected, and Submit while it is a draft. A draft offers Raise change on the home page and the part page. Neither page has been checked on a site.

`/plm/parts` searches by number or title every revision the caller may read, drafts included (a viewer finds released parts only), for every internal role; a row opens the part page. `/plm/new-part` creates a Draft part (title, part number, unit, item group, description) and opens it; classification and attributes are not on this form. `/plm/bom/<revision>`, opened by Edit BOM on a Draft part, adds a component, changes a quantity or removes a line, and saves each edit. `/plm/document/<document>`, opened from the home page and the part page, checks a document out, uploads a file and checks it in, or cancels the check-out; the upload is our own component `CheckInFile.vue`. On a Draft part, Edit details (`/plm/edit-part/<revision>`, component `EditPartForm.vue`) changes title, unit, item group, description, part class and the class's attributes, and Add document (`/plm/add-document/<revision>`) creates a linked document and opens its check-in page. The part page offers the workflow actions the user's roles allow (Submit for Review, Release, Return to Draft, Cancel, Obsolete), New revision on a Released revision, and has no desk link. An empty BOM of a new revision can be copied from the previous one on the BOM page. Compare BOM (`/plm/compare/<revision>`), opened from a part page that has a previous revision, lists every component of both BOMs per unit made, filtered by added, removed or changed, with the 3D model of either revision above them (it opens on Changes, which colours added and changed parts; a switch shows either revision alone). Picking a line highlights its parts on the model; parts are matched by name (docs/09). The home page links to both instead of a desk form. Neither page has been checked on a site.

## 2. PLM manager

**Goal:** oversee throughput, unblock approvals, configure lifecycle and ECO types.

```
+--------------------------------------------------------------+
| ECOs open | Aging > 5d | Released this month | Sync failures   |  <- cards
+--------------------------------------------------------------+
| ECOs by state (bar chart)        | Approval ageing (chart)   |
+--------------------------------------------------------------+
| Stuck ECOs (table: ECO, state, waiting on, days)  [Reassign] |
+--------------------------------------------------------------+
```
Flow: open Stuck ECOs -> reassign or force-obsolete -> check sync failures -> retry.
Reads: PLM ECO, PLM ECO Approval, PLM Sync Log, all revisions/BOMs. Writes: PLM ECO Type, ECO reassignments, force-obsolete transition.
Actions: Reassign approver, Force Obsolete, Retry sync. No-code: cards and charts (Number Card / Dashboard Chart on PLM ECO). API: `chatnext_plm.api.manager.get_stuck_ecos` (each with the days waited and whom it waits on: the pending approvers, or the release), `reassign_approver`. For the screens in docs/12: `get_today` (also lists change requests to decide or without a change order), `get_release_preview`, `ask_planners` (assigns an approved change without a stock decision to the planners, once; the assignment closes when every replaced part has one), `get_approvers`, `get_schedule` and `get_release_sync` (retry with `chatnext_plm.sync_jobs.retry_sync`). The home page shows Today, and `/plm/release/<change>` shows what a release will do and runs the ECO's Release action. `/plm/stuck` gives an overdue approval to another user (`get_pending_approvals`: the stage that can be decided now, asked at least 5 days ago), `/plm/schedule` lists changes with their dates (every open change, and those decided or effective in the last 90 days; the manager can choose a year or all) and `/plm/sync` retries failed syncs and lists the latest successful ones (`get_recent_syncs`). `/plm/request/<request>` shows a change request and lets a manager or quality manager approve, reject or return it (`get_request`). `/plm/schedule` shows the changes as a table (`List`), a Gantt chart or a calendar (`Calendar`, month and agenda), chosen with `TabButtons`. frappe-ui has no Gantt, so that one is our own component (`studio/plm/components/GanttChart.vue`, so the site needs `bench build`). Not checked on a site. The Work orders, Upcoming and Changes pages use the same views.

## 3. ECO approver / reviewer

**Goal:** review changes quickly and record a decision.

```
+--------------------------------------------------------------+
| Waiting for me (n) | Oldest waiting (days) | Decided this week|
+--------------------------------------------------------------+
| ECO queue: ECO | Title | Type | Priority | Waiting days       |
+--------------------------------------------------------------+
| Selected ECO: affected items, BOM diff, impact, documents     |
|  Comment [____________]   [Approve] [Reject]                 |
+--------------------------------------------------------------+
```
Flow: open queue -> select ECO -> read diff and impact -> comment -> Approve or Reject (comment mandatory on reject).
Reads: PLM ECO, PLM ECO Item, BOM diff, impact summary, linked PLM Documents (read). Writes: only its own PLM ECO Approval row (decision, comment, decided_on).
No-code: queue list. API: `chatnext_plm.api.approver.get_queue`, `get_eco_review(eco)` (ECO with its class, effectivity and source request as `terms`, approvals, and each affected item with the changed fields of the part as `fields` and its document changes, and `bom_rows` comparing its BOMs line by line), `get_decisions()` (own past decisions). The **Decided** page (`/plm/decided`), in the menu of approvers and quality managers, lists them, and `/plm/review/<change>` shows the differences, impact and approvals, with Approve and Reject while the caller's own approval is pending. The queue's `changes` text lists, for each affected item, the changed fields of the part when the caller may read both revisions, and the added, removed and changed BOM lines when the caller may read both BOMs, `decide(eco, decision, comment)` which checks the caller holds an approver role for a Pending row and neither created nor requested the ECO (also enforced on the desk workflow action). Approvers cannot edit ECO content (permlevel).

## 4. Manufacturing / production planner

**Goal:** know what changes affect open production and stock, and when a change takes effect.

```
+--------------------------------------------------------------+
| ECOs affecting open WOs | Stock exposed (qty) | Effective <7d |
+--------------------------------------------------------------+
| Impact table: ECO | Item | Open WOs | On hand | Disposition   |
+--------------------------------------------------------------+
```
Upcoming releases have a page of their own (`/plm/upcoming`): table, Gantt chart or calendar by effective date.
Flow: open impact table -> inspect WOs and stock per affected item -> set stock disposition on ECO line (Use as is / Rework / Scrap).
Reads: PLM ECO, PLM ECO Item, Released PLM BOM, ERPNext Work Order, Bin (read-only). Writes: `disposition_of_stock` on PLM ECO Item only (permlevel 1).
API: `chatnext_plm.api.planner.get_impact_table`, `get_upcoming_releases` (open ECOs with an effective date, earliest first), `set_disposition` (one line) and `save_dispositions` (several lines of one ECO, all or none; the Impact page calls it). For the screens of docs/12: `get_planner_home` (counts per kind of all affected lines, and the first 100 lines, changes that need a decision first), `get_impact(eco)` (stock by warehouse and open Work Orders with quantities) and `get_old_bom_work_orders` (the rows of the superseded BOM report). Work Orders are listed only if the user also holds an ERPNext role that can read them.

## 5. Quality manager

**Goal:** ensure quality-relevant changes are reviewed, and released documents are controlled.

```
+--------------------------------------------------------------+
| Quality ECOs open | Docs due review | Rejected this month      |
+--------------------------------------------------------------+
| ECOs by reason (chart)         | Released documents by type   |
+--------------------------------------------------------------+
| Quality ECO queue (table) with [Open] [Approve/Reject]        |
+--------------------------------------------------------------+
```
Flow: open quality ECO -> check linked procedures/specs -> decide. Reads: PLM ECO (reason, type), PLM Document (released), revisions. Writes: own approval row, comments. API: reuse approver API filtered by ECO type; `chatnext_plm.api.quality.get_summary`. Mostly no-code.

## 6. Purchasing / supplier collaborator (external, restricted)

**Goal:** a supplier sees only the Released drawings and revisions explicitly shared with it; purchasing sees upcoming changes affecting suppliers.

```
+--------------------------------------------------------------+
| Shared with me: Part | Revision | Drawing (download) | Updated |
+--------------------------------------------------------------+
| Pending change notices (read-only): Part | New rev | Effective |
+--------------------------------------------------------------+
```
Flow: open a shared part (`/plm/shared-part/<revision>`: model, one row per file) -> download current released document -> confirm the revision, once there is a file.
Reads: only PLM Item Revision and PLM Document in state Released and with a `PLM Supplier Share` record (supplier user + item revision). Never sees drafts, BOM costs, ECO internals, other suppliers or sync logs. Writes: acknowledgement record only.
Enforcement: the role has no read on any PLM DocType, not even on its own share, where staff keep notes. Everything comes from `chatnext_plm.api.supplier` (`get_shared_parts`, `download(document)`, `acknowledge(share)`), which checks the share on each call. `download` sends only the current file, so earlier versions and check-in comments stay internal. Workspace has no desk modules other than the shared view. Studio page uses only these API methods.

## 7. Document controller

**Goal:** keep controlled documents consistent, resolve stuck check-outs.

```
+--------------------------------------------------------------+
| Checked out (n) | Checked out > 7d | Awaiting release | Obsolete|
+--------------------------------------------------------------+
| Check-out table: Doc | Held by | Since | [Force check-in]      |
+--------------------------------------------------------------+
| Documents without a linked revision (list)                    |
+--------------------------------------------------------------+
```
Flow: review stale check-outs -> contact holder or force check-in/undo -> release document.
Reads/Writes: PLM Document (all), PLM Document Version (read), links. Actions: Force Check-in (undo), Release, Obsolete. API: `chatnext_plm.api.doccontrol.get_checkouts`, `get_unlinked_documents` (not Obsolete, linked from no part revision; the 50 most recently changed), `force_release_lock`. The home page lists documents to release (Release asks first) and suppliers left on a replaced revision (Share sends them the current one), through `get_documents_to_release` (the 100 longest untouched; `card_documents_to_release` counts them all), `get_outdated_shares`, `release` and `share`. `link_document` adds one document link to a Draft revision; it is the only thing this role can change on a part, so the method checks write on the document and read on the revision itself. The Shares screen shows each share, when it was sent and whether it is confirmed (`get_shares`). Sharing with a new supplier uses the desk form, opened by Share a part. `get_release_document`, `search_released_parts` and `get_share_preview` give the release and share screens of docs/12 their data; the pages for them are not built yet. Rest no-code.

## 8. Read-only stakeholder

**Goal:** see current released products, open changes and status without edit rights.

```
+--------------------------------------------------------------+
| Released parts | Open ECOs | Released this month              |
+--------------------------------------------------------------+
| Search part [______]  -> current revision, state, BOM, docs  |
| Recent releases (list)                                       |
+--------------------------------------------------------------+
```
Reads: Released PLM Item Revision, PLM BOM, PLM Document, PLM ECO (title, state). No write. Permission: read only, `if_owner` off, query condition limits to Released (ECO list shows title and state). API: `chatnext_plm.api.viewer.search_parts`. Mostly no-code.

## 9. Administrator

**Goal:** configure the app and keep integrations healthy.

```
+--------------------------------------------------------------+
| Sync failures | Failed jobs | Drift items | Users without role|
+--------------------------------------------------------------+
| Config shortcuts: ECO Types | Roles | Workflows | Naming series |
| Sync log (latest failures)  [Retry]                          |
+--------------------------------------------------------------+
```
Reads: PLM Sync Log, drift report, ECO Type, Workflow, Role. Writes: configuration DocTypes, retry action. API: `chatnext_plm.api.admin.get_health` (latest failure of each record that is still Failed), `retry_sync`, and `chatnext_plm.api.profiles` with `get_profiles` and `apply_profile` (PLM Administrator and System Manager only; the second creates the change types of a setup profile), and `chatnext_plm.api.invites` with `get_invite_options` (the same two roles) and `invite_people` (System Manager only: creates users and adds PLM roles). Mostly no-code shortcuts.

**Guided setup** (`/plm/setup`, for PLM Administrator and System Manager): check the site, choose a setup, bring in data, invite people, finish. A step is done by what is on the site (no failed check; at least one change type; a part or a sample record; the readiness check on people passes), never by clicking through it. `logic/setup_steps.py` holds the steps, and the page shows exactly those, so a step is added there together with its part of the page. API: `chatnext_plm.api.setup` with `get_setup`, `get_open_setup` (for the home page), `get_next_part_number` (reads the counter, takes no number), `get_data_sources`, `save_step` and `close_setup`; `profiles.apply_profile`; `integration.adoption_run.preview` and `start`; the methods of `api.samples`; `invites.get_invite_options` and `invite_people`. The people to invite stay in the browser until **Invite and continue**, and only a System Manager can send them. `?step=data` opens a step from the checklist. The place and the closed mark are in PLM Settings, so all administrators share them. Admin home shows the message while it is open. A System Manager with no PLM role gets the Admin entry in the menu, and `/plm` leads there. Components: Studio `Breadcrumbs`, `Button`, `List`, `Badge`, `TextInput`, `Select`, `Alert`, `Repeater`, `Spinner`, and the frappe-ui `dialog` and `toast`. Drawn on the shared Studio site with made-up replies; not checked with a real server.

**Getting started** (on Admin home, for the same two roles): what a new site does first. Each item is done by records, looked up with one-row queries: no failed site check; a change type; a part revision; an engineer and a separate manager; an ECO in state Released; a part revision that was synced and not adopted. The last item is left out when release sync is off. An item links to its place if the caller may read it. The list goes away when every item is done or when someone dismisses the setup (`checklist_closed` in PLM Settings); pressing Finish setup leaves it. `setup.get_open_setup` returns it as `checklist`. Component: Studio `List` with `Badge` and `Button`.

**Readiness check** (`chatnext_plm.api.readiness.get_readiness`, for PLM Administrator and System Manager): what would stop PLM from working on this site. It only reads. Each check returns `pass`, `warning` or `fail`, one sentence on what to do, and a link to the place to do it if the caller may open it.

| Check | Fail | Warning |
|---|---|---|
| Versions | Frappe or ERPNext is outside the supported versions | |
| ERPNext setup | The setup wizard is not finished | |
| Background workers | No worker listens to the default, short or long queue | |
| Scheduler | It is off | Its process was not found |
| Outgoing email | | No default outgoing account, or email is switched off |
| ERPNext basics | No Company, Item Group or UOM | |
| Change types | None, or nobody can approve any of them | Nobody can approve one of them |
| People | No engineer, approver or manager, or one person holds the roles alone and could not approve or release their own work | |
| Sync to ERPNext | | It is off, or records failed |

A check that breaks returns a warning and writes the details to the Error Log; the other checks still run.

## Permission matrix summary

| DocType | Eng | Mgr | Appr | Planner | Quality | Supplier | DocCtl | Viewer | Admin |
|---|---|---|---|---|---|---|---|---|---|
| PLM Item Revision | CRW draft | all | R | R released | R released | none (page API) | R | R released | all |
| PLM BOM | CRW draft | all | R | R released | R released | none | R | R released | all |
| PLM Document | CRW draft | all | R | R | R | none (page API) | all | R released | all |
| PLM ECO | CRW own | all | R + decide | R | R + decide | none | R | R (title, state) | all |
| PLM ECO Type | R | all | R | none | R | none | none | none | all |
| PLM Sync Log | none | R | none | none | none | none | none | none | all |
| PLM Adoption Run | none | R | none | none | none | none | none | none | R |

C=create, R=read, W=write. Hidden fields (cost, internal comments) use permlevel 1 so personas without the matching role do not receive them in API responses.

## Delivery order

Roles and workspaces first (BL roles issue), then APIs and Studio pages as each DocType lands: engineer and approver (need Item Revision, ECO), doc controller (Document), planner (impact), then manager, quality, supplier, viewer, admin.

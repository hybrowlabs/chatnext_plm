# 02 – Data model

Proposed Frappe DocTypes. Names use the `PLM ` prefix. Field types use Frappe terms. "→" means Link field. All data synthetic.

## Lifecycle states (shared)

Item Revision / BOM: `Draft → In Review → Released → Obsolete` (and `Draft`/`In Review` → `Cancelled`).
Released records are read-only; edits happen by creating a new revision through an ECO. A Draft revision, and the BOM on the same row, are read-only too while the ECO that releases them is In Approval or Approved (`approvals.refuse_edit`). Only an empty Item Group may still be filled in.

## PLM Item Revision

Naming: `{part_number}-{revision}` (e.g. `PN-0001-A`).

| Field | Type | Notes |
|---|---|---|
| part_number | Data | Left empty on a new part, it is generated from the naming series in PLM Settings; becomes ERPNext item_code. |
| revision | Data | Assigned on insert: A, B, C… or 1, 2, 3…; next value computed on "New revision". |
| revision_scheme | Select | alpha (default) / numeric. |
| title | Data | |
| description | Text Editor | |
| item_group | → Item Group | |
| stock_uom | → UOM | Locked after first sync. |
| state | Select | Lifecycle states above (workflow state). |
| previous_revision | → PLM Item Revision | |
| eco | → PLM ECO | ECO that created/released it. |
| erpnext_item | → Item | Set on sync. |
| sync_status | Select | Not Synced / Queued / Synced / Failed. |
| sync_error | Small Text | |
| released_on | Datetime | |
| documents | Table → PLM Document Link | Attached controlled documents. |
| is_template | Check | A template part declares attributes; its variants fill them in. |
| variant_of | Data | Part number of the template. |
| attributes | Small Text | On a template, one attribute name per line. |
| attribute_values | JSON | On a variant, a value for each attribute of its template. |
| sync_attempts, last_sync_attempt | Int, Datetime | Used to space and limit sync retries. |
| adopted | Check | Set when the revision was created from an existing ERPNext Item. |
| is_sample | Check | Set by the server only: by the sample data loader, and in practice mode on what somebody makes from samples. PLM BOM, PLM Document, PLM ECO and PLM ECO Type have it too. |
| part_class | → PLM Part Class | |
| class_attributes | JSON | Values for the class's attributes. Unknown names and wrong types are refused on save; required ones must be filled to release. |
| lifecycle_phase | Select | Concept, Prototype, Pilot, Production, Service, End of Life. |
| iteration | Int | Default 1. Entered by hand. |
| source_type | Select | Make, Buy, Subcontract, Customer Supplied. |
| mass_kg | Float | |
| material_spec, finish | Data | |
| company | → Company | Its ERPNext BOM is made in this company. Blank means ERPNext's default company. A part whose ERPNext BOM is used in other BOMs stays in the company of that BOM (docs/03 section 4). |
| metadata_json | JSON | Any JSON object, for integrations. |

Like the other fields, these are fixed once a revision is Released. The one exception: a PLM Manager or Administrator can change lifecycle_phase of a Released revision.

## PLM Part Class

A tree (`parent_plm_part_class`), named by `class_name`. `attributes` is a child table `PLM Part Class Attribute`: attribute_name, attribute_type (Data, Int, Float, Check, Select), options (one per line, for Select), uom, reqd. A class inherits the attributes of its parents; a row with the same name replaces the inherited one. PLM Manager and Administrator edit classes; other internal roles read them.

Rules: unique (part_number, revision); only one *Released* revision per part number (previous becomes Obsolete on release). Cancelling a revision also cancels its Draft and In Review BOMs.

## PLM Document

| Field | Type | Notes |
|---|---|---|
| doc_number | Data | Business document number. The record name is `PLMDOC-#####`. |
| description | Text Editor | |
| supersedes | Link PLM Document | Read-only, set by **Revise** on a Released document; one successor that is not Obsolete at a time. |
| checked_out_on | Datetime | Set with `checked_out_by`; used to detect stale check-outs. |
| title | Data | |
| doc_type | Select | Drawing, CAD Model, Specification, Procedure, Other. |
| version | Int | Auto-incremented on check-in. |
| file | Attach | Current file; prior versions kept in `versions`. |
| state | Select | Draft / Released / Obsolete. A draft that nobody has checked out can go straight to Obsolete. |
| checked_out_by | → User | Empty if not checked out. |
| versions | Table → PLM Document Version | version, file, sha256, file_size_bytes, checked_in_by, checked_in_on, comment, cad_summary (JSON read from a CAD file at check-in) (all read-only). The server computes sha256 and size from the stored file at check-in; a link to another site has neither. |

Child `PLM Document Link`: document (→ PLM Document), usage (Select: Primary, Reference), plus fetched read-only title, doc_type and state.

## PLM BOM

Naming: `BOM-{item_revision}-{type code}`, with `-{plant}` added when a plant is set (the revision name already carries part number and revision). Type codes: `MBOM` Manufacturing, `EBOM` Engineering, `SBOM` Service, `SWBOM` Software, `PBOM` Process. Earlier BOMs keep their names, including those ending `-MFG` and `-ENG`. A revision holds at most one BOM for each type and plant, so at most one of them can be Released. Type and plant cannot be changed afterwards. Only a Manufacturing (or untyped) BOM without a plant becomes the ERPNext default BOM.

| Field | Type | Notes |
|---|---|---|
| item_revision | → PLM Item Revision, reqd | The parent assembly. |
| bom_type | Select | Manufacturing / Engineering / Service / Software / Process. |
| plant | → Warehouse | Optional. Blank means all plants. The ERPNext BOM is made in the company of the plant, whatever the company of the part. |
| quantity | Float | Default 1. |
| state | Select | Lifecycle states. |
| lines | Table → PLM BOM Line | |
| erpnext_bom | → BOM | Set on sync. |
| sync_status, sync_error, sync_attempts, last_sync_attempt | as above | A save never changes these or `erpnext_bom`. |
| eco | → PLM ECO | |
| effective_from, effective_to | Date | Effectivity range; an empty end is open. |
| serial_from, serial_to, lot_from, lot_to | Data | As above, for serial and lot numbers. |
| source_bom, source_bom_modified | → PLM BOM, Datetime | Read only. The BOM this one was copied from, and when that one was last changed at the time. |
| bom_metadata_json | JSON | An object for extensions. |

Child `PLM BOM Line`: component_type (Select: PLM Item Revision / Item) with component (Dynamic Link to that type, so non-PLM parts link to ERPNext Item), qty (Float), uom (→ UOM), scrap_percent (Percent), reference_designator (Data), sequence (Int, row order), find_number (Data), is_phantom (Check), notes (Small Text), bom_line_id (Data, read only; set on save, kept when the line is edited or copied to a later revision's BOM), effective_from, effective_to (Date), serial_from, serial_to (Data), condition_expr (Small Text), line_metadata_json (JSON).

`logic/effectivity.py` answers which lines apply on a date, serial number, lot number or set of configuration values. A condition compares names and values with `and`, `or` and `not`; it cannot call anything. Explode, comparison and ERPNext sync do not filter by effectivity yet. Fields can be edited while the BOM is Draft only.

Rules: no cycles in the structure; a component must be Released before its parent BOM can be released, and an ERPNext Item on a line must not be disabled or a fixed asset, which ERPNext refuses on a BOM. Only a line whose component is a PLM Item Revision leads to another BOM; an ERPNext Item ends there, even if a revision has the same name. Where one BOM has both, a comparison lists the Item as `1000-A (Item)`.

## PLM ECR

Change request intake. Naming: `ECR-.YYYY.-.#####`.

| Field | Type | Notes |
|---|---|---|
| title | Data, reqd | |
| severity | Select | Low / Medium / High / Critical. |
| source_type | Select, reqd | Internal / Customer / Supplier / Quality / Production / Other. |
| source_ref_doctype, source_ref_name | Link DocType, Dynamic Link | The record that raised the request, if any. |
| problem_statement | Small Text, reqd | |
| proposed_solution | Small Text | |
| state | Select | `Draft → Submitted → Approved` or `Rejected`, plus `Cancelled`. Only a Draft can be edited. |
| linked_eco | → PLM ECO | Read-only, set by the ECO whose `source_ecr` names this request. |

`PLM ECR Workflow`: engineers, planners, quality managers and PLM managers submit; a PLM Manager or Quality Manager approves, rejects or returns to Draft. Nobody approves or rejects their own request.

## PLM ECO

Naming: `ECO-.YYYY.-.#####`.

| Field | Type | Notes |
|---|---|---|
| title | Data, reqd | |
| eco_type | → PLM ECO Type | |
| source_ecr | → PLM ECR | Optional. Must be Approved, and only one ECO that is not Cancelled may answer a request. Fixed once the ECO leaves Draft. |
| reason | Small Text | |
| priority | Select | Low / Medium / High. |
| requested_by | → User | fixed once the ECO leaves Draft |
| state | Select | `Draft → In Approval → Approved → Released`, plus `Rejected`, `Cancelled`. Submitting moves straight to `In Approval`: Frappe checks the workflow after the controller has run. |
| affected_items | Table → PLM ECO Item | |
| approvals | Table → PLM ECO Approval | |
| impact_summary | Text (read-only) | Generated from ERPNext Work Orders and stock (see 03 §5); cleared when the affected revisions or BOMs change. Stored again when the ECO is submitted and then kept. Permission level 1: PLM Viewers cannot read it, and it is left out of the change history. Upgrading removes it from history entries written earlier (patch `scrub_private_history`). |
| effective_date | Date | |
| change_class | Select | Minor / Major / Emergency, optional. |
| effectivity_mode | Select | Date / Serial / Lot, optional: which units the change applies to. |
| effective_from, effective_to, serial_from, serial_to, lot_from, lot_to | Date or Data | Only the range of the chosen mode, and its start is required. Class and effectivity are fixed once the ECO leaves Draft. They are recorded, not yet applied by release or sync. |
| tasks | Table → PLM ECO Task | subject, assigned_to, due_date, status (Open / Done / Cancelled), notes. Open tasks do not block release. The person is told when they get a task, and `remind_due_tasks` reminds them daily from the due date. `finish_task` lets the holder or a manager set it to Done in any state. |
| impact_json | JSON (read-only, permission level 1) | The impact as data, stored with impact_summary. |
| submitted_on | Datetime | Set by the server when the ECO enters In Approval; approval ageing is measured from it. |
| released_on | Datetime | |
| release_changes | JSON | Each record the release moved, with its old and new state. Written at release. |

Child `PLM ECO Item`: item_revision_from (→ PLM Item Revision), item_revision_to (→ PLM Item Revision), bom_from / bom_to (→ PLM BOM), change_description (Small Text), disposition_of_stock (Select: Use as is, Rework, Scrap).

Child `PLM ECO Approval`: approver_role (→ Role), stage (Int; only the lowest pending stage can be decided, asked and reminded), user (→ User), practice (Check, set by the server when the author decided in practice mode), decision (Select: Pending / Approved / Rejected), comment (Small Text), decided_on (Datetime).

`PLM ECO Type` (master, named by `type_name`): approver_roles (child table `PLM ECO Type Role`, a Role link and a stage number per row), requires_impact_analysis (Check), auto_release (Check): when the last approval lands, a background job releases the ECO with the normal checks. If it is blocked, or effective_date is in the future, the ECO stays Approved with a comment saying why. A daily job releases it once effective_date arrives; a release that failed is not retried. The same job mails the PLM Managers the approved changes whose effective_date has arrived and that wait for a person. A release locks the revisions and BOMs it depends on, so one that is cancelled at the same moment stops it. An install adds no types; the setup profiles in `logic/setup_profiles.py` do, through `chatnext_plm.api.profiles.apply_profile`.

## PLM Sync Log

object_type (Select: Item / BOM), source_doctype + source (Dynamic Link), target_doctype + target (Dynamic Link), attempt (Int), result (Select: Success/Failed), message (Small Text), timestamp. Auto-increment naming. Created by the sync job; read-only. The target is set when the sync worked. A row does not block deleting the records it names.

## PLM Adoption Run

One row per background adoption of ERPNext Items and BOMs: status (Select: Queued / Running / Completed / Stopped), progress (Percent), item_groups (one on each line; empty means all), include_subgroups, parts_adopted, parts_total, boms_adopted, boms_total, skipped, skipped_file (private CSV with the reason and what to correct), message (why it stopped), started_on, finished_on. Written by `integration.adoption_run` only; PLM Manager, PLM Administrator and System Manager can read it. The job commits after every 100 records. A stopped run is not resumed: a new run plans again and leaves out what PLM already has. All runs share one job id, so two cannot run together.

## PLM Document Download Log

One row per file served by `api.cad` or the supplier download: document, version, file, file_size, user, downloaded_on, share (supplier downloads), ip_address, watermarked (a download transformer changed the bytes). Written by the server only; no role may edit or delete it, and rows remain after a draft document is deleted. PLM Manager, Document Controller and Administrator can read it.

## PLM Supplier Share

One record per (supplier user, Item Revision) share: user (→ User), item_revision (→ PLM Item Revision), shared_on, notes, acknowledged, acknowledged_on. The PLM Supplier role cannot read this DocType, because notes, comments and history on it are internal. Suppliers see Released revisions through `chatnext_plm.api.supplier`, which checks the share. See docs/07.

Only a Released revision can be shared. The record itself checks this when a share is made or its user or revision changes. An older share stays editable after its revision is Obsolete.

A unique key on user and revision stops a second share. When an administrator merges two users who both have a share of the same revision, the acknowledged share stays, else the oldest.

If a site gives the role read permission again, a list condition and a record rule still limit a supplier to their own rows. Only the supplier can acknowledge; changing the user or revision of a share clears the acknowledgement and re-dates it. After Draft a PLM Document is read-only; only release roles may still change `external_visible`.

## SolidWorks files

The SolidWorks connector keeps its records apart from the ones above. The server writes them; no role can edit them. The code is in `chatnext_plm/cad/`.

| Record | Holds |
|---|---|
| PLM CAD File | one SolidWorks file: its name, type and PLM Document, its STEP and PDF copies, and the part revision or Item of each configuration |
| PLM CAD Reference | which version of a file uses which version of another file |
| PLM CAD Checkout | who works on a document, on which computer and in which folder. Only engineers, PLM Managers, PLM Administrators and System Managers see the computer and the folder (permission level 1), because a folder can hold the name of a person |
| PLM CAD Check-in | one check-in request: the files that were sent, and the result |
| PLM CAD Settings (single) | defaults for new parts, limits, and the map between file properties and part fields |

- **Names:** SolidWorks finds a file by its name and ignores case, so a name can exist once. `file_key` holds a hash of the name, because the database would also mix up names that differ in an accent.
- **Library parts** stand for an ERPNext Item and need no PLM Document.
- **Access:** a CAD record is as visible as its PLM Document (`cad/access.py`). A reference needs both of its documents. The record of a file points to the latest revision of its document. While that revision is a draft, a PLM Viewer does not see the CAD record; the earlier released PLM Document stays visible, with its files. A check-in is visible to its owner, PLM Managers, PLM Administrators and System Managers.
- **Settings:** a new site gets the default map at install. A patch gives it to sites that already have the app. A map that somebody has filled stays as it is.

## Reports, dashboards, workspaces

Script Reports: `PLM Where Used`, `PLM BOM Compare`, `PLM ECO History`. Dashboard `PLM Overview`, Number Cards and Dashboard Charts under `chatnext_plm/chatnext_plm/`, one Workspace and one Studio page per persona (docs/07).

## Links to ERPNext DocTypes

| PLM field | ERPNext DocType |
|---|---|
| PLM Item Revision.erpnext_item | Item |
| PLM Item Revision.item_group / stock_uom | Item Group / UOM |
| PLM BOM.erpnext_bom | BOM |
| PLM BOM Line.component (non-PLM parts) | Item |
| Reverse custom fields on Item/BOM | `plm_item_revision`, `plm_bom` (see 03 §2) |
| ECO impact (read-only queries) | Work Order, Bin, Stock Ledger Entry |

## Reading BOMs and indexes

`bom_data.structure_below` and `structure_above` read BOMs one level at a time from the part in question, so the time depends on that part's structure and not on the number of BOMs. Do not load all BOMs to answer a question about one part.

Frappe does not index Link fields by itself. Set `search_index` on a field when code filters on it and the table grows with use; `bench migrate` adds the index.

## Workflows

Frappe Workflow records are shipped as fixtures: one for Item Revision and one for ECO. BOMs have no Workflow record: their controller applies the Item Revision states and roles, keeps content fixed outside Draft, and allows only Draft and Cancelled ones to be deleted. The workflow's self-approval setting holds for every save, not only for the action button (`chatnext_plm/chatnext_plm/authorship.py`). Transitions are guarded by role: Engineer submits for review; Approver role(s) approve; PLM Manager can force-obsolete. ECO release is a system transition triggered when all required approvals are `Approved`; it releases the affected revisions/BOMs and enqueues the sync (03 §6).

## Permissions

Role names: `PLM Engineer`, `PLM Approver`, `PLM Manager`, `PLM Sync`, `PLM Viewer`, `PLM Planner`, `PLM Quality Manager`, `PLM Supplier`, `PLM Document Controller`, `PLM Administrator`. Engineer: create/read/write drafts. Approver: read plus approve action on ECO. PLM Manager: all, including config. Viewer: read on Released only. PLM Sync: write on `sync_*` and ERPNext link fields. The full matrix lives in `chatnext_plm/permissions_matrix.py` and docs/07.

## Audit

`track_changes` enabled on all PLM DocTypes; Frappe Version log is the audit trail.

## PLM Settings (single)

| Field | Type | Default | Used by |
|---|---|---|---|
| part_number_series | Data | PN-.##### | naming series for new part numbers; field placeholders in braces are refused and existing numbers stay |
| stale_checkout_days | Int | 7 | daily `remind_stale_checkouts`; 0 disables. Also the threshold of the Stale Checkouts card (7 when 0) |
| approval_reminder_days | Int | 3 | daily `remind_aging_approvals` (change orders), `remind_waiting_requests` (submitted change requests, and approved ones without a change order), `remind_stock_questions` (stock decisions asked of the planners) and `remind_waiting_reviews` (parts and BOMs in review that no submitted or approved change order releases); 0 disables |
| notify_manager_on_stale | Check | 0 | copies PLM Managers on stale check-out reminders |
| enable_release_sync | Check | 1 | when off, release does not queue an ERPNext sync and the hourly retry pauses; a manual retry still runs |
| scrap_sync_mode | Select | Reference Only | Adjust Qty adds each line's scrap % to the ERPNext BOM quantity, for BOMs synced from then on |
| practice_mode | Check | 0 | when on, the author of a change may approve it if every record in it is sample data; switched on `/plm/first-change` |
| cad_max_file_mb | Int | 25 | largest CAD file for preview and download, at most 50; 0 or empty means 25 |
| setup_closed | Check | 0 | hides the guided setup from the administrator's page; set by Finish or Dismiss, and by a patch on sites that already use PLM |
| checklist_closed | Check | 0 | hides the Getting started list from the administrator's page; set by Dismiss, and by the same patch |
| setup_step | Data | | the step that `/plm/setup` opens; hidden, written by the page |

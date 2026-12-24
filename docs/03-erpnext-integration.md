# 03 – ERPNext integration

Status: proposal (spec only). All data is synthetic. No code from any third-party PLM is reused.
DocType names follow docs/02-data-model.md: `PLM Item Revision`, `PLM BOM`, `PLM ECO`, `PLM Document`.

## 1. Principles

1. **ERPNext stays the system of record for execution** (Item, BOM, Work Order, Stock). PLM is the system of record for *engineering state*: revisions, approvals, change history.
2. **One-directional release**: PLM pushes to ERPNext only when a PLM object reaches a *Released* state. Drafts never appear in ERPNext as active records.
3. **Loose coupling**: PLM stores links to ERPNext records (Link fields), and ERPNext records get a small number of custom fields pointing back. PLM must be uninstallable without corrupting ERPNext data.
4. **Idempotent sync**: every sync step can be re-run; it matches by stored link, never by name guessing.
5. **ERPNext version**: target v16 (owner decision, issue #47).

## 2. Object mapping

| PLM object | ERPNext DocType | Direction | Rule |
|---|---|---|---|
| PLM Item Revision (released) | Item | PLM → ERP | Creates the Item on first release; later revisions update allowed fields on the same Item (see 3). |
| PLM BOM (released) | BOM | PLM → ERP | Creates a new submitted ERPNext BOM per released PLM BOM; the older ERP BOM of the same type and plant is deactivated (`is_active=0`). Only a Manufacturing (or untyped) BOM without a plant is set `is_default=1`; hooks on ERPNext BOM stop any other from becoming the default, including when ERPNext would pick it because the item has none. An ECO row releases one BOM, the Manufacturing one if there is one; the revision's Engineering BOM stays Draft until it is released from the BOM itself. |
| PLM BOM line | BOM Item | PLM → ERP | item_code resolved via the line's linked Item; qty and uom copied; `sequence` sets the row order (`idx`), unnumbered lines last. Reference designator, phantom, find number, notes, scrap % and the line id are kept in read-only `plm_*` fields. BOM Item has no scrap field, so ERPNext quantities include scrap only when PLM Settings `scrap_sync_mode` is Adjust Qty (default Reference Only), rounding a whole quantity up for units that take no fractions (4 Nos with 10% scrap becomes 5); it applies to BOMs synced from then on. |
| PLM Document | File (attachment) | PLM → ERP | Files of the Released documents linked to the Released revision are attached to the Item (after a part syncs, and when a linked document is released or made obsolete); PLM keeps the master copy. Anyone who can read the Item can read them. Upgrading attaches them to parts synced earlier (patch `attach_released_documents`). |
| PLM ECO | none (PLM-only) | n/a | ECO drives the release; ERPNext only sees its result. |
| Work Order | read-only reference | ERP → PLM | PLM shows "where used in open Work Orders" for impact analysis (see 5). |
| Bin / Stock Ledger | read-only reference | ERP → PLM | ECO impact view shows on-hand stock of affected items (see 5). |

### Custom fields added to ERPNext (installed by fixtures, prefixed `plm_`)

- Item: `plm_item_revision` (Link → PLM Item Revision), `plm_revision_label` (Data, read-only), `plm_lifecycle_state` (Data, read-only).
- BOM: `plm_bom` (Link → PLM BOM), `plm_revision_label` (Data, read-only).
- BOM Item (read-only): `plm_scrap_percent`, `plm_find_number`, `plm_reference_designator`, `plm_is_phantom`, `plm_notes`, `plm_bom_line_id`.

All are read-only in the ERPNext form to prevent drift; edits go through PLM.

## 3. Item sync

- **Creation**: on release of the first revision of a PLM Item Revision with no linked Item, create an Item with item_code from the PLM part number, item_group/uom/description from PLM fields, `plm_*` custom fields filled.
- **Revision update**: allowed in-place fields (description, weight, custom attributes) are updated. Fields that would invalidate history (item_code, stock_uom once stock exists) are **never** changed; if the ECO changes them, release is blocked with a validation message and the engineer must create a new Item (new part number).
- **Obsolete**: moving the PLM revision to *Obsolete* with no newer released revision sets Item `disabled=1`, unless open Work Orders or stock exist, in which case the revision shows `sync_status = Failed` with the blockers and the hourly retry (or a manual retry) disables the Item once they clear.
- **Variants**: a *template* revision (`is_template`, `attributes`) syncs as an Item with `has_variants=1`; a *variant* revision (`variant_of` = template part number, `attribute_values`) syncs as an Item with `variant_of` and attribute values. Rules live in `chatnext_plm/logic/variants.py`: the template must be Released, every attribute needs exactly one value, and a combination cannot repeat. Attribute sets are not changed after the Item exists. The attributes and their values must already exist as ERPNext **Item Attribute** records, or ERPNext refuses the Item and the sync is marked Failed. A variant whose template has no Item yet is retried. Configurators remain out of scope.

## 4. BOM sync

1. When a PLM BOM is released, build the ERPNext BOM payload from its lines (resolve every component to an ERPNext Item; fail the whole sync if any is unresolved, with the list).
2. Create and submit the ERPNext BOM linked to the parent Item.
3. Deactivate the previous PLM-created BOM for the same Item unless open Work Orders reference it (those finish on the old BOM; ERPNext keeps it submitted, only the default flag moves).
4. Write the new BOM name back to `PLM BOM.erpnext_bom` and set `sync_status`.
   Making a PLM BOM obsolete by hand clears the default flag of its ERPNext BOM and deactivates it; while open Work Orders use it, it stays active and `sync_status` is `Failed` until the retry succeeds.
5. Multi-level: a released ECO with several BOMs syncs children before parents so every sub-assembly BOM exists first.
6. Operations/routing, scrap items, and alternative items: v1 copies operations only if present in the PLM BOM; otherwise left for manual completion in ERPNext.

Sync status values on PLM objects: `Not Synced`, `Queued`, `Synced`, `Failed` (with `sync_error` text). A "Retry sync" button re-queues a failed object. A release made while release sync was off stays `Not Synced`; its form offers "Sync to ERPNext".

## 5. Read-only impact data from ERPNext

For an ECO, a server-side query (no write) reports:
- Open Work Orders (status Not Started / In Process / Stock Reserved / Stock Partially Reserved) whose BOM or produced item is affected.
- On-hand quantity (Bin) of each affected item and of its components.
- Open Purchase Orders / Sales Orders are listed as a stretch goal.

This is shown on the ECO form as an "Impact" section and is attached to the approval request.

## 6. Hooks and events used

Frappe `hooks.py` mechanisms (documented at https://frappeframework.com/docs/user/en/python-api/hooks and https://frappeframework.com/docs/user/en/basics/doctypes/controllers):

| Mechanism | Used for |
|---|---|
| `doc_events` on `Item`: `validate` | Block direct edits to `plm_*` fields and to PLM-controlled fields of a PLM-managed Item (unless the change comes from the sync service flag). |
| `doc_events` on `Item`: `on_trash` / `before_cancel` style checks | Prevent deletion of an Item linked to a PLM revision. |
| `doc_events` on `Item`: `before_rename` | Prevent renaming or merging away an Item linked to a PLM revision. |
| `doc_events` on `BOM`: `on_submit`, `on_cancel` | If a PLM-managed BOM is cancelled in ERPNext, mark the PLM BOM `sync_status = Failed` with a drift note and notify the owner. It is not retried automatically; a manual retry recreates the ERPNext BOM. |
| `doc_events` on `Work Order`: `before_validate` | Warn if the selected BOM is superseded (older PLM revision) and a newer released revision exists. |
| Controller events on PLM DocTypes (`on_update_after_submit`, workflow transitions) | Trigger release actions when workflow state becomes *Released*. |
| `frappe.enqueue` (background jobs, queue `default`) | Run sync after commit (`enqueue_after_commit`), so a failed sync never rolls back the approval. |
| `scheduler_events` (hourly) | Retry `Failed`/`Queued` syncs with back-off; daily drift check that compares linked Item/BOM fields to the PLM source. |
| `fixtures` | Ship the `plm_*` Custom Fields, roles, and workflows. |
| Notifications / `frappe.sendmail` and Assignment | Notify approvers, and owners when the automatic sync retries are used up. |
| `after_install` / `before_uninstall` | Create roles and custom fields; on uninstall, remove only `plm_*` custom fields and leave ERPNext records intact. |

Custom event published by PLM (via `frappe.publish_realtime` and a Python hook list `plm_release_hooks` that other apps may extend): `plm_released(doc)`, `plm_sync_failed(doc, error)`.

## 7. Permissions and roles

Sync runs as a dedicated system context (`frappe.set_user` to a service user with role `PLM Sync`), never as the approver, so permission rules of the approver cannot make a release partially succeed. Only `PLM Manager` can retry or override sync.

## 8. Failure handling

- Release in PLM is committed first; ERPNext sync is asynchronous. A failure leaves the PLM object *Released* with `sync_status = Failed` and visible error; it never reverts the approval.
- Each object syncs inside a database savepoint. If its handler raises, its ERPNext writes are rolled back before the `Failed` status and Sync Log row are saved.
- Unresolved links, locked fields, or open work orders yield *pre-release validation errors* where possible (checked synchronously at the approval step) so engineers learn before approval, not after.
- Each sync attempt writes a `PLM Sync Log` row (object, target, attempt, result, message). (Child table or small DocType; to be added to doc 02 by worker1's owner if accepted.)

## 9. Out of scope for v1

Configurators (rule-based variant generation), subcontracting BOMs, Manufacturing Settings changes, multi-company BOM replication, and two-way edits (ERPNext → PLM).

## 10. Test approach (for the later build phase)

Synthetic fixtures only: a 3-level product (finished good, two sub-assemblies, five raw items). Scenarios: first release, revision bump, ECO with blocked field change, cancel-in-ERP drift, retry after failure.

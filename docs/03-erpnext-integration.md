# 03 – ERPNext integration

Status: describes what is built. All data is synthetic.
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
| PLM BOM line | BOM Item | PLM → ERP | item_code resolved via the line's linked Item; qty and uom copied, with ERPNext's conversion factor to the Item's stock unit (without one the sync is Failed, since ERPNext would take 1); `sequence` sets the row order (`idx`), unnumbered lines last. Reference designator, phantom, find number, notes, scrap % and the line id are kept in read-only `plm_*` fields. A phantom line whose Item has a default BOM also sets ERPNext's own `is_phantom_item`, so Work Orders and Production Plans use its components. Without a BOM only the PLM mark is written, because ERPNext would leave the material out. BOM Item has no scrap field, so ERPNext quantities include scrap only when PLM Settings `scrap_sync_mode` is Adjust Qty (default Reference Only), rounding a whole quantity up for units that take no fractions (4 Nos with 10% scrap becomes 5); it applies to BOMs synced from then on. |
| PLM Document | File (attachment) | PLM → ERP | Files of the Released documents linked to the Released revision are attached to the Item (after a part syncs, and when a linked document is released or made obsolete); PLM keeps the master copy. Anyone who can read the Item can read them. Another app can keep a file off the Item (hook `plm_item_file_filters`, docs/13). Upgrading attaches them to parts synced earlier (patch `attach_released_documents`). |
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
- **Item code**: a new Item always gets the part number as its code, also when Stock Settings names Items by a series. Version 1.0.1 and older let ERPNext pick the code there, and each revision got its own Item. Such a part now keeps the Item of its latest synced revision. The planner pages find stock and Work Orders by the part number, so rename that Item to the part number. PLM allows this one rename. If the part has several Items, merge them into that one in ERPNext.
- **Revision update**: allowed in-place fields (description, weight, custom attributes) are updated. Fields that would invalidate history (item_code, stock_uom once stock exists) are **never** changed; if the ECO changes them, release is blocked with a validation message and the engineer must create a new Item (new part number).
  With "Convert Item description to clean HTML in transactions" in Stock Settings (on by default), ERPNext rewrites the description when it saves an Item. The sync and the daily check expect that text (`integration/item_text.py`), so it is not a difference.
- **Obsolete**: moving the PLM revision to *Obsolete* with no newer released revision sets Item `disabled=1`, unless there is stock, an open Work Order for the Item, an open order quantity or an active BOM that lists the Item, in which case the revision shows `sync_status = Failed` with the blockers and the hourly retry (or a manual retry) disables the Item once they clear.
  The hourly retries end after a few hours and the owner gets one message; from then on a daily job (`sync_jobs.disable_idle_items`) looks whether they are gone, and disables the Item then.
  The order quantities are those ERPNext keeps on Bin: ordered from suppliers or subcontractors, to deliver on Sales Orders, needed by Work Orders, and to send to subcontractors. ERPNext refuses a disabled Item when such an order is received, delivered or supplied. It does not count a closed order, a Sales Order on hold or the materials of a stopped Work Order, so these do not keep the Item enabled.
  A BOM counts if it is submitted and active and its own Item is enabled (`parent_boms.with_component`). ERPNext refuses a disabled component on Purchase Orders, Material Requests and Stock Entries, so the released assemblies could no longer be supplied.
  An Item that stays enabled is not re-ordered: the first sync after the part became obsolete sets its reorder levels to 0 (`integration/reorder.py`), names the old ones in a comment on the Item and sets the Item's PLM State to Obsolete. ERPNext would otherwise order more as the stock runs out. The rows stay, because ERPNext gives a variant without rows the levels of its template. For parts that were made obsolete before the upgrade, the daily job does this. A new release of the part does not put the levels back.
- **Variants**: a *template* revision (`is_template`, `attributes`) syncs as an Item with `has_variants=1`; a *variant* revision (`variant_of` = template part number, `attribute_values`) syncs as an Item with `variant_of` and attribute values. Rules live in `chatnext_plm/logic/variants.py`: the template must be Released, every attribute needs exactly one value, and a combination cannot repeat. Attribute sets are not changed after the Item exists. The attributes and their values must already exist as ERPNext **Item Attribute** records, or ERPNext refuses the Item and the sync is marked Failed. A variant whose template has no Item yet is retried. Adoption (`logic/adoption.py`) takes templates before their variants, stores the same fields, and skips a variant that breaks these rules, because its next revision could not be saved. Configurators remain out of scope.
  Each time a template Item is saved, ERPNext copies fields from it to its variants, by default also the Item Group, the weight and Disabled. `integration/variant_items.py` keeps the PLM values of the variants that PLM manages: name, description, Item Group, unit, Disabled, and the weight if the part has a mass. Every other field still comes from the template. When the sync creates a variant Item, it takes the same fields from the template at once, as ERPNext's own "Create Variant" does: batch and serial tracking, item defaults, taxes, unit conversions and whatever else Item Variant Settings lists. If ERPNext allows the variant another stock unit, the unit conversions are left out. A variant Item that already exists is not changed by this; saving the template Item in ERPNext brings it up to date. So making a template obsolete does not disable its Released variants, and releasing it again does not enable an obsolete one.

## 4. BOM sync

1. When a PLM BOM is released, build the ERPNext BOM payload from its lines (resolve every component to an ERPNext Item; fail the whole sync if any is unresolved, with the list).
2. Create and submit the ERPNext BOM linked to the parent Item. It gets the company of its plant, else the company of the part, and that company's currency. With neither, ERPNext uses its default company. A BOM that ERPNext already has keeps its company. Two ERPNext rules come first:
   - ERPNext replaces a BOM only by one of the same company and currency. So while submitted BOMs still use the BOM of an earlier revision, the new BOM keeps the company and currency of that BOM.
   - ERPNext wants the same currency in a BOM and in the BOMs of its lines. So when the components have default BOMs, the new BOM takes their currency, with ERPNext's exchange rate to the currency of its company. If those BOMs have different currencies, or ERPNext has no rate, nothing is made and `sync_status` is `Failed` with the reason.
3. Deactivate the previous PLM-created BOM for the same Item unless open Work Orders or Subcontracting Orders reference it (those finish on the old BOM; ERPNext keeps it submitted, only the default flag moves). A daily job deactivates it once no open order uses it. A stopped Work Order counts as open here, because it can be resumed. ERPNext refuses a Subcontracting Receipt if the BOM of its order is not active, so an order that is not completed or closed counts too.
4. Write the new BOM name back to `PLM BOM.erpnext_bom` and set `sync_status`.
   Making a PLM BOM obsolete by hand clears the default flag of its ERPNext BOM and deactivates it; while open Work Orders or Subcontracting Orders use it, it stays active and `sync_status` is `Failed` until a retry or the daily job succeeds. A change that retires a BOM without a new one does the same.
   If nothing replaces the BOM, it also stays active while an active ERPNext BOM or Subcontracting BOM names it. ERPNext has the same rule, and it refuses a Production Plan with an inactive sub-assembly BOM. `sync_error` lists what uses it. When one change retires the BOM and releases new BOMs for the assemblies, the new ones are made first (`integration/triggers.py`).
5. Multi-level: a released ECO with several BOMs syncs children before parents so every sub-assembly BOM exists first.
   An ERPNext BOM keeps the sub-assembly BOM it was made with. So when a sub-assembly gets a new BOM, the sync submits ERPNext's own BOM Update Log ("Replace BOM") for each older PLM-made BOM of the same type that a submitted BOM still uses. All parents then build from the new BOM; open Work Orders keep their materials. If ERPNext refuses the replacement, the new BOM stays and `sync_status` is `Failed` with the reason.
   The active ERPNext Subcontracting BOMs that name an older BOM of the same type and plant change to the new one in the same way (`integration/subcontracting_boms.py`), because a Subcontracting Order takes that BOM and not the default one. Subcontracting Orders that already exist keep their BOM.
   A BOM released before its item revision has no Item to belong to, so its sync fails; releasing the revision queues it again.
6. Operations, routing, quality inspection, secondary items and similar settings are not part of a PLM BOM. ERPNext keeps them:
   - A new ERPNext BOM starts as a copy of the one it replaces (`logic/production_setup.py`). PLM writes its own fields and lines over the copy. A line takes the operation, source warehouse and similar settings from the old line of the same Item. Operation times and secondary item quantities follow the BOM quantity, except fixed times and times for a batch.
   - If ERPNext refuses the copy, the sync leaves out the routing and the secondary items, and then all settings. It also leaves out all settings if the old BOM tracks semi-finished goods or belongs to another company. The BOM is still made. A comment on the PLM BOM and a message to its owner give the reason.
   - ERPNext locks a submitted BOM. To add operations, make a new version of the ERPNext BOM, or cancel and amend it. The copy keeps its PLM BOM. When it is submitted as the default BOM, or its original is cancelled, `PLM BOM.erpnext_bom` moves to it. The old version stays active if open Work Orders or Subcontracting Orders use it. The sync then compares it with PLM. If they are the same, it moves the BOMs above to it. If not, they stay where they are, so that the wrong version can be cancelled.

Sync status values on PLM objects: `Not Synced`, `Queued`, `Synced`, `Failed` (with `sync_error` text). A "Retry sync" button re-queues a failed object. A release made while release sync was off stays `Not Synced`; its form offers "Sync to ERPNext".

## 5. Read-only impact data from ERPNext

For an ECO, a server-side query (no write) reports:
- Open Work Orders (status Not Started / In Process / Stock Reserved / Stock Partially Reserved) whose BOM or produced item is affected.
- On-hand quantity (Bin) of each affected item and of its components, per warehouse.
- Quantities still to receive on open Purchase Orders, and still to deliver on open Sales Orders (status To Receive / To Deliver, billed or not, To Pay while an advance payment is awaited, or On Hold), in the stock unit, for the affected items and their components. What subcontractors still have to deliver of them counts as purchased: open Subcontracting Orders, and Purchase Order lines with the item as the finished good, less what Subcontracting Orders already cover.

This is the ECO's Impact Summary. Submitting records it for the approvers.

## 6. Hooks and events used

All are declared in `chatnext_plm/hooks.py`.

| Mechanism | Used for |
|---|---|
| `doc_events` on `Item`: `validate` | Block direct edits to `plm_*` fields and to PLM-controlled fields of a PLM-managed Item (unless the change comes from the sync service flag). |
| `doc_events` on `Item`: `on_trash` | Prevent deletion of an Item linked to a PLM revision. |
| `doc_events` on `Item`: `before_rename` | Prevent renaming or merging away an Item linked to a PLM revision, except to its own part number. |
| `doc_events` on `BOM`: `before_validate`, `before_update_after_submit` | Only a Manufacturing PLM BOM may be marked default. |
| `doc_events` on `BOM`: `on_submit`, `on_update_after_submit`, `on_cancel` | Take back a default that ERPNext gave to a BOM of another type. |
| `doc_events` on `File`: `before_validate`, `on_trash` | The files behind document versions cannot be changed or removed. |
| `doc_events` on `Version`: `before_insert` | Keep private fields out of the change history. |
| `doc_events` on `BOM`: `on_cancel` | If a PLM-managed BOM is cancelled in ERPNext, mark the PLM BOM `sync_status = Failed` with a drift note and notify the owner. It is not retried automatically; a manual retry recreates the ERPNext BOM. |
| `doc_events` on `Work Order`: `before_validate` | Warn if the selected BOM is superseded or retired while a revision of the part is released. Otherwise warn if the part to make is Obsolete in PLM. |
| `doc_events` on `Subcontracting Order`: `before_validate` | Warn once for each BOM on it that is superseded or retired while a revision of the part is released, and about parts that are Obsolete in PLM. |
| `doc_events` on `Purchase Order` and `Material Request`: `before_validate` | Warn if a line orders a part that is Obsolete in PLM, also as the finished part of a subcontracting order. A Material Request warns only when its type is Purchase or Subcontracting. |
| `doc_events` on `PLM Item Revision` / `PLM BOM`: `on_update` | Queue the sync when a record becomes Released or Obsolete from its form. For a part, mail the owners of open orders (`buyers.py`). |
| `chatnext_plm_on_eco_release` hook | Queue the sync for everything an ECO releases, and mail the planners and the owners of open orders. Other apps may add their own handlers. |
| `plm_sync_handlers` hook | The function that syncs each PLM DocType. |
| `frappe.enqueue` (`enqueue_after_commit`) | Run the sync after commit, so a failed sync never rolls back a release. |
| `scheduler_events` | Hourly: retry `Failed`/`Queued` syncs with back-off, up to 5 attempts. The retry pauses while the sync is off in PLM Settings. A release or retirement starts the count again. Daily: compare the linked Items (with the weight, if the part has a mass) and BOMs with the PLM source and flag drift, and flag a BOM line that ERPNext counted one for one for want of a unit conversion, and a replaced BOM that other BOMs still use. A drifted BOM is not retried automatically, because a submitted BOM cannot be rewritten. A manual retry compares it again and leaves it Failed while it differs. It also starts the count again, so the hourly job compares the BOM up to four more times and marks it Synced once ERPNext is corrected. Whether other BOMs still use a replaced BOM is left to the daily check, because ERPNext moves them in a queued job after the retry. |
| `fixtures` | Ship the roles, the `plm_*` Custom Fields and the workflows. |
| `after_install` / `before_uninstall` | Create the custom fields; on uninstall, remove only those and leave ERPNext records intact. Installing again clears the PLM links that point to records of the earlier installation, so those Items and BOMs can be edited, and adopted again. |

PLM Settings **Enable Release Sync** switches queueing off.

## 7. Permissions and roles

The release job runs as `Administrator`, not as the person who released, so their permissions cannot leave a release half synced. `PLM Manager`, `PLM Administrator` and `System Manager` can retry a Failed sync.

## 8. Failure handling

- The release is committed first; ERPNext sync is asynchronous. A failure leaves the PLM object *Released* with `sync_status = Failed` and a visible error; it never reverts the approval.
- Each object syncs inside a database savepoint. If its handler raises, its ERPNext writes are rolled back before the `Failed` status and Sync Log row are saved.
- Unresolved links, locked Item fields and open Work Orders are reported by the sync, not checked before approval.
- Each sync attempt writes a `PLM Sync Log` row (see docs/02).
- When the automatic retries are used up, the record's owner is mailed, or the PLM Managers
  when the owner is Administrator or has a disabled account. The hourly retry sends each person one
  message about all their records that ran out of retries in that run. The daily check does the same for
  the BOMs that differ in ERPNext. It sends nothing for an Item, because the hourly retry corrects it or reports why it cannot.

## 9. Out of scope for v1

Configurators (rule-based variant generation), subcontracting BOMs, Manufacturing Settings changes, multi-company BOM replication, and two-way edits (ERPNext → PLM).

## 10. Tests

Plans are tested in `tests/test_sync_logic.py`, and the service, triggers, retries and drift check in the other `tests/test_sync_*.py` and `tests/test_release_triggers.py`, with a stand-in for Frappe. Behaviour on a real site needs a bench.

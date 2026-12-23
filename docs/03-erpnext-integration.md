# Chatnext PLM — ERPNext Integration

Direction: one-way, PLM -> ERPNext, on release. ERPNext is never read back into PLM in v1.
Target: ERPNext Item, BOM, Work Order, Stock (version: see `05-open-questions.md`, Q3). Original text.

## 1. Mapping
| PLM | ERPNext | Notes |
|---|---|---|
| PLM Item | Item | `item_code` = PLM `item_code`; `item_name`, `description`, `item_group`, `stock_uom` copied. |
| PLM Item Revision (Released) | Item (fields) | Custom fields on Item: `plm_item`, `plm_revision`, `plm_managed` (Check). Revision change updates these; the Item code does not change. |
| PLM BOM (Released) | BOM | One ERPNext BOM per released PLM BOM revision. `item` from the revision's PLM Item; lines map `component_revision.plm_item.erpnext_item` -> `item_code`, `qty`, `uom`, `scrap_percent` -> `scrap`; `sub_bom` -> `bom_no`. Custom field `plm_bom` on BOM. |
| Superseded PLM BOM | BOM | Previous ERPNext BOM set `is_active = 0`, `is_default = 0`; the new one becomes default. Submitted BOMs are never edited. |
| Obsolete Item Revision (last) | Item | `disabled = 1`. |
| PLM Document | none in v1 | Files stay in PLM; Item gets a read-only link list to released documents (custom HTML field). |

Work Orders and Stock are consumers only: they reference the synced Item/BOM. PLM never creates or edits Work Orders or Stock Entries. Open Work Orders keep the BOM they were created with; a report lists open Work Orders using a BOM that was superseded.

## 2. Sync flow
1. A PLM Item Revision or PLM BOM reaches `Released` (via ECO implementation or direct workflow).
2. `on_update_after_submit`-style hook (`on_change` for non-submittable doctypes) detects the status transition to Released and, if `PLM Settings.erpnext_sync_enabled` and `auto_sync_on_release`, enqueues `chatnext_plm.sync.release(doctype, name)` with `frappe.enqueue` (queue `short`, `enqueue_after_commit=True`).
3. The job is idempotent: it looks up the target by the stored link (`erpnext_item` / `erpnext_bom`), creates or updates, and writes a PLM Sync Log row.
4. Order for an ECO: Items first, then BOMs bottom-up (sub-assemblies before parents), so `bom_no` links resolve.
5. Failure: log `Failed` with the error, retry with backoff (3 tries); then leave for manual "Retry Sync" button (PLM Manager). A failed sync never rolls back the release; the document shows a "Sync pending/failed" indicator.
6. Manual actions: "Sync to ERPNext" on a Released record; scheduled job `chatnext_plm.sync.retry_failed` (hourly).

## 3. Hooks and events (hooks.py)
- `doc_events`:
  - PLM Item Revision / PLM BOM / PLM Document: `validate` (immutability, cycle check), `on_update` (release detection -> enqueue sync), `on_trash` (block delete when released).
  - PLM ECO: `on_update` (approval aggregation), custom method `implement` run from the workflow transition Approved -> Implemented.
  - Item, BOM (ERPNext): `validate` — if `plm_managed`, reject edits of PLM-owned fields unless `frappe.flags.in_plm_sync` is set; BOM `before_cancel` warns if linked to a PLM BOM.
- `scheduler_events`: hourly `retry_failed`; daily `check_stale_checkouts` (notify when a document is checked out for more than N days).
- `fixtures`: Custom Field (Item, BOM), Role, Workflow, Workflow State, Workflow Action Master, Property Setter if needed.
- `after_install`: create roles and default PLM Settings.
- Realtime: `frappe.publish_realtime("plm_sync_done")` to refresh the form.
- Permissions: sync runs as a dedicated service user with Item/BOM write access, not as the releasing user.

## 4. Edge cases
- Item exists in ERPNext before PLM: first sync links by `item_code` only if the PLM Manager enables "adopt existing Item"; otherwise fail with a clear message.
- Component without an ERPNext Item: sync the component first or fail the BOM with the list of missing items.
- UOM or Item Group missing: fail with message; no auto-creation of masters.
- Concurrency: sync takes a row lock on the PLM record (`frappe.db.get_value(..., for_update=True)`).
- Cancelled/reverted ECO after sync is impossible: Implemented is terminal; corrections go through a new ECO.
- Multi-company BOMs: v1 uses the default company from PLM Settings (Q in 05).

## 5. Testing approach (for later phases)
Frappe `FrappeTestCase` with synthetic Items/BOMs; test idempotency, ordering, failure/retry, and edit blocking.

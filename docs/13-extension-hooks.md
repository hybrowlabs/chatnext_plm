# Extension hooks

Another Frappe app adds to Chatnext PLM through its own `hooks.py`, with no change to this app.
This app never imports an add-in; it only looks up the dotted paths. Handlers run in the order
of the installed apps. The stub add-in in `tests/stub_addin/` fills every hook and
`tests/test_extension_hooks.py` exercises it. None of this has been run on a site yet.

```python
# your_app/hooks.py
plm_release_guards = ["your_app.plm.release_guard"]
plm_cad_parsers = {"xyz": "your_app.plm.parse_xyz"}   # the only mapping; the rest are lists
```

| Hook | Called with | Returns | When |
|---|---|---|---|
| `plm_release_guards` | `doc` | nothing, a reason, or a list of reasons | A part revision, BOM, document or ECO is about to become Released, including the revisions an ECO releases. A reason refuses the release. |
| `plm_bom_validators` | `doc` | as above | Every save of a PLM BOM. |
| `plm_approval_gates` | `doc` (the ECO), `user` | as above | A save that records an approval on an ECO. Rejections are not gated. |
| `plm_lifecycle_events` | `doctype, name, old_state, new_state` | ignored | A PLM record changed state, inside the same transaction; an exception undoes the change. Creation has `old_state` `None`. Adopting existing ERPNext records is not announced. |
| `plm_webhook_events` | `payload`: `doctype, name, from_state, to_state, user` | ignored | The same changes, in a background job after commit. This app's own handler posts them to the endpoints in PLM Extension Registry ([14](14-webhooks-and-api.md)); another app's handler does its own delivery, signing and retries. |
| `plm_impact_providers` | `eco` | `{"title": str, "lines": [str]}` or nothing | ECO impact is computed; the section is stored in `impact_summary`. |
| `plm_sync_extensions` | `doctype, name, target` (the ERPNext Item or BOM) | ignored | After an ERPNext sync, inside its savepoint. An exception rolls the whole sync back and marks it Failed, so it is retried: handlers must be idempotent. |
| `plm_item_file_filters` | `doc` (the PLM Document), `item` (the name of the ERPNext Item) | `False` to keep the file off the Item | The app updates the PLM files on an Item: after a part syncs, and when a linked document is released or made obsolete. A refused file is not attached, and a copy that the app attached earlier is removed. An exception changes no file. It fails the sync of the part, which is retried. If a document change started the update, that job fails and the next sync of the part updates the files. |
| `plm_document_download_transformers` | `document, filename, content` (bytes) | bytes | A controlled file is served by the supplier download, by the CAD download or parsed for a CAD preview. Each gets the previous one's result. |
| `plm_cad_parsers` | `data, triangles, segments` | summary fields, e.g. `{"units": "mm"}` | Check-in and preview of a file with that extension. Append 9 numbers per triangle and 6 per segment; raise `chatnext_plm.logic.cad.CadError` with a message for bad files. Built-in formats cannot be replaced. |
| `plm_abac_checks` | `doc, ptype, user` | `False` to refuse | Permission check of one PLM record. It can only take access away. Not asked for Administrator. |
| `plm_form_sections` | `doc` | `{"title": str, "rows": [[label, value]]}` or nothing | The desk form of a PLM record is shown, to a user who may read it. Shown as text. |
| `plm_ai_context_providers` | `doc` | as above | `chatnext_plm.extensions.get_ai_context(doctype, name)`, for a user who may read the record. This app calls no model. |

The older `chatnext_plm_on_eco_release` and `plm_sync_handlers` hooks still work.

## Limits

- A new `plm_item_file_filters` handler acts on an Item the next time the app updates its files. To apply it to all
  Items at once, call `chatnext_plm.integration.item_files.refresh(item)` for each Item in a patch of the add-in.
  After the add-in is uninstalled, nothing refuses its files. The next update attaches them to the Item again.
- `plm_abac_checks` decides single records. To narrow lists as well, the add-in also sets
  Frappe's own `permission_query_conditions` for the DocType; Frappe combines it with this app's.
  Code that reads with `frappe.get_all` applies neither.
- Download transformers see only what this app serves. A user with read access to a File can
  still fetch `/private/files/...` from Frappe directly.

# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

"""Scheduler entry points for ERPNext sync retry and drift checks.

The per-object work is delegated to handlers registered in hooks.py under
`plm_sync_handlers` ({doctype: dotted path}); each handler takes the document
name and raises on failure. Policy lives in chatnext_plm.logic.sync_queue / drift.
"""

import frappe
from frappe.utils import now_datetime

from chatnext_plm import extensions
from chatnext_plm.api.guard import readable_refusals, require_names
from chatnext_plm.chatnext_plm import notifications
from chatnext_plm.integration import bom_drift, item_text
from chatnext_plm.logic import drift, sync, sync_queue

SYNCED_DOCTYPES = {"PLM Item Revision": "Item", "PLM BOM": "BOM"}
TARGET_FIELDS = {"PLM Item Revision": "erpnext_item", "PLM BOM": "erpnext_bom"}
RETRY_BATCH = 50
SAVEPOINT = "plm_sync"


def _handlers():
	# Frappe returns {doctype: [path per app]}, or an empty list when nothing is hooked.
	hooked = frappe.get_hooks("plm_sync_handlers") or {}
	return {dt: paths[-1] for dt, paths in hooked.items()}


def write_log(doctype, name, outcome, target=None):
	log = outcome["log"]
	frappe.get_doc(
		{
			"doctype": "PLM Sync Log",
			"object_type": SYNCED_DOCTYPES[doctype],
			"source_doctype": doctype,
			"source": name,
			"target_doctype": SYNCED_DOCTYPES[doctype] if target else None,
			"target": target,
			**log,
		}
	).insert(ignore_permissions=True)


def run_one(doctype, name, spent=None):
	"""Run the registered handler for one object and persist status plus log row.

	A record that has no automatic retries left is added to the list ``spent``, for a caller that
	sends one message about all of them, or else reported here.
	"""
	handler = _handlers().get(doctype)
	if not handler:
		return None
	# The release job, the hourly retry and a manual retry can reach one record together.
	# The row lock makes the second wait; the commit first gives it a transaction that
	# sees what the first one made, so it does not create a second ERPNext record.
	frappe.db.commit()  # gate: ok - background job: keep each record's result
	row = frappe.db.get_value(doctype, name, ["name", "sync_attempts"], as_dict=True, for_update=True)
	if not row:
		return None  # removed sample data: deleted while it waited for its sync
	attempts = row.sync_attempts or 0
	error = target = None
	# A handler that raises part-way must not leave ERPNext half changed: the job still
	# commits the status and log below, so undo the handler's own writes first.
	frappe.db.savepoint(SAVEPOINT)
	try:
		res = frappe.get_attr(handler)(name)
		if isinstance(res, dict) and res.get("action") == "blocked":
			# Handlers report blocked plans by return value rather than raising.
			error = "; ".join(res.get("errors") or ["Sync blocked"])
		else:
			made = frappe.db.get_value(doctype, name, TARGET_FIELDS[doctype])
			extensions.after_sync(doctype, name, made)
			# The link can outlive a force-deleted ERPNext record, and the log refuses a missing one.
			target = made if made and frappe.db.exists(SYNCED_DOCTYPES[doctype], made) else None
	except Exception as exc:
		error = str(exc) or "Sync failed"
		frappe.db.rollback(save_point=SAVEPOINT)  # gate: ok - rolls back to the savepoint only
		frappe.log_error(title=f"PLM sync failed: {doctype} {name}")
	result = sync_queue.outcome(attempts, error, now_datetime())
	frappe.db.set_value(
		doctype,
		name,
		{k: v for k, v in result.items() if k != "log"},
		update_modified=False,
	)
	write_log(doctype, name, result, target)
	if sync_queue.exhausted(result["sync_status"], result["sync_attempts"]):
		record = (doctype, name, result["sync_error"])
		if spent is None:
			_notify([record])
		else:
			spent.append(record)
	return result["sync_status"]


GAVE_UP = "ERPNext sync failed%s, automatic retries stopped"
DIFFERS = "ERPNext BOM differs from PLM%s"


def _notify(records, what=GAVE_UP):
	"""No automatic retry will help: somebody has to fix the cause and retry by hand.

	records are (DocType, name, error). Each person gets one message about all of theirs.
	"""
	theirs = {}
	for record in records:
		for user in notifications.user_or_managers(frappe.db.get_value(*record[:2], "owner")):
			theirs.setdefault(user, []).append(record)
	readers = {}
	for user, found in theirs.items():
		readers.setdefault(tuple(found), []).append(user)
	for found, users in readers.items():
		doctype, name, error = found[0]
		if len(found) == 1:
			subject = "%s: %s" % (name, what % "")
			notifications._send(
				recipients=users, subject=subject,
				message=notifications.linked("%s. %s" % (subject, error), doctype, name),
				reference_doctype=doctype, reference_name=name)
		else:
			notifications._send(
				about="PLM Sync Log", recipients=users,
				subject=what % (" for %d records" % len(found)),
				message="<br>".join(notifications.linked(why, kind, record) for kind, record, why in found))


def _sync_is_off():
	return frappe.db.get_single_value("PLM Settings", "enable_release_sync") == 0


def retry_due_syncs():
	"""Hourly: retry Queued/Failed objects whose back-off has elapsed, unless the sync is off."""
	if _sync_is_off():
		return
	now = now_datetime()
	spent = []
	try:
		for doctype in SYNCED_DOCTYPES:
			records = frappe.get_all(
				doctype,
				# Spent records stay Failed until a manual retry; left in, they would fill the page.
				filters={"sync_status": ["in", list(sync_queue.RETRYABLE)],
				         "sync_attempts": ["<", sync_queue.MAX_ATTEMPTS]},
				fields=["name", "sync_status", "sync_attempts", "last_sync_attempt"],
				limit=500,
			)
			for rec in sync_queue.select_due(records, now, RETRY_BATCH):
				run_one(doctype, rec["name"], spent)
	except Exception:
		frappe.db.rollback()  # gate: ok - background job: drops only the record that failed
		raise
	finally:
		# Also when the run is cut short: these records are not tried again, so nobody else tells.
		_notify(spent)
		frappe.db.commit()  # gate: ok - background job: keep the messages if the run failed


@frappe.whitelist(methods=["POST"])
def retry_sync(doctype, name):
	"""Manager action: queue a failed or never-synced release and run it in the background."""
	require_names(doctype, name)
	if doctype not in SYNCED_DOCTYPES:
		frappe.throw(frappe._("Not a synced DocType"))
	frappe.has_permission(doctype, "write", name, throw=True)
	row = frappe.db.get_value(doctype, name, ["sync_status", "state"], as_dict=True)
	if not row:
		frappe.throw(frappe._("{0} {1} does not exist").format(
			frappe._(doctype), frappe.utils.escape_html(name)), frappe.DoesNotExistError)
	with readable_refusals():
		values = sync_queue.manual_retry(row.sync_status, frappe.get_roles(), row.state)
	frappe.db.set_value(doctype, name, values)
	frappe.enqueue(run_one, doctype=doctype, name=name, enqueue_after_commit=True)
	return values["sync_status"]


def retire_idle_boms():
	"""Daily: deactivate the ERPNext BOMs of Obsolete PLM BOMs that nothing uses any more.

	The sync leaves a BOM active while open orders or other BOMs use it, and those outlast its retries.
	"""
	if _sync_is_off():
		return
	from chatnext_plm.integration import service

	# One that is still the default waits for the sync of the BOM that replaces it.
	active = frappe.get_all(
		"BOM", filters={"docstatus": 1, "is_active": 1, "is_default": 0, "plm_bom": ["is", "set"]},
		fields=["name", "item"])
	items = {erp.name: erp.item for erp in active}
	for bom in active and frappe.get_all(
			"PLM BOM", filters={"state": "Obsolete", "erpnext_bom": ["in", list(items)]},
			fields=["name", "item_revision", "erpnext_bom", "bom_type", "plant"]):
		if not _successor_missing(bom.item_revision) and not service.reasons_to_stay_active(
				bom, items[bom.erpnext_bom]):
			run_one("PLM BOM", bom.name)


def disable_idle_items():
	"""Daily: disable the Items of Obsolete parts that had stock or open orders until now.

	Stock outlasts the hourly retries. Those take a record first, and end with a message about it,
	so a run here that fails sends none.
	"""
	if _sync_is_off():
		return
	from chatnext_plm.integration import service

	for name in frappe.get_all("PLM Item Revision", pluck="name", filters={
			"state": "Obsolete", "sync_status": sync_queue.FAILED,
			"sync_attempts": [">=", sync_queue.MAX_ATTEMPTS], "erpnext_item": ["is", "set"]}):
		if service.can_obsolete(name):
			run_one("PLM Item Revision", name, spent=[])


def _successor_missing(item_revision):
	"""Whether the part has a Released BOM that did not reach ERPNext yet."""
	part = frappe.db.get_value("PLM Item Revision", item_revision, "part_number")
	revisions = frappe.get_all("PLM Item Revision", filters={"part_number": part}, pluck="name")
	return frappe.db.exists("PLM BOM", {
		"item_revision": ["in", revisions], "state": "Released", "erpnext_bom": ["is", "not set"]})


def daily_drift_check():
	"""Daily: compare linked Items and BOMs with PLM; flag drift on the PLM object."""
	_check_items()
	found = []
	try:
		for name, message in bom_drift.find():
			# A submitted BOM cannot be rewritten by a retry, so a person has to act.
			_flag(name, "PLM BOM", message, sync_attempts=sync_queue.MAX_ATTEMPTS)
			found.append(("PLM BOM", name, message))
	except Exception:
		frappe.db.rollback()  # gate: ok - background job: _flag committed what was found
		raise
	finally:
		# Also when the run is cut short: the next check skips a BOM that is Failed already.
		_notify(found, DIFFERS)
		frappe.db.commit()  # gate: ok - background job: keep the messages if the run failed


def _check_items():
	for name in frappe.get_all(
		"PLM Item Revision",
		# Superseded revisions share the Item, which carries the newer values.
		filters={"state": "Released", "sync_status": "Synced", "erpnext_item": ["is", "set"]},
		pluck="name",
	):
		# Read again: _flag commits, so the Item below may be newer than the list above.
		rev = frappe.db.get_value(
			"PLM Item Revision", name,
			["name", "part_number", "revision", "title", "state", "sync_status", "erpnext_item",
			 "description", "item_group", "stock_uom", "mass_kg"], as_dict=True)
		if not rev or rev.state != "Released" or rev.sync_status != "Synced":
			continue
		# Compare with what the sync writes, including its fallbacks for empty fields.
		expected = sync.item_values_from_revision(rev)
		fields = {f: f for f in (*drift.ITEM_FIELDS, *sync.WEIGHT_FIELDS) if f in expected}
		actual = frappe.db.get_value("Item", rev.erpnext_item, list(fields), as_dict=True)
		if not actual:
			_flag(rev.name, "PLM Item Revision", "Linked Item no longer exists")
			continue
		if not rev.description and not actual.description:
			# An adopted Item never got the title that the sync writes here.
			expected["description"] = None
		for side in (expected, actual):
			side["description"] = item_text.as_stored(side["description"], expected["item_name"])
		diffs = drift.diff_fields(expected, actual, fields)
		if diffs:
			_flag(rev.name, "PLM Item Revision", drift.summarize(diffs))


def _flag(name, doctype, message, **values):
	frappe.db.set_value(
		doctype,
		name,
		{"sync_status": sync_queue.FAILED, "sync_error": "Drift: " + message[:900], **values},
		update_modified=False,
	)
	write_log(doctype, name, {"log": {"attempt": 0, "result": "Failed", "message": "Drift: " + message, "timestamp": now_datetime()}})
	# A run that is cut short keeps what it found so far.
	frappe.db.commit()  # gate: ok - background job: keep each record's result

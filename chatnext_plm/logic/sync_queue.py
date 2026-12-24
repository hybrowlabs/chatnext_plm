# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

"""Framework-free retry policy and status rules for ERPNext sync (Item/BOM).

Statuses: Not Synced, Queued, Synced, Failed. Each attempt yields a PLM Sync Log
row. Failed objects are retried with exponential back-off up to MAX_ATTEMPTS;
after that they wait for a manual retry by a PLM Manager.
"""

from datetime import datetime, timedelta

NOT_SYNCED = "Not Synced"
QUEUED = "Queued"
SYNCED = "Synced"
FAILED = "Failed"
SYNC_STATUSES = (NOT_SYNCED, QUEUED, SYNCED, FAILED)

MAX_ATTEMPTS = 5
BASE_DELAY_MINUTES = 5
MAX_DELAY_MINUTES = 6 * 60

RETRYABLE = (QUEUED, FAILED)


def backoff_delay(attempts):
	"""Delay before the next try after *attempts* failed attempts (>=1)."""
	if attempts < 1:
		return timedelta(0)
	minutes = min(BASE_DELAY_MINUTES * 2 ** (attempts - 1), MAX_DELAY_MINUTES)
	return timedelta(minutes=minutes)


def is_due(status, attempts, last_attempt, now):
	"""True when an object should be (re)tried now.

	Queued with no attempts is always due. Failed is due once the back-off has
	elapsed and attempts < MAX_ATTEMPTS.
	"""
	if status not in RETRYABLE:
		return False
	if attempts >= MAX_ATTEMPTS:
		return False
	if attempts == 0 or last_attempt is None:
		return True
	return now >= last_attempt + backoff_delay(attempts)


def select_due(records, now, limit=50):
	"""Pick due records (dicts with sync_status, sync_attempts, last_sync_attempt), oldest first."""
	due = [
		r
		for r in records
		if is_due(r.get("sync_status"), r.get("sync_attempts") or 0, r.get("last_sync_attempt"), now)
	]
	due.sort(key=lambda r: r.get("last_sync_attempt") or datetime.min)
	return due[:limit]


def exhausted(status, attempts):
	return status == FAILED and attempts >= MAX_ATTEMPTS


def outcome(attempts, error=None, now=None):
	"""Result of one attempt: new status/attempts/error plus the sync log row."""
	now = now or datetime.now()
	attempts += 1
	if error:
		message = str(error)[:1000]
		return {
			"sync_status": FAILED,
			"sync_attempts": attempts,
			"sync_error": message,
			"last_sync_attempt": now,
			"log": {"attempt": attempts, "result": "Failed", "message": message, "timestamp": now},
		}
	return {
		"sync_status": SYNCED,
		"sync_attempts": 0,
		"sync_error": "",
		"last_sync_attempt": now,
		"log": {"attempt": attempts, "result": "Success", "message": "", "timestamp": now},
	}


def manual_retry(status, user_roles, state=None):
	"""A PLM Manager may re-queue a Failed object, or a Released one that was never queued
	(release sync was off). Attempts reset. Returns the reset values."""
	if not {"PLM Manager", "PLM Administrator", "System Manager"} & set(user_roles):
		raise PermissionError("Only a PLM Manager can retry a sync")
	if status != FAILED and not (status == NOT_SYNCED and state == "Released"):
		raise ValueError("Only a failed sync, or a release that was never synced, can be run")
	return {"sync_status": QUEUED, "sync_attempts": 0, "sync_error": ""}

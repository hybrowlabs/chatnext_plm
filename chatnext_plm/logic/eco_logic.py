# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

"""Framework-free ECO state machine and approval routing.

Controllers in the PLM ECO DocType call these functions; nothing here imports frappe.
"""
from chatnext_plm.logic.effectivity import order_key

DRAFT = "Draft"
SUBMITTED = "Submitted"
IN_APPROVAL = "In Approval"
APPROVED = "Approved"
RELEASED = "Released"
REJECTED = "Rejected"
CANCELLED = "Cancelled"

STATES = (DRAFT, SUBMITTED, IN_APPROVAL, APPROVED, RELEASED, REJECTED, CANCELLED)

PENDING = "Pending"
DECIDED_APPROVED = "Approved"
DECIDED_REJECTED = "Rejected"
DECISIONS = (PENDING, DECIDED_APPROVED, DECIDED_REJECTED)

# state -> allowed next states
TRANSITIONS = {
	DRAFT: (SUBMITTED, IN_APPROVAL, CANCELLED),
	SUBMITTED: (IN_APPROVAL, DRAFT, CANCELLED),
	IN_APPROVAL: (APPROVED, REJECTED, CANCELLED),
	APPROVED: (RELEASED, CANCELLED),
	REJECTED: (DRAFT,),
	RELEASED: (),
	CANCELLED: (),
}

TERMINAL_STATES = (RELEASED, CANCELLED)


def can_transition(current, target):
	return target in TRANSITIONS.get(current, ())


def assert_transition(current, target):
	if current not in TRANSITIONS:
		raise ValueError(f"Unknown ECO state: {current}")
	if not can_transition(current, target):
		raise ValueError(f"ECO cannot move from {current} to {target}")


def build_approval_rows(approver_roles, existing=None, stages=None):
	"""Return one Pending approval row per distinct role, keeping existing decisions.

	approver_roles: iterable of role names (order preserved, duplicates dropped).
	existing: iterable of dicts with approver_role/decision to preserve.
	stages: {role: stage} of the ECO type; it overrides the stage of a kept row.
	"""
	kept = {r["approver_role"]: dict(r) for r in (existing or [])}
	rows = []
	for role in dict.fromkeys(approver_roles):
		row = kept.get(role) or {"approver_role": role, "decision": PENDING}
		if stages is not None:
			row["stage"] = stages.get(role) or 0
		rows.append(row)
	return rows


def _stage(row):
	return int(row.get("stage") or 0)


def current_rows(approvals):
	"""The Pending rows that can be decided now: those of the lowest pending stage."""
	pending = [r for r in approvals if (r.get("decision") or PENDING) == PENDING]
	first = min(map(_stage, pending), default=0)
	return [r for r in pending if _stage(r) == first]


def _text(value):
	return "" if value is None else str(value)


def approvals_key(approvals):
	"""The parts of the approval rows that only a recorded decision may change."""
	return [(_stage(r), *(_text(r.get(k)) for k in ("approver_role", "user", "decision", "comment")))
		for r in approvals]


# Effectivity mode -> the pair of fields that holds its range.
EFFECTIVITY_RANGES = {
	"Date": ("effective_from", "effective_to"),
	"Serial": ("serial_from", "serial_to"),
	"Lot": ("lot_from", "lot_to"),
}
SIGNED_OFF_FIELDS = ("eco_type", "reason", "requested_by", "source_ecr", "change_class", "effectivity_mode",
	*(f for pair in EFFECTIVITY_RANGES.values() for f in pair))


def effectivity_errors(eco):
	"""Problems with the effectivity of an ECO: a mode takes its own range only, from its start."""
	mode = eco.get("effectivity_mode")
	problems = []
	for name, (start, end) in EFFECTIVITY_RANGES.items():
		if name != mode and (eco.get(start) or eco.get(end)):
			problems.append(f"A {name} range needs effectivity mode {name}")
	if mode in EFFECTIVITY_RANGES:
		start, end = EFFECTIVITY_RANGES[mode]
		if not eco.get(start):
			problems.append(f"{mode} effectivity needs a start")
		elif eco.get(end) and order_key(eco[end]) < order_key(eco[start]):
			label = "Effective" if mode == "Date" else mode
			problems.append(f"{label} To cannot be before {label} From")
	return problems


def signoff_terms(eco):
	"""Class, effectivity and source request, a line each; empty when none is recorded."""
	lines = []
	if eco.get("change_class"):
		lines.append(f"{eco.get('change_class')} change")
	mode = eco.get("effectivity_mode")
	if mode in EFFECTIVITY_RANGES:
		start, end = (_text(eco.get(k)) for k in EFFECTIVITY_RANGES[mode])
		span = f"{start} to {end}" if end else f"{start} onwards"
		lines.append(f"Effective for {mode.lower()} {span}")
	if eco.get("source_ecr"):
		lines.append(f"Answers {eco.get('source_ecr')}")
	return "\n".join(lines)


def content_key(eco):
	"""What approvers sign off. Stock disposition stays editable by planners."""
	fields = ("item_revision_from", "item_revision_to", "bom_from", "bom_to", "change_description")
	return (*(_text(eco.get(k)) for k in SIGNED_OFF_FIELDS),
		[tuple(_text(r.get(k)) for k in fields) for r in eco.get("affected_items") or []])


def impact_key(affected_items):
	"""What an impact analysis is computed from."""
	fields = ("item_revision_from", "item_revision_to", "bom_from", "bom_to")
	return [tuple(_text(r.get(k)) for k in fields) for r in affected_items or []]


def approval_status(approvals):
	"""Summarise approvals: 'approved' (all approved, at least one), 'rejected' (any), or 'pending'."""
	decisions = [a.get("decision") or PENDING for a in approvals]
	if any(d == DECIDED_REJECTED for d in decisions):
		return "rejected"
	if decisions and all(d == DECIDED_APPROVED for d in decisions):
		return "approved"
	return "pending"


def is_own_eco(user, *authors):
	"""``authors``: the creator and the named requester. As in the workflow's
	self-approval rule, only Administrator is exempt."""
	return user in authors and user != "Administrator"


# Roles that are offered Approve and Reject on an ECO.
DECIDER_ROLES = ("PLM Approver", "PLM Quality Manager", "PLM Manager")


def roles_without_decider(approver_roles, users_by_role, authors):
	"""Approver roles that no user can decide: a decision needs a holder of the
	row's role who also holds a decider role and is not an author of the ECO."""
	deciders = {u for r in DECIDER_ROLES for u in users_by_role.get(r, [])}
	deciders -= set(authors)
	return [r for r in approver_roles if not deciders.intersection(users_by_role.get(r, []))]


def can_decide(user_roles, approval_row, user=None):
	"""A user may decide a Pending row if it names them, or names nobody and they hold its role."""
	if (approval_row.get("decision") or PENDING) != PENDING:
		return False
	if approval_row.get("user"):
		return approval_row["user"] == user
	return approval_row.get("approver_role") in set(user_roles)


def apply_decision(approvals, user_roles, decision, user=None, comment=None):
	"""Record a decision on the first Pending row the user's roles permit.

	Returns the new state implied by all approvals: IN_APPROVAL, APPROVED or REJECTED.
	Rejection requires a comment. Mutates the matching row.
	"""
	if decision not in (DECIDED_APPROVED, DECIDED_REJECTED):
		raise ValueError("Decision must be Approved or Rejected")
	if decision == DECIDED_REJECTED and not (comment or "").strip():
		raise ValueError("A comment is required when rejecting")
	for row in current_rows(approvals):
		if can_decide(user_roles, row, user):
			row["decision"] = decision
			row["user"] = user
			row["comment"] = comment
			break
	else:
		raise PermissionError("No approval of this change is waiting for you")
	status = approval_status(approvals)
	return {"approved": APPROVED, "rejected": REJECTED}.get(status, IN_APPROVAL)


def release_blockers(state, approvals, affected_items, requires_impact=False, impact_summary=None):
	"""List reasons an ECO cannot be released; empty list means it can."""
	problems = []
	if state != APPROVED:
		problems.append(f"ECO is {state}, not Approved")
	if approval_status(approvals) != "approved":
		problems.append("Not all approvals are Approved")
	if not affected_items:
		problems.append("No affected items")
	if requires_impact and not (impact_summary or "").strip():
		problems.append("Impact analysis is required for this ECO type")
	return problems


def stock_undecided(affected_items):
    """Whether a replaced revision lacks a stock decision. A new part has no old stock."""
    return any(row.get("item_revision_from") and not row.get("disposition_of_stock")
               for row in affected_items or [])


def validate_affected_items(items):
	"""Each row needs a target revision; from/to must differ; no duplicate targets."""
	problems = []
	seen = set()
	for idx, row in enumerate(items, start=1):
		to_rev = row.get("item_revision_to")
		if not to_rev:
			problems.append(f"Row {idx}: target revision is required")
			continue
		if to_rev == row.get("item_revision_from"):
			problems.append(f"Row {idx}: from and to revision are the same")
		if to_rev in seen:
			problems.append(f"Row {idx}: duplicate target revision {to_rev}")
		seen.add(to_rev)
	return problems


def asked_on(eco, approvals):
    """When the approvers who can decide now were asked: at the last decision of an
    earlier stage, else at submission. Decisions from before a resubmission do not count."""
    since = waiting_since(eco)
    current = current_rows(approvals)
    if not current:
        return since
    return max([since, *(r["decided_on"] for r in approvals
                         if _stage(r) < _stage(current[0]) and r.get("decided_on")
                         and r["decided_on"] > since)])


def waiting_since(record):
    """When the current wait began. An ECO in approval has waited since it was
    submitted: each decision saves it, so ``modified`` would restart the clock."""
    if record.get("state") == IN_APPROVAL and record.get("submitted_on"):
        return record["submitted_on"]
    return record["modified"]

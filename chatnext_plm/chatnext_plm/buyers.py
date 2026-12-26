# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Tell the people who ordered a part that its revision was replaced or is obsolete.

The ERPNext Item keeps its code, so an open order shows no difference. The app changes no order.
"""
import frappe

from chatnext_plm.chatnext_plm import notifications
from chatnext_plm.logic import notify
from chatnext_plm.logic.impact import OPEN_PURCHASE_ORDER_STATES
from chatnext_plm.logic.numbers import quantity
from chatnext_plm.logic.open_work import OPEN_SUBCONTRACTING_STATUSES

ORDERS = {"Purchase Order": OPEN_PURCHASE_ORDER_STATES, "Subcontracting Order": OPEN_SUBCONTRACTING_STATUSES}
# Gets the mail when the person who made an order cannot act on it.
FALLBACK_ROLE = "Purchase Manager"


def tell_after_eco(eco):
	"""chatnext_plm_on_eco_release hook."""
	tell_buyers([(row.item_revision_from, row.item_revision_to) for row in eco.affected_items
		if row.item_revision_from and row.item_revision_to and row.item_revision_from != row.item_revision_to])


def on_revision_update(doc, method=None):
	"""doc_events hook: a revision released or made obsolete from its form. A change order does not save it."""
	before = doc.get_doc_before_save()
	if not before or before.state == doc.state:
		return
	if doc.state == "Released" and doc.previous_revision:
		tell_buyers([(doc.previous_revision, doc.name)])
	elif doc.state == "Obsolete" and before.state == "Released":
		tell_buyers([(doc.name, None)])


def tell_buyers(changes):
	"""One mail for each buyer about their open orders. changes: [(old revision, new one or None)]."""
	parts = {}
	for old, new in changes:
		part = frappe.db.get_value("PLM Item Revision", old, ["part_number", "revision"], as_dict=True)
		letter = new and frappe.db.get_value("PLM Item Revision", new, "revision")
		# Any revision can name the Item: one released a moment ago has not been synced yet.
		for item in frappe.get_all("PLM Item Revision", filters={
				"part_number": part.part_number, "erpnext_item": ["is", "set"]}, pluck="erpnext_item"):
			parts[item] = notify.part_change(part.part_number, part.revision, letter)
	mails = {}
	for order in _open_orders(sorted(parts)):
		for user in _buyers(order):
			mails.setdefault(user, []).append(order)
	for user, orders in mails.items():
		_mail(user, orders, parts)


def _open_orders(codes):
	"""Order lines for these items with quantity to receive: [{doctype, name, item, left, owner}]."""
	if not codes:
		return []
	found = []
	for doctype, states in ORDERS.items():
		lines = _lines(doctype, "item_code", codes)
		if doctype == "Purchase Order":
			lines += _not_yet_subcontracted(codes)
		owners = {order.name: order.owner for order in frappe.get_all(
			doctype, filters={"name": ["in", sorted({line["name"] for line in lines}) or [""]], "status": ["in", list(states)]},
			fields=["name", "owner"])}
		found += [dict(line, owner=owners[line["name"]]) for line in lines if line["name"] in owners]
	return found


def _lines(doctype, field, codes, quantity_field="qty"):
	rows = frappe.get_all(
		doctype + " Item", filters={field: ["in", codes], "docstatus": 1},
		fields=["name", "parent", "received_qty", field, quantity_field], order_by="parent, idx")
	return [{"doctype": doctype, "name": row.parent, "row": row.name, "item": row[field],
		"left": row[quantity_field] - row.received_qty} for row in rows if row[quantity_field] > row.received_qty]


def _not_yet_subcontracted(codes):
	"""Purchase Order lines that name the part as the finished good and have no Subcontracting Order yet."""
	lines = _lines("Purchase Order", "fg_item", codes, "fg_item_qty")
	ordered = frappe.get_all("Subcontracting Order Item", filters={
		"purchase_order_item": ["in", [line["row"] for line in lines] or [""]], "docstatus": 1}, pluck="purchase_order_item")
	return [line for line in lines if line["row"] not in ordered]


def _buyers(order):
	"""The person who made the order, or the Purchase Managers if that person cannot act on it."""
	owner = order["owner"]
	if (owner != "Administrator" and frappe.db.get_value("User", owner, "enabled")
			and frappe.has_permission(order["doctype"], "read", doc=order["name"], user=owner)):
		return [owner]
	return notifications.users_by_role([FALLBACK_ROLE])[FALLBACK_ROLE]


def _mail(user, orders, parts):
	items = sorted({order["item"] for order in orders})
	body = ["These orders were made before the change. Agree with the supplier which revision to deliver."]
	for item in items:
		body += ["", notifications.escape(parts[item])]
		body += ['<a href="%s">%s</a>: %s still to receive' % (
			notifications.escape(frappe.utils.get_url_to_form(order["doctype"], order["name"])),
			notifications.escape(order["name"]), quantity(order["left"])) for order in orders if order["item"] == item]
	notifications._send(
		recipients=[user],
		subject=notify.open_orders_subject([parts[item] for item in items], len({order["name"] for order in orders})),
		message="<br>".join(body),
		reference_doctype=orders[0]["doctype"],
		reference_name=orders[0]["name"],
	)

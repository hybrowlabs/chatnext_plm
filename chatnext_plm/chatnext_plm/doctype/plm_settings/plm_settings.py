# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

from frappe.model.document import Document
from frappe.model.naming import NamingSeries


class PLMSettings(Document):
	def validate(self):
		for field in ("stale_checkout_days", "approval_reminder_days"):
			if (self.get(field) or 0) < 0:
				self.set(field, 0)
		series = (self.get("part_number_series") or "").strip()
		self.part_number_series = series
		if series:
			NamingSeries(series).validate()

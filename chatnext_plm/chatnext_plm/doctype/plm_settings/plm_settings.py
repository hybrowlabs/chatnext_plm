# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

from frappe.model.document import Document


class PLMSettings(Document):
	def validate(self):
		for field in ("stale_checkout_days", "approval_reminder_days"):
			if (self.get(field) or 0) < 0:
				self.set(field, 0)

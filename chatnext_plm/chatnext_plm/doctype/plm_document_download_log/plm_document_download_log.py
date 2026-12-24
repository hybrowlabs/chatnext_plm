# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""An audit row per downloaded model file: written once by the server, never changed."""
import frappe
from frappe import _
from frappe.model.document import Document


class PLMDocumentDownloadLog(Document):
	def validate(self):
		if not self.is_new():
			frappe.throw(_("A download log entry cannot be changed"))

	def on_trash(self):
		frappe.throw(_("A download log entry cannot be deleted"))

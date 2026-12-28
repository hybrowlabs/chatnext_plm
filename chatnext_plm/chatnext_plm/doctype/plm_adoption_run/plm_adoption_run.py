# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

from frappe.model.document import Document
from frappe.utils.background_jobs import is_job_enqueued

from chatnext_plm.integration import adopt


class PLMAdoptionRun(Document):
	"""One background adoption of ERPNext Items and BOMs. Written by the job only."""

	def onload(self):
		# A stopped worker cannot update the run itself.
		lost = self.status in ("Queued", "Running") and not is_job_enqueued(adopt.JOB_ID)
		self.set_onload("can_start_again", lost or self.status == "Stopped")

# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

from frappe import _
from frappe.model.document import Document

from chatnext_plm.cad import sign_in
from chatnext_plm.cad.logic import settings
from chatnext_plm.cad.refusal import refuse


class PLMCADSettings(Document):
    def validate(self):
        refuse(settings.problems(self), _("Settings cannot be saved"))

    def on_update(self):
        if self.enabled:
            sign_in.allow()
        else:
            sign_in.stop()

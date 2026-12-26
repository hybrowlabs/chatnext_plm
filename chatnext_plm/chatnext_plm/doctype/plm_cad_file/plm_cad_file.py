# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

from frappe import _
from frappe.model.document import Document

from chatnext_plm.cad.logic import cad_files, file_names
from chatnext_plm.cad.refusal import refuse


class PLMCADFile(Document):
    def validate(self):
        refuse(cad_files.problems(self), _("CAD file cannot be saved"))
        self.file_name = file_names.clean(self.file_name)
        self.file_key = file_names.key(self.file_name)

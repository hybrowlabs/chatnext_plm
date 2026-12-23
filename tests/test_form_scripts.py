# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""Static checks on desk form scripts."""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCUMENT_JS = os.path.join(
    ROOT, "chatnext_plm", "chatnext_plm", "doctype", "plm_document", "plm_document.js")


class TestDocumentForm(unittest.TestCase):
    def test_one_way_actions_ask_first(self):
        with open(DOCUMENT_JS) as handle:
            source = handle.read()
        for method in ("release", "make_obsolete"):
            calls = re.findall(r'frm\.call\("%s"\)' % method, source)
            confirmed = re.findall(
                r'frappe\.confirm\([^;]*?frm\.call\("%s"\)' % method, source)
            self.assertEqual((len(calls), len(confirmed)), (1, 1), method)


if __name__ == "__main__":
    unittest.main()

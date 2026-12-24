# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Handlers are read from hooks in the shape Frappe returns them."""
import unittest

from tests.fake_frappe import FrappeTest


class TestSyncHandlers(FrappeTest):
    def handlers(self, hooked):
        # Frappe merges a dict hook into {key: [value from each app]}.
        self.frappe.get_hooks = lambda hook: hooked if hook == "plm_sync_handlers" else []
        return self.load("sync_jobs")._handlers()

    def test_the_last_installed_app_wins(self):
        self.assertEqual(
            self.handlers({"PLM BOM": ["chatnext_plm.a", "other.b"], "PLM Item Revision": ["chatnext_plm.c"]}),
            {"PLM BOM": "other.b", "PLM Item Revision": "chatnext_plm.c"})

    def test_no_handlers(self):
        self.assertEqual(self.handlers([]), {})


if __name__ == "__main__":
    unittest.main()

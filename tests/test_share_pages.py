# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""The controller shares a part and ends check-outs on their own screens (#453)."""
import json
import unittest

from chatnext_plm.logic import persona
from tests.fake_frappe import FrappeTest
from tests.test_change_screens import page_of, resources, scripts


class TestSharePages(unittest.TestCase):
    def test_the_share_page_previews_the_chosen_revision(self):
        page = page_of("plm-share")
        self.assertEqual(resources(page)["preview"], (
            "chatnext_plm.api.doccontrol.get_share_preview",
            '{"item_revision": "{{ item_revision }}"}'))
        (share,) = [s for s in scripts(page) if "doccontrol.share'" in s]
        self.assertIn("dialog.confirm(", share)

    def test_the_part_is_searched_on_the_server(self):
        page = page_of("plm-share")
        self.assertEqual(resources(page)["parts"], (
            "chatnext_plm.api.doccontrol.search_released_parts",
            '{"text": "{{ search }}", "chosen": "{{ item_revision }}"}'))
        blocks = json.dumps(page["blocks"])
        self.assertIn('"componentName": "Combobox"', blocks)
        self.assertIn('"filterable": false', blocks)
        self.assertIn("p.label === eventArgs[0]) ? '' : eventArgs[0]", " ".join(scripts(page)))

    def test_check_outs_can_be_ended(self):
        found = " ".join(scripts(page_of("plm-checkouts")))
        self.assertIn("doccontrol.force_release_lock", found)
        self.assertIn("held by ' + item.holder", found)  # the name the table shows, not the address

    def test_shares_lists_who_has_confirmed(self):
        page = page_of("plm-shares")
        self.assertEqual([r["url"] for r in page["resources"] if r["resource_name"] == "shares"],
                         ["chatnext_plm.api.doccontrol.get_shares"])
        self.assertIn("/plm/share", " ".join(scripts(page)))

    def test_sharing_without_a_file_warns_first(self):
        warning = "The supplier gets no file yet"
        self.assertIn("item.has_file ? '' : ' %s" % warning,
                      " ".join(scripts(page_of("plm-doccontrol-home"))))
        self.assertIn("preview.data.has_file) ? '' : ' %s" % warning,
                      " ".join(scripts(page_of("plm-share"))))

    def test_suppliers_are_not_listed_by_address(self):
        for route in ("plm-shares", "plm-doccontrol-home"):
            blocks = json.dumps(page_of(route)["blocks"])
            self.assertIn("{{ item.supplier }}", blocks)
            self.assertNotIn("{{ item.user }}", blocks)

    def test_the_home_opens_them_and_not_the_desk(self):
        found = " ".join(scripts(page_of("plm-doccontrol-home")))
        self.assertIn("/plm/share", found)
        menu = persona.navigation(["PLM Document Controller"], [])
        for route in ("/plm/checkouts", "/plm/shares"):
            self.assertIn(route, [i["route"] for i in menu])
        self.assertNotIn("plm-supplier-share/new", found)


class TestShareOptions(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.roles = ["PLM Document Controller"]
        self.frappe.tables.update({
            "PLM Item Revision": [
                {"name": "P-1-A", "part_number": "P-1", "revision": "A", "title": "Plate",
                 "state": "Released"},
                {"name": "P-2-A", "part_number": "P-2", "revision": "A", "title": "Pin",
                 "state": "Draft"}],
            "Has Role": [{"parent": "sam@example.com", "role": "PLM Supplier",
                          "parenttype": "User"},
                         {"parent": "old@example.com", "role": "PLM Supplier",
                          "parenttype": "User"},
                         {"parent": "eng@example.com", "role": "PLM Engineer",
                          "parenttype": "User"}],
            "User": [{"name": "sam@example.com", "full_name": "Sam Supplier", "enabled": 1},
                     {"name": "old@example.com", "full_name": "Old Supplier", "enabled": 0},
                     {"name": "eng@example.com", "full_name": "Asha Rao", "enabled": 1}]})
        self.api = self.load("api.doccontrol")

    def values(self, **asked):
        return [p["value"] for p in self.api.search_released_parts(**asked)]

    def test_offers_released_parts_and_enabled_suppliers_only(self):
        self.assertEqual(self.values(), ["P-1-A"])
        found = self.api.get_share_options()
        self.assertEqual([u["value"] for u in found["suppliers"]], ["sam@example.com"])

    def release_many(self):
        """P-1 is no longer the only released part."""
        self.frappe.tables["PLM Item Revision"] += [
            {"name": "N-%02d-A" % n, "part_number": "N-%02d" % n, "revision": "A",
             "title": "Nut", "state": "Released"} for n in range(10)]

    def test_an_old_part_is_found_by_number_or_title(self):
        self.release_many()
        for text in ("P-1", " Plate "):
            self.assertEqual(self.values(text=text), ["P-1-A"])

    def test_the_chosen_part_stays_listed_during_a_new_search(self):
        self.release_many()
        self.assertEqual(self.values(text="N-07", chosen="P-1-A"), ["P-1-A", "N-07-A"])
        self.assertEqual(self.values(text="N-07", chosen="N-07-A"), ["N-07-A"])
        self.assertEqual(self.values(text="N-07", chosen="P-2-A"), ["N-07-A"])  # a draft

    def test_no_revision_chosen_previews_nothing(self):
        self.assertIsNone(self.api.get_share_preview(""))

    def test_an_engineer_is_refused(self):
        self.frappe.roles = ["PLM Engineer"]
        for refused in (self.api.get_share_options, self.api.search_released_parts):
            with self.assertRaises(self.frappe.PermissionError):
                refused()


if __name__ == "__main__":
    unittest.main()

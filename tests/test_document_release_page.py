# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""The controller reads a draft document and releases it on their own screen (#453)."""
import unittest

from tests.test_change_screens import conditions, page_of, resources, scripts


class TestDocumentReleasePage(unittest.TestCase):
    def setUp(self):
        self.page = page_of("plm-document-release")

    def test_reads_the_document_of_the_route(self):
        self.assertEqual(self.page["route"], "/document-release/:name")
        self.assertEqual(resources(self.page)["subject"][0],
                         "chatnext_plm.api.doccontrol.get_release_document")

    def test_releases_after_asking_and_goes_home(self):
        (script,) = [s for s in scripts(self.page) if "doccontrol.release" in s]
        self.assertIn("dialog.confirm(", script)
        self.assertIn("/plm/doccontrol", script)

    def test_the_home_opens_it_and_not_the_desk(self):
        home = " ".join(scripts(page_of("plm-doccontrol-home")))
        self.assertIn("/plm/document-release/", home)

    def test_a_document_without_a_part_opens_here_too(self):
        home = " ".join(scripts(page_of("plm-doccontrol-home")))
        self.assertNotIn("/desk/plm-document/' +", home)

    def test_links_a_document_that_has_no_part(self):
        self.assertEqual(resources(self.page)["parts"], (
            "chatnext_plm.api.doccontrol.search_draft_parts",
            '{"text": "{{ search }}", "chosen": "{{ item_revision }}"}'))
        (script,) = [s for s in scripts(self.page) if "doccontrol.link_document" in s]
        self.assertIn("dialog.confirm(", script)
        self.assertIn("subject.reload()", script)
        self.assertIn("subject.data && !subject.data.part && subject.data.state !== 'Obsolete'",
                      conditions(self.page))

    def test_a_document_without_a_file_offers_no_release(self):
        self.assertIn("subject.data?.state === 'Draft' && subject.data?.version > 0",
                      conditions(self.page))


if __name__ == "__main__":
    unittest.main()

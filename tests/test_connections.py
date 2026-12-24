# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""A part revision's form leads to the records that belong to it."""

import json
import pathlib
import unittest

DOCTYPES = pathlib.Path(__file__).resolve().parents[1] / "chatnext_plm/chatnext_plm/doctype"


def doctype(name):
    slug = name.lower().replace(" ", "_")
    return json.loads((DOCTYPES / slug / (slug + ".json")).read_text())


class TestConnections(unittest.TestCase):
    def test_part_connects_to_its_bom_and_shares(self):
        links = doctype("PLM Item Revision").get("links") or []
        self.assertEqual({row["link_doctype"] for row in links}, {"PLM BOM", "PLM Supplier Share"})
        for row in links:
            field = next(f for f in doctype(row["link_doctype"])["fields"]
                         if f["fieldname"] == row["link_fieldname"])
            self.assertEqual((field["fieldtype"], field["options"]), ("Link", "PLM Item Revision"), row)


if __name__ == "__main__":
    unittest.main()

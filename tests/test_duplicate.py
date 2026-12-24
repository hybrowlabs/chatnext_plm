# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The desk's Duplicate copies every field that is not marked no_copy."""
import json
import pathlib
import unittest

DOCTYPES = pathlib.Path(__file__).resolve().parents[1] / "chatnext_plm/chatnext_plm/doctype"


def fields(name):
    record = json.loads((DOCTYPES / name / (name + ".json")).read_text())
    return {f["fieldname"]: f for f in record["fields"]}


class TestDuplicate(unittest.TestCase):
    def test_server_filled_unique_fields_are_not_copied(self):
        # A copied unique value makes every duplicate fail to save.
        for folder in DOCTYPES.iterdir():
            if not (folder / (folder.name + ".json")).exists():
                continue
            for name, field in fields(folder.name).items():
                if field.get("unique") and field.get("read_only"):
                    with self.subTest(doctype=folder.name, field=name):
                        self.assertTrue(field.get("no_copy"))

    def test_the_person_duplicating_a_change_order_becomes_its_requester(self):
        requested_by = fields("plm_eco")["requested_by"]
        self.assertEqual((requested_by.get("no_copy"), requested_by.get("default")), (1, "__user"))

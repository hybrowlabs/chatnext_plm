# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The page methods return the caller's own records, and none that only look like them (#853).

Each test keeps a row beside the wanted one that differs in a single point.
"""
import datetime
import json

from tests.fake_frappe import FrappeTest, Row

ME = "me@example.com"
OTHER = "other@example.com"


class TestApprover(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.roles = ["PLM Approver"]
        ask = {"parenttype": "PLM ECO", "approver_role": "PLM Approver", "decision": "Pending"}
        self.frappe.tables.update({
            "PLM ECO": [
                {"name": "E1", "title": "Open", "state": "In Approval", "owner": OTHER, "modified": datetime.datetime(2026, 1, 18),
                 "affected_items": [
                    {"item_revision_from": "P-A", "item_revision_to": "P-B", "bom_from": None, "bom_to": "B2"}]},
                {"name": "E2", "title": "Closed", "state": "Cancelled", "owner": OTHER, "affected_items": []}],
            "PLM ECO Approval": [dict(ask, name="a1", parent="E1"), dict(ask, name="a2", parent="E2")],
            "PLM ECO Item": [], "PLM Document Link": [], "PLM Document": [],
            "PLM BOM Line": [{"parent": n, "parenttype": "PLM BOM", "component": "BOLT-A", "qty": 4}
                             for n in ("B2", "D2")],
            "PLM BOM": [{"name": n, "quantity": 1, "lines": []} for n in ("B1", "B2", "D1", "D2")],
            "User": [{"name": OTHER, "full_name": "Olga Other"}],
            "PLM Item Revision": [
                {"name": "P-A", "part_number": "P", "title": "Plate"},
                {"name": "P-B", "part_number": "P", "title": "Plate"},
                {"name": "Q-A", "part_number": "Q", "title": "Clip"}]})
        self.api = self.load("api.approver")

    def review(self, *lines):
        self.frappe.tables["PLM ECO"][0]["affected_items"] = list(lines)
        return self.api.get_eco_review("E1")

    def test_only_a_change_in_approval_waits(self):
        self.assertEqual([eco["name"] for eco in self.api.get_queue()], ["E1"])
        self.assertEqual(self.api.card_waiting_for_me()["value"], 1)

    def test_with_nothing_waiting_the_longest_wait_is_zero(self):
        self.frappe.tables["PLM ECO"] = []
        self.assertEqual(self.api.card_oldest_waiting_days()["value"], 0)

    def test_a_line_with_one_side_has_no_arrow(self):
        self.frappe.tables["PLM ECO Item"] = [
            {"parent": "E1", "parenttype": "PLM ECO", "item_revision_to": "P-B",
             "change_description": "New part"}]
        self.assertEqual(self.api.get_queue()[0]["changes"], "P-B: New part")

    def test_a_pair_without_an_old_or_a_new_bom_is_not_compared(self):
        self.assertEqual(self.review({"bom_from": None, "bom_to": "B2"},
                                     {"bom_from": "B2", "bom_to": None})["bom_rows"], [])

    def test_the_bom_is_named_only_when_there_are_several(self):
        first, second = {"bom_from": "B1", "bom_to": "B2"}, {"bom_from": "D1", "bom_to": "D2"}
        self.assertEqual({row["bom"] for row in self.review(first)["bom_rows"]}, {""})
        self.assertEqual({row["bom"] for row in self.review(first, second)["bom_rows"]}, {"B2", "D2"})

    def test_models_of_a_part_that_goes_away_come_from_its_old_revision(self):
        self.frappe.tables["PLM Document Link"] = [
            {"parent": part, "parenttype": "PLM Item Revision", "document": document}
            for part, document in (("P-A", "D-OLD"), ("P-B", "D-NEW"), ("Q-A", "D-CLIP"))]
        self.frappe.tables["PLM Document"] = [
            {"name": n, "title": n.lower(), "file": "/files/%s.stl" % n} for n in ("D-OLD", "D-NEW", "D-CLIP")]
        found = self.review({"item_revision_from": "P-A", "item_revision_to": "P-B"},
                            {"item_revision_from": "Q-A", "item_revision_to": None})["documents"]
        self.assertEqual([d["title"] for d in found], ["P-B · d-new", "Q-A · d-clip"])

    def test_a_new_revision_without_an_old_one_lists_its_documents(self):
        self.frappe.tables["PLM Document Link"] = [
            {"parent": "P-B", "parenttype": "PLM Item Revision", "document": "D1", "usage": "Drawing"}]
        self.frappe.tables["PLM Document"] = [{"name": "D1", "title": "Drawing"}]
        item, = self.review({"item_revision_from": None, "item_revision_to": "P-B"})["items"]
        self.assertEqual([(d["name"], d["change"]) for d in item["documents"]], [("D1", "added")])
        gone, = self.review({"item_revision_from": "P-B", "item_revision_to": None})["items"]
        self.assertEqual(gone["documents"], [])

    def test_the_owner_raised_a_change_that_nobody_requested(self):
        eco = self.frappe.tables["PLM ECO"][0]
        self.assertEqual(self.review()["eco"]["raised_by"], "Olga Other")
        eco["requested_by"] = "nameless@example.com"
        self.assertEqual(self.review()["eco"]["raised_by"], "nameless@example.com")

    def test_a_decision_on_a_change_the_caller_cannot_read_is_left_out(self):
        self.frappe.tables["PLM ECO Approval"] = [
            {"name": n, "parenttype": "PLM ECO", "parent": eco, "user": ME, "decision": "Approved"}
            for n, eco in (("a1", "E1"), ("a2", "E2"))]
        self.hide("PLM ECO", "E2")
        self.assertEqual([d["eco"] for d in self.api.get_decisions()], ["E1"])


class TestSupplier(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.roles = ["PLM Supplier"]
        document = {"state": "Released", "external_visible": 1, "version": 2}
        self.frappe.tables.update({
            "PLM Item Revision": [
                {"name": "P-B", "part_number": "P", "revision": "B", "title": "Plate", "state": "Released",
                 "released_on": "2026-01-10"},
                {"name": "Q-A", "part_number": "Q", "revision": "A", "title": "Clip", "state": "Released"}],
            "PLM Supplier Share": [
                # Another supplier's share of the same part comes first.
                {"name": "S-OTHER", "user": OTHER, "item_revision": "P-B", "acknowledged": 0, "shared_on": "2026-01-02"},
                {"name": "S-MINE", "user": ME, "item_revision": "P-B", "acknowledged": 0,
                 "acknowledged_on": "2026-01-03 10:00:00"}],
            "PLM Document Link": [{"parent": "P-B", "parenttype": "PLM Item Revision", "document": d}
                                  for d in ("D1", "D2")],
            "PLM Document": [dict(document, name="D1", title="", file="/private/files/d1.pdf"),
                             dict(document, name="D2", title="No file", file=None)],
            "File": [{"name": "F-OTHER", "file_url": "/private/files/x.pdf", "file_size": 1},
                     {"name": "F1", "file_url": "/private/files/d1.pdf", "file_size": 2048}],
            "PLM Document Version": []})
        self.api = self.load("api.supplier")

    def test_only_the_callers_own_share_is_used(self):
        part, = self.api.get_shared_parts()
        self.assertEqual((part["name"], part["share"]), ("P-B", "S-MINE"))
        self.assertEqual(self.api._shared_document("D1")[1], "S-MINE")

    def test_dates_that_are_not_set_are_empty(self):
        part, = self.api.get_shared_parts()
        # An older confirmation was taken back when the share changed.
        self.assertIsNone(part["confirmed_on"])
        self.assertIsNone(part["shared_on"])

    def test_a_document_without_a_file_or_title_is_still_listed(self):
        part, = self.api.get_shared_parts()
        self.assertEqual([(d["title"], d["file_name"], d["info"]) for d in part["documents"]],
                         [("D1", "d1.pdf", "PDF · 2 KB"), ("No file", "", "")])

    def test_nothing_is_told_about_a_file_stored_elsewhere(self):
        self.frappe.tables["PLM Document"][0]["file"] = "https://example.com/x.pdf"
        document = self.api.get_shared_parts()[0]["documents"][0]
        self.assertEqual((document["file"], document["file_name"], document["info"]), (None, "", ""))

    def test_the_file_is_found_by_its_address(self):
        opened = []

        def get_doc(doctype, name):
            opened.append((doctype, name))
            return Row(get_content=lambda encodings: b"content")
        self.frappe.get_doc = get_doc
        self.frappe.local = Row(response=Row())
        self.api.extensions.transform_download = lambda document, name, content: content
        self.api.download_log.record = lambda *args, **kwargs: None
        self.api.download("D1")
        self.assertEqual(opened, [("File", "F1")])

    def test_a_preview_shows_the_shared_file_and_version(self):
        shown = []
        self.api.cad_files.preview = lambda document, row, *rest: shown.append((document, row["checked_in_by"]))
        right = {"parent": "D1", "parenttype": "PLM Document", "version": 2,
                 "file": "/private/files/d1.pdf", "checked_in_by": "right"}
        wrong = [dict(right, checked_in_by=field, **{field: value}) for field, value in (
            ("parent", "D2"), ("version", 1), ("file", "/private/files/x.pdf"))]
        self.frappe.tables["PLM Document Version"] = wrong + [right]
        self.api.get_preview("D1")
        self.assertEqual(shown, [("D1", "right")])
        self.frappe.tables["PLM Document Version"] = wrong
        with self.assertRaises(self.frappe.PermissionError):
            self.api.get_preview("D1")

    def test_only_users_with_the_supplier_role_can_be_chosen(self):
        self.frappe.roles = ["PLM Document Controller"]
        self.frappe.tables["Has Role"] = [
            {"role": "PLM Supplier", "parenttype": "User", "parent": "s@example.com"},
            {"role": "PLM Engineer", "parenttype": "User", "parent": "e@example.com"},
            # A page or a report also lists roles, under its own name.
            {"role": "PLM Supplier", "parenttype": "Report", "parent": "r@example.com"}]
        self.frappe.tables["User"] = [{"name": n + "@example.com", "full_name": "", "enabled": 1} for n in "ser"]
        found = self.api.supplier_users("User", "", "name", 0, 20, {})
        self.assertEqual([row[0] for row in found], ["s@example.com"])
        options = self.load("api.doccontrol").get_share_options()["suppliers"]
        self.assertEqual(options, [{"label": "s@example.com (s@example.com)", "value": "s@example.com"}])
        self.frappe.tables["User"][0]["full_name"] = "Sam Supplier"
        options = self.load("api.doccontrol").get_share_options()["suppliers"]
        self.assertEqual(options[0]["label"], "Sam Supplier (s@example.com)")


class TestPlanner(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.roles = ["PLM Planner"]
        line = {"parenttype": "PLM ECO", "disposition_of_stock": None}
        self.frappe.tables.update({
            "PLM ECO": [{"name": "E1", "title": "Open", "state": "Approved", "effective_date": "2026-01-27"},
                        {"name": "E2", "title": "Closed", "state": "Released"}],
            "PLM ECO Item": [
                dict(line, name="L0", parent="E1", item_revision_from=None),
                dict(line, name="L1", parent="E1", item_revision_from="P-A"),
                dict(line, name="L2", parent="E2", item_revision_from="Q-A")],
            "PLM Item Revision": [{"name": "P-A", "part_number": "P", "revision": "A"},
                                  {"name": "Q-A", "part_number": "Q", "revision": "A"}],
            "Item": [{"name": "P", "stock_uom": None}, {"name": "Q", "stock_uom": "Kg"}],
            "Work Order": [
                {"name": "WO-Q", "production_item": "Q", "status": "In Process", "qty": 7},
                {"name": "WO-P", "production_item": "P", "status": "Not Started", "qty": 5, "produced_qty": None}],
            "Bin": [{"item_code": "Q", "warehouse": "Stores", "actual_qty": 9},
                    {"item_code": "P", "warehouse": "Stores", "actual_qty": 3}],
            "BOM": [], "PLM BOM": []})
        self.api = self.load("api.planner")

    def test_only_lines_of_open_changes_with_a_part_are_listed(self):
        self.assertEqual([row["row"] for row in self.api.get_impact_table()], ["L1"])
        self.frappe.tables["PLM ECO Item"] = self.frappe.tables["PLM ECO Item"][:1]
        self.assertEqual(self.api.get_impact_table(), [])

    def test_a_change_due_in_exactly_seven_days_counts_for_this_week(self):
        self.assertEqual(self.api.get_planner_home()["due_this_week"], 1)
        self.frappe.tables["PLM ECO"][0]["effective_date"] = "2026-01-28"
        self.assertEqual(self.api.get_planner_home()["due_this_week"], 0)

    def test_the_impact_of_a_change_covers_its_own_parts_only(self):
        impact = self.api.get_impact("E1")
        item, = impact["items"]
        self.assertEqual((item["row"], item["disposition"]), ("L1", ""))
        self.assertEqual(item["stock"], [{"warehouse": "Stores", "qty": 3}])
        self.assertEqual([order["name"] for order in item["work_orders"]], ["WO-P"])
        self.assertEqual([(row["where"], row["quantity"].strip()) for row in impact["rows"]],
                         [("Stores", "3"), ("WO-P", "5")])

    def test_a_decision_is_shown_as_it_was_made(self):
        self.frappe.tables["PLM ECO Item"][1]["disposition_of_stock"] = "Scrap"
        self.assertEqual(self.api.get_impact("E1")["items"][0]["disposition"], "Scrap")

    def test_the_card_counts_only_changes_with_open_work_orders(self):
        self.assertEqual(self.api.card_ecos_with_open_wos()["value"], 1)
        self.frappe.tables["Work Order"] = self.frappe.tables["Work Order"][:1]
        self.assertEqual(self.api.card_ecos_with_open_wos()["value"], 0)

    def test_the_question_closes_when_this_change_has_every_answer(self):
        closed = []
        self.api.notifications.close_stock_question = closed.append
        self.api.set_disposition("E1", "L1", "Scrap")  # E2 still has a line without an answer
        self.assertEqual(closed, ["E1"])

    def test_the_comment_names_the_line_when_it_has_no_part(self):
        self.api.set_disposition("E1", "L0", "Scrap")
        self.assertEqual(self.frappe.comments,
                         [("E1", "Stock disposition of L0 changed from not set to Scrap")])


class TestWorkOrdersOnAnOldBom(FrappeTest):
    def test_a_row_without_quantity_or_unit_is_shown_with_zero(self):
        self.frappe.roles = ["PLM Planner"]
        api = self.load("api.planner")
        api.old_bom_report.execute = lambda: ([], [
            {"work_order": "WO-1", "production_item": "P", "qty": None, "status": "Not Started"}])
        self.frappe.tables.update({"Work Order": [{"name": "WO-1"}], "Item": [{"name": "P", "stock_uom": None}]})
        row, = api.get_old_bom_work_orders()["rows"]
        self.assertEqual((row["title"].strip(), row["planned"], row["starts_on"]), ("WO-1 · 0", "", None))


class TestDocumentController(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.roles = ["PLM Document Controller"]
        self.frappe.tables.update({
            "PLM Document": [{"name": "D1", "title": "Drawing", "state": "Draft", "version": 1, "file": None}],
            "PLM Document Version": [
                {"parent": "D1", "parenttype": "PLM Document", "version": 1, "checked_in_by": OTHER}],
            "PLM Document Link": [{"parent": p, "parenttype": "PLM Item Revision", "document": "D1"}
                                  for p in ("P-A", "Q-A")],
            "PLM Item Revision": [
                {"name": "P-A", "part_number": "P", "revision": "A", "title": "Plate", "state": "Released"},
                {"name": "Q-A", "part_number": "Q", "revision": "A", "title": "Clip", "state": "Released"}],
            "PLM Supplier Share": [], "User": [{"name": OTHER, "full_name": None}]})
        self.api = self.load("api.doccontrol")

    def check_out(self, days):
        self.frappe.tables["PLM Document"][0].update(
            checked_out_by=OTHER, checked_out_on=datetime.datetime(2026, 1, 20) - datetime.timedelta(days=days))

    def test_a_person_without_a_full_name_is_shown_by_address(self):
        self.assertEqual(self.api.get_documents_to_release()[0]["checked_in_by"], OTHER)
        self.assertEqual(self.api.get_release_document("D1")["checked_in_by"], OTHER)
        self.check_out(1)
        self.assertEqual(self.api.get_checkouts()[0]["holder"], OTHER)

    def test_a_document_nobody_checked_in_names_nobody(self):
        self.frappe.tables["PLM Document Version"] = []
        found = self.api.get_release_document("D1")
        self.assertIsNone(found["checked_in_by"])
        self.assertEqual(found["file_name"], "")

    def test_check_outs_count_as_old_after_seven_days_unless_the_site_says_otherwise(self):
        self.check_out(8)
        self.assertEqual(self.api.card_stale_checkouts()["value"], 1)
        self.check_out(6)
        self.assertEqual(self.api.card_stale_checkouts()["value"], 0)
        self.frappe.singles[("PLM Settings", "stale_checkout_days")] = 5
        self.assertEqual(self.api.card_stale_checkouts()["value"], 1)

    def test_a_part_the_caller_cannot_read_is_not_named(self):
        self.hide("PLM Item Revision", "Q-A")
        self.assertEqual(self.api.get_documents_to_release()[0]["part"], "P rev A")
        self.frappe.tables["PLM Supplier Share"] = [
            {"name": "S1", "user": OTHER, "item_revision": "P-A"},
            {"name": "S2", "user": OTHER, "item_revision": "Q-A"}]
        self.assertEqual([share["name"] for share in self.api.get_shares()], ["S1"])

    def test_the_picker_without_a_choice_offers_the_matches_only(self):
        found = self.api.search_released_parts("plate")
        self.assertEqual([option["value"] for option in found], ["P-A"])

    def test_the_preview_names_who_has_this_revision(self):
        self.frappe.tables["PLM Document"][0].update(state="Released", external_visible=1)
        self.frappe.tables["PLM Supplier Share"] = [
            {"name": "S1", "user": "a@example.com", "item_revision": "P-A"},
            {"name": "S2", "user": "b@example.com", "item_revision": "Q-A"}]
        found = self.api.get_share_preview("P-A")
        self.assertEqual(found["shared_with"], ["a@example.com"])
        self.assertEqual([d["file_name"] for d in found["documents"]], [""])


class TestEveryone(FrappeTest):
    def setUp(self):
        super().setUp()
        self.api = self.load("api.common")

    def test_all_messages_are_marked_read_without_a_name(self):
        log = {"for_user": ME, "document_type": "PLM ECO", "read": 0}
        self.frappe.tables["Notification Log"] = [
            dict(log, name="N1"), dict(log, name="N2"), dict(log, name="N3", for_user=OTHER)]
        self.api.mark_notifications_read()
        self.assertEqual([row["read"] for row in self.frappe.tables["Notification Log"]], [1, 1, 0])

    def test_a_message_opens_its_own_kind_of_record(self):
        # A part and a change can have the same name; only the change has a state.
        log = {"for_user": ME, "subject": "x", "creation": datetime.datetime(2026, 1, 19), "read": 0}
        self.frappe.roles = ["PLM Viewer"]
        self.frappe.tables.update({
            "Notification Log": [dict(log, name="N1", document_type="PLM ECO", document_name="E1")],
            "PLM ECO": [{"name": "E1", "state": "Approved"}]})
        asked = []
        select = self.frappe._select
        self.frappe._select = lambda doctype, filters=None: asked.append(doctype) or select(doctype, filters)
        self.assertTrue(self.api.get_notifications()[0]["route"])
        self.assertNotIn("PLM BOM", asked)

    def test_people_without_a_full_name_are_shown_by_address(self):
        self.frappe.roles = ["PLM Engineer"]
        self.frappe.tables.update({
            "User": [{"name": ME, "user_type": "System User"}, {"name": OTHER, "full_name": None}],
            "PLM ECR": [{"name": "R1", "owner": OTHER}],
            "PLM Document": [{"name": "D1", "checked_out_by": OTHER}, {"name": "D2", "checked_out_by": None}]})
        self.assertEqual(self.api.get_requests()[0]["raised_by"], OTHER)
        self.assertEqual([d["held_by"] for d in self.api.get_library_documents()], [OTHER, "Nobody"])

    def test_the_desk_form_is_not_offered_to_a_portal_user(self):
        self.frappe.roles = ["PLM Approver"]
        self.frappe.tables.update({
            "User": [{"name": ME, "user_type": "System User"}],
            "PLM Document": [{"name": "D1", "checked_out_by": None}]})
        self.assertTrue(self.api.get_library_documents()[0]["can_edit_on_desk"])
        self.frappe.tables["User"][0]["user_type"] = "Website User"
        self.assertFalse(self.api.get_library_documents()[0]["can_edit_on_desk"])


class TestCounts(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.roles = ["PLM Planner"]
        self.frappe.tables.update({
            "Notification Log": [],
            "PLM ECO": [{"name": "E1", "state": "Released"}],
            "PLM ECO Item": [{"parent": "E1", "parenttype": "PLM ECO", "item_revision_from": "P-A"}]})
        self.api = self.load("api.counts")
        self.api.planner.old_bom_report.execute = lambda: ([], [{}, {}])

    def test_a_page_with_nothing_waiting_has_no_number(self):
        self.assertEqual(self.api.get_counts(), {"work-orders": 2})

    def test_unread_messages_are_counted(self):
        self.frappe.tables["Notification Log"] = [
            {"name": "N%d" % n, "for_user": ME, "document_type": "PLM ECO", "read": n} for n in (0, 1)]
        self.assertEqual(self.api.get_counts()["notifications"], 1)

    def test_work_orders_the_caller_cannot_read_are_not_counted(self):
        self.frappe.denied = {("Work Order", "read")}
        self.assertEqual(self.api.get_counts(), {})


class TestQuality(FrappeTest):
    def test_only_released_documents_are_counted(self):
        self.frappe.roles = ["PLM Quality Manager"]
        asked = {}

        def get_list(doctype, filters=None, **kwargs):
            asked[doctype] = filters
            return []
        self.frappe.get_list = get_list
        self.load("api.quality").get_summary()
        self.assertEqual(asked["PLM Document"], {"state": "Released"})


class TestRequestValues(FrappeTest):
    def test_the_refusal_says_what_the_list_must_hold(self):
        self.frappe.parse_json = json.loads
        guard = self.load("api.guard")
        for kind, value, message in ((dict, '["a"]', "list of objects"), (str, "[1]", "list of names")):
            with self.assertRaisesRegex(self.frappe.ValidationError, message):
                guard.json_list(value, kind)

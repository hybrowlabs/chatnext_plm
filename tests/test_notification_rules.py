# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Who is told, about what, and who is left alone (#853)."""
import datetime
import sys
import types

from tests.fake_frappe import NOW, FrappeTest, Row

ME = "me@example.com"
MANAGER = "max@example.com"
SECOND = "mia@example.com"
GONE = "gone@example.com"
DAY = datetime.timedelta(days=1)


def record(doctype, state, before=None, **values):
    """A document as a doc_events hook gets it, saved from the state ``before``."""
    old = None
    if before:
        old = Row(values, doctype=doctype, state=before)
        old.setdefault("approvals", [])
    values.setdefault("name", "X-1")
    values.setdefault("approvals", [])
    return Row(values, doctype=doctype, state=state, get_doc_before_save=lambda: old)


class NotificationCase(FrappeTest):
    def setUp(self):
        super().setUp()
        self.mail, self.added, self.closed, self.errors = [], [], [], []
        assign_to = types.ModuleType("frappe.desk.form.assign_to")
        assign_to.add = self.added.append
        assign_to.set_status = lambda doctype, name, todo, **values: self.closed.append(todo)
        sys.modules.update({"frappe.desk.form": types.ModuleType("frappe.desk.form"),
                            "frappe.desk.form.assign_to": assign_to})
        sys.modules["frappe.desk.form"].assign_to = assign_to
        self.frappe.sendmail = lambda **message: self.mail.append(message)
        self.frappe.log_error = lambda title: self.errors.append(title)
        self.frappe.utils.get_url_to_report = lambda name: "https://site/report"
        self.frappe.tables.update({
            "User": [{"name": u, "enabled": int(u != GONE)} for u in (ME, MANAGER, SECOND, GONE)],
            "Has Role": [], "ToDo": [], "PLM ECO Type": [], "PLM Item Revision": [], "PLM BOM": [],
            "PLM Supplier Share": [], "PLM ECO Approval": [], "PLM ECO": [], "PLM Document": [],
            "PLM Document Version": [], "BOM": [], "Work Order": []})
        self.api = self.load("chatnext_plm.notifications")

    def give(self, role, *users):
        self.frappe.tables["Has Role"] += [{"role": role, "parenttype": "User", "parent": u} for u in users]

    def told(self):
        """Who got a mail, and the messages listed in the app match the mails."""
        self.assertEqual(self.errors, [])
        self.assertEqual([users for users, _ in self.listed],
                         [[*m["recipients"], *m.get("cc", [])] for m in self.mail])
        found = [m["recipients"] for m in self.mail]
        self.mail.clear()
        self.listed.clear()
        return found


class TestRecipients(NotificationCase):
    def test_a_disabled_account_gets_nothing_and_the_others_still_do(self):
        self.api._send(recipients=[MANAGER, GONE], cc=[SECOND, GONE], subject="s", message="m")
        self.assertEqual((self.mail[0]["recipients"], self.mail[0]["cc"]), ([MANAGER], [SECOND]))
        self.told()
        self.api._send(recipients=[GONE], subject="s", message="m")
        self.assertEqual(self.told(), [])

    def test_a_message_links_to_its_record_or_names_its_kind(self):
        self.api._send(recipients=[MANAGER], subject="s", message="m", reference_doctype="PLM BOM", reference_name="B1")
        self.api._send(recipients=[MANAGER], subject="s", message="m", about="PLM Document")
        self.assertEqual([entry["document_type"] for _, entry in self.listed], ["PLM BOM", "PLM Document"])

    def test_a_role_on_something_other_than_a_user_is_not_a_person(self):
        self.give("PLM Manager", MANAGER)
        self.frappe.tables["Has Role"].append({"role": "PLM Manager", "parenttype": "Page", "parent": SECOND})
        self.assertEqual(self.api.users_by_role(["PLM Manager", None, ""]), {"PLM Manager": [MANAGER]})

    def test_a_check_out_nobody_held_tells_nobody(self):
        self.api.tell_holder("D1", "Drawing", None)
        self.api.tell_holder("D1", "Drawing", ME)
        self.assertEqual(self.told(), [])
        self.api.tell_holder("D1", "Drawing", SECOND)
        self.assertEqual(self.told(), [[SECOND]])


class TestChange(NotificationCase):
    def update(self, state, before, **values):
        self.api.on_eco_update(record("PLM ECO", state, before, title=values.pop("title", None), **values))
        return self.told()

    def test_only_the_other_managers_are_asked_to_release(self):
        self.assertEqual(self.update("Approved", "In Approval"), [])  # no manager yet
        self.give("PLM Manager", ME, MANAGER)
        self.assertEqual(self.update("Approved", "In Approval"), [[MANAGER]])

    def test_the_mail_to_the_managers_shows_the_title(self):
        self.give("PLM Manager", MANAGER)
        for title, shown in (("Thicker <plate>", "<br>Thicker &lt;plate&gt;<br>"), (None, "<br><br>")):
            self.api._ask_for_release(record("PLM ECO", "Approved", title=title))
            self.assertIn(shown, self.mail[-1]["message"])

    def test_the_requester_is_told_of_a_decision_once(self):
        for state in ("Approved", "Rejected", "Released"):
            self.assertEqual(self.update(state, "In Approval", requested_by=SECOND), [[SECOND]])
            self.assertEqual(self.update(state, state, requested_by=SECOND), [])
            self.assertEqual(self.update(state, "In Approval"), [])
        for state in ("Draft", "Submitted", "In Approval"):
            self.assertEqual(self.update(state, "Approved", requested_by=SECOND), [])
        self.assertEqual(self.update("Submitted", None, requested_by=SECOND), [])

    def test_the_requester_is_told_when_somebody_else_cancels(self):
        for before in ("Draft", "In Approval", "Approved"):
            self.assertEqual(self.update("Cancelled", before, requested_by=SECOND), [[SECOND]], before)
        for requester in (ME, GONE, None):
            self.assertEqual(self.update("Cancelled", "Approved", requested_by=requester), [], requester)
        self.assertEqual(self.update("Cancelled", "Cancelled", requested_by=SECOND), [])

    def test_the_author_of_the_request_hears_of_the_release_once(self):
        def update(state, before="Approved", owner=SECOND, requested_by=MANAGER):
            self.frappe.tables["PLM ECR"] = [{"name": "R-1", "title": "Loose <b>lid", "owner": owner}]
            self.api.on_eco_update(
                record("PLM ECO", state, before, source_ecr="R-1", requested_by=requested_by))
            mails = [m for m in self.mail if m["reference_doctype"] == "PLM ECR"]
            self.told()
            return mails
        mail, = update("Released")
        self.assertEqual((mail["recipients"], mail["reference_name"]), ([SECOND], "R-1"))
        self.assertEqual(mail["subject"], "The change for your request R-1 - Loose <b>lid is released: X-1")
        self.assertIn("Loose &lt;b&gt;lid", mail["message"])
        for state, before in (("Released", "Released"), ("Approved", "In Approval"), ("Rejected", "In Approval")):
            self.assertEqual(update(state, before), [], (state, before))
        for owner in (ME, MANAGER, GONE, "Administrator"):  # MANAGER is told as the requester
            self.assertEqual(update("Released", owner=owner), [], owner)

    def todo(self, name, **values):
        return dict({"name": name, "reference_type": "PLM ECO", "reference_name": "X-1", "status": "Open",
                     "allocated_to": SECOND, "description": "Stock decision needed: X-1"}, **values)

    def test_the_stock_question_closes_once_it_is_answered_or_no_longer_matters(self):
        self.frappe.tables["ToDo"] = [self.todo("T1")]
        open_line, decided = ({"item_revision_from": "P-A", "disposition_of_stock": d} for d in (None, "Scrap"))
        for state, before, line, closed in (
                ("Approved", "Approved", open_line, []), ("Approved", "Approved", decided, ["T1"]),
                ("Released", "Approved", open_line, ["T1"]), ("Approved", "In Approval", decided, []),
                ("Draft", None, decided, [])):
            self.closed.clear()
            self.update(state, before, affected_items=[line])
            self.assertEqual(self.closed, closed, (state, before))

    def test_only_this_changes_own_open_questions_close(self):
        self.frappe.tables["ToDo"] = [
            self.todo("T1"), self.todo("T2", reference_type="Task"), self.todo("T3", reference_name="X-2"),
            self.todo("T4", status="Closed"), self.todo("T5", description="Call the customer")]
        self.api.close_stock_question("X-1")
        self.assertEqual(self.closed, ["T1"])

    def test_nobody_is_assigned_when_there_is_no_planner(self):
        self.assertEqual(self.api.ask_planners("X-1"), 0)
        self.assertEqual(self.added, [])

    def test_a_save_that_changes_no_approver_touches_no_assignment(self):
        # A colleague's assignment stays, also when that person has no row.
        self.frappe.tables["ToDo"] = [self.todo("T1", description="Approval requested: X-1")]
        self.update("Submitted", "Draft")
        self.assertEqual((self.added, self.closed), ([], []))
        self.update("In Approval", "In Approval")
        self.assertEqual((self.added, self.closed), ([], []))
        self.update("Approved", "In Approval")
        self.assertEqual(self.closed, ["T1"])

    def test_a_failed_automatic_release_without_a_manager_mails_nobody(self):
        self.api.tell_release_failed(Row(name="X-1"))
        self.assertEqual(self.told(), [])


class TestTasks(NotificationCase):
    def setUp(self):
        super().setUp()
        self.give("PLM Manager", MANAGER)
        self.frappe.utils.formatdate = str
        self.said = []
        self.frappe.msgprint = lambda message, **kwargs: self.said.append(message)

    def save(self, *tasks, had=None, state="Draft"):
        """Save a change with these (user, subject, status) tasks; ``had`` are those saved before."""
        rows = [[Row(assigned_to=u, subject=s, status=status) for u, s, status in group] for group in (tasks, had or ())]
        doc = record("PLM ECO", state, before=None if had is None else state, title="Lid <b>", tasks=rows[0])
        if had is not None:
            doc.get_doc_before_save()["tasks"] = rows[1]
        self.api._tell_task_holders(doc, doc.get_doc_before_save())
        return self.told()

    def test_a_person_is_told_of_the_tasks_they_get_in_one_message(self):
        messages = []
        self.frappe.sendmail = lambda **message: (messages.append(message), self.mail.append(message))
        self.assertEqual(self.save((SECOND, "Draw <i>", "Open"), (SECOND, "Test", "Open")), [[SECOND]])
        self.assertEqual(messages[0]["subject"], "2 tasks for you: X-1 - Lid <b>")
        self.assertIn("Draw &lt;i&gt;<br>Test<br>", messages[0]["message"])

    def test_only_a_new_open_task_of_somebody_else_is_told(self):
        draw = (SECOND, "Draw", "Open")
        for tasks, had, told in (
                ([draw], [draw], []),
                ([draw, (SECOND, "Test", "Open")], [draw], [[SECOND]]),
                ([draw], [(MANAGER, "Draw", "Open")], [[SECOND]]),
                ([draw], [(SECOND, "Draw", "Done")], [[SECOND]]),
                ([(SECOND, "Draw", "Done")], [draw], []),
                ([(ME, "Draw", "Open"), ("Administrator", "Draw", "Open"), (None, "Draw", "Open")], [], [])):
            with self.subTest(tasks=tasks, had=had):
                self.assertEqual(self.save(*tasks, had=had), told)
        self.assertEqual(self.said, [])

    def test_a_stopped_change_gives_nobody_a_task(self):
        for state in ("Rejected", "Cancelled"):
            self.assertEqual(self.save((SECOND, "Draw", "Open"), state=state), [])

    def test_the_author_hears_who_cannot_be_told(self):
        self.frappe.denied = {("PLM ECO", "read", SECOND)}
        self.assertEqual(self.save((SECOND, "Draw", "Open"), (GONE, "Test", "Open")), [])
        self.assertEqual(len(self.said), 1)
        self.assertIn("%s, %s" % (SECOND, GONE), self.said[0])

    def test_a_save_of_a_change_tells_the_task_holder(self):
        self.api.on_eco_update(record("PLM ECO", "Draft", before="Draft", title="t", tasks=[
            Row(assigned_to=SECOND, subject="Draw", status="Open")]))
        # The record as saved before has the same tasks, so nothing is new.
        self.assertEqual(self.told(), [])
        self.api.on_eco_update(record("PLM ECO", "Draft", title="t", tasks=[
            Row(assigned_to=SECOND, subject="Draw", status="Open")]))
        self.assertEqual(self.told(), [[SECOND]])

    def due(self, *tasks, state="Released"):
        """Run the daily job for (user, days until due, status) tasks; {person: number of lines}."""
        self.frappe.tables["PLM ECO"] = [{"name": "X-1", "title": "Lid", "state": state}]
        self.frappe.tables["PLM ECO Task"] = [
            {"parent": "X-1", "parenttype": "PLM ECO", "subject": "Draw", "status": status, "assigned_to": user,
             "due_date": None if days is None else str(NOW + days * DAY)[:10]} for user, days, status in tasks]
        self.api.remind_due_tasks()
        self.texts = [m["message"] for m in self.mail]
        lines = {m["recipients"][0]: m["message"].count("X-1</a>") for m in self.mail}
        self.told()
        return lines

    def test_open_tasks_are_reminded_from_the_due_date_in_one_mail(self):
        self.assertEqual(self.due((SECOND, 0, "Open"), (SECOND, -9, "Open"), (SECOND, 1, "Open"), (SECOND, -1, "Done"),
                                  (ME, -1, "Cancelled")), {SECOND: 2})
        self.assertEqual(self.due((SECOND, 1, "Open"), (SECOND, None, "Open")), {})

    def test_a_stopped_change_reminds_nobody(self):
        for state in ("Rejected", "Cancelled"):
            self.assertEqual(self.due((SECOND, -1, "Open"), state=state), {})

    def test_the_managers_get_the_tasks_of_people_who_cannot_act(self):
        self.frappe.denied = {("PLM ECO", "read", SECOND)}
        self.assertEqual(self.due((GONE, -1, "Open"), (SECOND, -1, "Open")), {MANAGER: 2})
        self.assertIn("assigned to %s" % GONE, self.texts[0])


class TestReview(NotificationCase):
    def test_a_submitted_part_tells_the_other_managers_once(self):
        def submit(before):
            self.api.on_review_update(record("PLM Item Revision", "In Review", before))
            return self.told()
        self.assertEqual(submit("Draft"), [])
        self.give("PLM Manager", ME, MANAGER)
        self.assertEqual(submit("Draft"), [[MANAGER]])
        self.assertEqual(submit(None), [[MANAGER]])
        self.assertEqual(submit("In Review"), [])

    def request(self, state, owner=SECOND):
        self.api.on_ecr_update(record("PLM ECR", state, "Submitted" if state != "Submitted" else "Draft", owner=owner))
        return self.told()

    def test_a_request_tells_its_deciders_and_an_answer_its_author(self):
        self.assertEqual(self.request("Submitted"), [])
        self.give("PLM Manager", ME, MANAGER)
        self.assertEqual(self.request("Submitted"), [[MANAGER]])
        for state in ("Approved", "Rejected", "Cancelled"):
            self.assertEqual(self.request(state), [[SECOND]])
        for state, owner in (("Converted", SECOND), ("Draft", GONE), ("Draft", ME), ("Approved", GONE), ("Approved", ME),
                             ("Cancelled", GONE), ("Cancelled", ME)):
            self.assertEqual(self.request(state, owner), [], (state, owner))

    def test_the_author_hears_that_a_request_came_back(self):
        self.api.on_ecr_update(record("PLM ECR", "Draft", "Submitted", name="ECR-1", owner=SECOND))
        self.assertEqual(self.mail[0]["subject"], "ECR-1 was returned to Draft by " + ME)
        self.assertEqual(self.told(), [[SECOND]])
        # The author heard of the rejection when it was made.
        self.api.on_ecr_update(record("PLM ECR", "Draft", "Rejected", owner=SECOND))
        self.assertEqual(self.told(), [])

    def test_the_owner_hears_that_a_part_or_bom_came_back(self):
        for doctype, hook in (("PLM Item Revision", self.api.on_revision_update), ("PLM BOM", self.api.on_bom_update)):
            for state, before, said in (("Draft", "In Review", "X-1 was returned to Draft by "),
                                        ("Cancelled", "In Review", "X-1 was cancelled by "),
                                        ("Cancelled", "Draft", "X-1 was cancelled by ")):
                with self.subTest(doctype, state=state, before=before):
                    hook(record(doctype, state, before, owner=SECOND))
                    self.assertEqual([m["subject"] for m in self.mail], [said + ME])
                    self.assertEqual(self.told(), [[SECOND]])
                    for owner in (ME, GONE, "Administrator"):
                        hook(record(doctype, state, before, owner=owner))
                    hook(record(doctype, state, state, owner=SECOND))
                    hook(record(doctype, state, None, owner=SECOND))
                    self.assertEqual(self.told(), [])

    def released(self, hook, before, owner=SECOND):
        getattr(self.api, hook)(record("PLM BOM", "Released", before, owner=owner))
        return self.told()

    def test_the_owner_hears_of_a_release_once(self):
        self.assertEqual(self.released("on_bom_update", "In Review"), [[SECOND]])
        for before, owner in (("Released", SECOND), (None, SECOND), ("In Review", GONE), ("In Review", ME)):
            self.assertEqual(self.released("on_bom_update", before, owner), [], (before, owner))
        self.api.on_bom_update(record("PLM BOM", "In Review", "Draft", owner=SECOND))
        self.assertEqual(self.told(), [])


class TestShares(NotificationCase):
    def setUp(self):
        super().setUp()
        self.frappe.tables["PLM Item Revision"] = [
            {"name": "P-A", "part_number": "P", "revision": "A", "state": "Obsolete"},
            {"name": "P-B", "part_number": "P", "revision": "B", "state": "Released", "title": None},
            {"name": "Q-A", "part_number": "Q", "revision": "A", "state": "Obsolete"}]

    def shared(self, revision, user=SECOND):
        self.api.on_share_update(record("PLM Supplier Share", None, item_revision=revision, user=user))
        return self.told()

    def test_a_supplier_hears_of_a_released_part_only(self):
        self.api.on_share_update(record("PLM Supplier Share", None, item_revision="P-B", user=SECOND))
        self.assertIn("<br><br>", self.mail[0]["message"])  # the part has no title
        self.assertEqual(self.told(), [[SECOND]])
        for revision, user in (("P-A", SECOND), ("unknown", SECOND), ("P-B", GONE)):
            self.assertEqual(self.shared(revision, user), [], (revision, user))
        self.frappe.get_all = None  # the disabled account is not even looked up for the mail
        self.assertEqual(self.shared("P-B", GONE), [])

    def test_a_new_revision_is_shared_again_only_with_holders_of_this_part(self):
        self.give("PLM Supplier", SECOND)
        share = {"user": SECOND, "item_revision": "Q-A"}
        self.frappe.tables["PLM Supplier Share"] = [share]
        self.give("PLM Document Controller", MANAGER)
        self.api.tell_reshare("P-B")
        self.assertEqual(self.told(), [])
        share["item_revision"] = "P-A"
        self.api.tell_reshare("unknown")
        self.assertEqual(self.told(), [])
        share["item_revision"] = "P-B"
        self.api.tell_reshare("P-A")  # replaced, so it is not shared again
        self.assertEqual(self.told(), [])
        share["item_revision"] = "P-A"
        self.api.tell_reshare("P-B")
        self.assertEqual(self.told(), [[MANAGER]])
        self.frappe.tables["Has Role"].pop()
        self.api.tell_reshare("P-B")
        self.assertEqual(self.told(), [])

    def retire(self, before="Released", state="Obsolete"):
        self.frappe.utils.get_url_to_report = None  # the report leaves out parts without a Released revision
        self.api.on_revision_update(record("PLM Item Revision", state, before=before, name="Q-A", part_number="Q"))
        self.messages = list(self.mail)
        return self.told()

    def test_the_controllers_hear_which_suppliers_were_given_a_retired_part(self):
        self.give("PLM Supplier", SECOND, GONE)
        self.give("PLM Manager", MANAGER)
        self.frappe.tables["User"][2]["full_name"] = "Mia <b>"
        self.frappe.tables["PLM Supplier Share"] = [
            {"user": u, "item_revision": r} for u, r in ((SECOND, "Q-A"), (SECOND, "Q-0"), (GONE, "Q-A"), (ME, "Q-A"))]
        self.frappe.tables["PLM Item Revision"].append({"name": "Q-0", "part_number": "Q", "state": "Obsolete"})
        self.assertEqual(self.retire(), [[MANAGER]])  # nobody is a document controller
        self.give("PLM Document Controller", ME)
        self.assertEqual(self.retire(), [[ME]])
        self.assertEqual(self.messages[0]["subject"], "Q-A is obsolete and was shared with 1 supplier")
        self.assertIn("<br>Mia &lt;b&gt;<br>", self.messages[0]["message"])
        self.frappe.tables["PLM Supplier Share"] = [{"user": SECOND, "item_revision": "Q-0"}]
        self.assertEqual(self.retire(), [[ME]])  # the earlier revision counts

    def test_no_mail_about_other_changes_or_parts_that_no_supplier_has(self):
        self.give("PLM Supplier", SECOND)
        self.give("PLM Document Controller", MANAGER)
        share = {"user": SECOND, "item_revision": "Q-A"}
        self.frappe.tables["PLM Supplier Share"] = [share]
        self.assertEqual(self.retire(before="Obsolete"), [])
        self.assertEqual(self.retire(state="Released"), [])
        share["item_revision"] = "P-A"
        self.assertEqual(self.retire(), [])


class TestFileReady(NotificationCase):
    def setUp(self):
        super().setUp()
        self.give("PLM Supplier", ME, SECOND, GONE)
        self.frappe.tables["User"] = [dict(u) for u in self.frappe.tables["User"]]
        self.frappe.tables["PLM Item Revision"] = [
            {"name": n, "part_number": n[0], "revision": n[2], "state": s}
            for n, s in (("P-A", "Released"), ("Q-B", "Released"), ("Q-A", "Obsolete"), ("R-A", "Released"))]
        self.frappe.tables["PLM Document Link"] = [
            {"document": "D-1", "parenttype": "PLM Item Revision", "parent": n} for n in ("P-A", "Q-B", "Q-A")]
        self.share((SECOND, "P-A"))

    def share(self, *pairs):
        self.frappe.tables["PLM Supplier Share"] = [
            {"name": "S-%d" % i, "user": u, "item_revision": r} for i, (u, r) in enumerate(pairs)]

    def save(self, before=("Draft", 1, "/private/files/d.pdf"), after=("Released", 1, "/private/files/d.pdf")):
        row = lambda v: Row(name="D-1", title="Lid <b>", state=v[0], external_visible=v[1], file=v[2])  # noqa: E731
        doc = row(after)
        doc["get_doc_before_save"] = lambda: before and row(before)
        self.api.on_document_update(doc)
        self.messages = list(self.mail)
        return self.told()

    def test_a_supplier_hears_once_about_all_their_parts(self):
        self.share((SECOND, "P-A"), (SECOND, "Q-B"), (ME, "Q-B"), (GONE, "P-A"), (MANAGER, "P-A"))
        self.assertEqual(self.save(), [[ME], [SECOND]])
        one, two = self.messages
        self.assertEqual(one["subject"], "New file for Q revision B: Lid <b>")
        self.assertEqual(two["subject"], "New file for 2 of your parts: Lid <b>")
        self.assertIn("Lid &lt;b&gt;<br>P revision A<br>Q revision B<br>", two["message"])
        self.assertNotIn("P revision A", one["message"])
        self.assertEqual((one["reference_name"], two["reference_name"]), ("S-2", "S-0"))

    def test_ticking_visible_on_a_released_document_counts_too(self):
        file = "/files/d.pdf"
        self.assertEqual(self.save(before=("Released", 0, file), after=("Released", 1, file)), [[SECOND]])

    def test_no_mail_when_nothing_new_can_be_downloaded(self):
        file = "/files/d.pdf"
        ready = ("Released", 1, file)
        for before, after in ((ready, ready), (("Draft", 0, file), ("Released", 0, file)), (None, ("Draft", 1, file)),
                              (ready, ("Obsolete", 1, file)), (("Draft", 1, None), ("Released", 1, None)),
                              (("Draft", 1, "https://x/d"), ("Released", 1, "https://x/d"))):
            with self.subTest(before=before, after=after):
                self.assertEqual(self.save(before, after), [])

    def test_the_creator_hears_that_somebody_else_released_or_retired_the_document(self):
        def move(before, after, owner=SECOND):
            self.api.on_document_update(record("PLM Document", after, before, name="D-1", owner=owner))
            self.messages = list(self.mail)
            return self.told()
        self.assertEqual(move("Draft", "Released"), [[SECOND]])
        self.assertEqual(self.messages[0]["subject"], "D-1 has been released by %s" % ME)
        self.assertEqual(self.messages[0]["reference_name"], "D-1")
        for before in ("Draft", "Released"):
            self.assertEqual(move(before, "Obsolete"), [[SECOND]])
            self.assertEqual(self.messages[0]["subject"], "D-1 was made obsolete by %s" % ME)
        for before, after, owner in (("Draft", "Released", ME), ("Draft", "Released", GONE),
                                     ("Draft", "Released", "Administrator"), ("Released", "Released", SECOND),
                                     ("Draft", "Draft", SECOND), (None, "Draft", SECOND)):
            with self.subTest(before=before, after=after, owner=owner):
                self.assertEqual(move(before, after, owner), [])

    def test_no_mail_about_a_replaced_revision_or_another_part(self):
        for revision in ("Q-A", "R-A"):
            self.share((SECOND, revision))
            self.assertEqual(self.save(), [])


class TestPlanners(NotificationCase):
    def setUp(self):
        super().setUp()
        self.give("PLM Planner", SECOND)
        self.frappe.tables.update({
            "PLM Item Revision": [
                {"name": "P-A", "part_number": "P", "state": "Obsolete"},
                {"name": "P-B", "part_number": "P", "state": "Released"},
                {"name": "Q-A", "part_number": "Q", "state": "Obsolete"},
                {"name": "Q-B", "part_number": "Q", "state": "Released"}],
            "PLM BOM": [{"name": "B-OLD", "item_revision": "P-A", "state": "Obsolete"},
                        {"name": "B-NEW", "item_revision": "P-B", "state": "Released"},
                        {"name": "B-ELSE", "item_revision": "Q-A", "state": "Obsolete"}],
            "BOM": [{"name": "ERP-OLD", "plm_bom": "B-OLD"}, {"name": "ERP-NEW", "plm_bom": "B-NEW"},
                    {"name": "ERP-ELSE", "plm_bom": "B-ELSE"}],
            "Work Order": [{"name": "WO-OLD", "bom_no": "ERP-OLD", "status": "In Process"},
                           {"name": "WO-NEW", "bom_no": "ERP-NEW", "status": "In Process"},
                           {"name": "WO-ELSE", "bom_no": "ERP-ELSE", "status": "In Process"},
                           {"name": "WO-DONE", "bom_no": "ERP-OLD", "status": "Completed"}]})

    def tell(self, **line):
        keys = ("item_revision_from", "item_revision_to", "bom_from", "bom_to")
        self.api.tell_planners(Row(name="X-1", affected_items=[Row({k: line.get(k) for k in keys})]))
        found = [m["message"].split("<br>")[1] for m in self.mail]
        self.told()
        return found

    def test_the_mail_names_the_open_orders_on_what_this_change_replaced(self):
        self.assertEqual(self.tell(item_revision_from="P-A", item_revision_to="P-B"), ["WO-OLD"])
        self.assertEqual(self.tell(bom_from="B-OLD", bom_to="B-NEW"), ["WO-OLD"])

    def test_nothing_is_sent_when_nothing_was_replaced_or_nobody_plans(self):
        self.assertEqual(self.tell(item_revision_to="P-B"), [])
        self.assertEqual(self.tell(bom_from="B-OLD", bom_to="B-OLD"), [])
        self.frappe.tables["Has Role"] = []
        self.assertEqual(self.tell(item_revision_from="P-A", item_revision_to="P-B"), [])


class TestDailyJobs(NotificationCase):
    def setUp(self):
        super().setUp()
        self.give("PLM Manager", MANAGER)

    def waiting(self, days, **values):
        self.frappe.tables["PLM ECO"] = [dict(
            {"name": "X-1", "title": "t", "state": "In Approval", "submitted_on": NOW - days * DAY,
             "modified": NOW - days * DAY, "approvals": []}, **values)]
        self.api.remind_aging_approvals()
        return len(self.told())

    def remind_after(self, days):
        self.frappe.singles[("PLM Settings", "approval_reminder_days")] = days
        self.frappe.singles[("PLM Settings", "stale_checkout_days")] = days

    def test_approvals_are_reminded_after_three_days_or_as_set(self):
        self.assertEqual((self.waiting(4), self.waiting(2)), (1, 0))
        self.remind_after(5)
        self.assertEqual((self.waiting(6), self.waiting(4)), (1, 0))
        self.remind_after(0)
        self.assertEqual(self.waiting(90), 0)

    def test_the_wait_counts_from_the_last_earlier_stage(self):
        # Asked for the second stage yesterday, so ten days since submission do not matter.
        row = {"parent": "X-1", "parenttype": "PLM ECO", "approver_role": "PLM Approver"}
        self.frappe.tables["PLM ECO Approval"] = [
            dict(row, stage=1, decision="Approved", decided_on=NOW - DAY), dict(row, stage=2, decision="Pending")]
        self.assertEqual(self.waiting(10), 0)
        self.frappe.tables["PLM ECO Approval"][0]["decided_on"] = NOW - 8 * DAY
        self.assertEqual(self.waiting(10), 1)

    def request(self, days, state="Submitted", owner=ME, linked_eco=None):
        self.frappe.tables["PLM ECR"] = [
            {"name": "R-1", "title": "Loose <b>lid", "state": state, "owner": owner, "linked_eco": linked_eco,
             "modified": NOW - days * DAY}]
        self.api.remind_waiting_requests()

    def test_change_requests_are_reminded_after_three_days_or_as_set(self):
        self.give("PLM Quality Manager", SECOND, MANAGER, GONE)
        self.request(4)
        mail = self.mail[0]
        self.assertEqual(mail["subject"], "Reminder: change request waits for a decision: R-1 - Loose <b>lid")
        self.assertIn("Loose &lt;b&gt;lid", mail["message"])
        self.assertEqual((mail["reference_doctype"], mail["reference_name"]), ("PLM ECR", "R-1"))
        self.assertEqual(self.told(), [[MANAGER, SECOND]])  # one mail each, whatever roles they have
        for limit, age, mails in ((3, 2, 0), (5, 6, 1), (5, 4, 0), (0, 90, 0)):
            with self.subTest(limit=limit, age=age):
                self.remind_after(limit)
                self.request(age)
                self.assertEqual(len(self.told()), mails)

    def test_the_managers_hear_of_an_approved_request_without_a_change_order(self):
        self.give("PLM Quality Manager", SECOND)
        self.request(4, state="Approved", owner=MANAGER)  # a manager can answer their own request
        mail = self.mail[0]
        self.assertEqual(mail["subject"],
                         "Reminder: approved change request needs a change order: R-1 - Loose <b>lid")
        self.assertIn("Loose &lt;b&gt;lid", mail["message"])
        self.assertEqual((mail["reference_doctype"], mail["reference_name"]), ("PLM ECR", "R-1"))
        self.assertEqual(self.told(), [[MANAGER]])
        for limit, age, eco, mails in ((3, 2, None, 0), (3, 9, "X-1", 0), (5, 4, None, 0), (5, 6, None, 1),
                                       (0, 90, None, 0)):
            with self.subTest(limit=limit, age=age, eco=eco):
                self.remind_after(limit)
                self.request(age, state="Approved", linked_eco=eco)
                self.assertEqual(len(self.told()), mails)

    def test_a_request_in_another_state_is_not_reminded(self):
        for state in ("Draft", "Rejected", "Cancelled"):
            self.request(9, state=state)
        self.assertEqual(self.told(), [])

    def test_an_author_is_not_asked_to_decide_their_own_request(self):
        self.give("PLM Quality Manager", SECOND)
        self.request(4, owner=MANAGER)
        self.assertEqual(self.told(), [[SECOND]])

    def test_the_managers_hear_of_a_request_that_nobody_can_decide(self):
        self.request(4, owner=MANAGER)
        self.assertEqual(self.mail[0]["subject"], "Nobody can decide the change request: R-1 - Loose <b>lid")
        self.assertIn("Its author cannot decide it.", self.mail[0]["message"])
        self.assertEqual(self.told(), [[MANAGER]])

    def review(self, days=4, owner=ME, bom_owner=ME, state="In Review"):
        """Run the job for a part and its BOM; answers with who was told how many records."""
        asked = {"state": state, "modified": NOW - days * DAY}
        self.frappe.tables["PLM Item Revision"] = [dict(asked, name="P-1", title="Lid <b>", owner=owner)]
        self.frappe.tables["PLM BOM"] = [dict(asked, name="B-1", item_revision="P-1", owner=bom_owner)]
        self.api.remind_waiting_reviews()
        self.sent = {m["recipients"][0]: m for m in self.mail}
        self.assertEqual(len(self.told()), len(self.sent))
        return {user: m["message"].count("<a ") for user, m in self.sent.items()}

    def test_parts_and_boms_in_review_are_reminded_in_one_mail(self):
        self.give("PLM Manager", GONE)
        self.assertEqual(self.review(), {MANAGER: 2})
        mail = self.sent[MANAGER]
        self.assertEqual(mail["subject"], "Reminder: 2 parts or BOMs in review")
        self.assertIn("P-1 - Lid &lt;b&gt;<br>", mail["message"])
        self.assertNotIn("You created", mail["message"])
        for limit, age, found in ((3, 2, {}), (5, 6, {MANAGER: 2}), (5, 4, {}), (0, 90, {})):
            with self.subTest(limit=limit, age=age):
                self.remind_after(limit)
                self.assertEqual(self.review(age), found)
        for state in ("Draft", "Released", "Obsolete", "Cancelled"):
            self.assertEqual(self.review(9, state=state), {}, state)

    def test_a_record_that_a_change_will_release_is_not_reminded(self):
        self.frappe.tables["PLM ECO Item"] = [
            {"parent": "X-1", "parenttype": "PLM ECO", "item_revision_to": "P-1", "bom_to": "B-1"}]
        for state, found in (("In Approval", {}), ("Approved", {}),
                             ("Draft", {MANAGER: 2}), ("Cancelled", {MANAGER: 2})):
            self.frappe.tables["PLM ECO"] = [{"name": "X-1", "state": state}]
            self.assertEqual(self.review(), found, state)

    def test_a_manager_is_not_asked_to_release_their_own_part(self):
        self.give("PLM Manager", SECOND)
        self.assertEqual(self.review(owner=MANAGER, bom_owner=MANAGER), {MANAGER: 1, SECOND: 2})
        self.assertNotIn("P-1 - Lid", self.sent[MANAGER]["message"])

    def test_the_only_manager_hears_that_their_own_part_needs_another_one(self):
        self.assertEqual(self.review(owner=MANAGER, bom_owner=MANAGER), {MANAGER: 2})
        self.assertEqual(self.sent[MANAGER]["message"].count("Give another person the PLM Manager role"), 1)

    def held(self, days):
        self.frappe.tables["PLM Document"] = [
            {"name": "D1", "title": "t", "checked_out_by": SECOND, "checked_out_on": NOW - days * DAY},
            {"name": "D2", "title": "t", "checked_out_by": None, "checked_out_on": NOW - days * DAY}]
        self.api.remind_stale_checkouts()
        copied = [m["cc"] for m in self.mail]
        return self.told(), copied

    def test_check_outs_are_reminded_after_seven_days_or_as_set(self):
        self.assertEqual((self.held(8), self.held(6)), (([[SECOND]], [[]]), ([], [])))
        self.remind_after(9)
        self.assertEqual(self.held(8), ([], []))
        self.remind_after(0)
        self.assertEqual(self.held(90), ([], []))

    def test_managers_get_a_copy_when_the_site_asks_for_it(self):
        self.frappe.singles[("PLM Settings", "notify_manager_on_stale")] = 1
        self.assertEqual(self.held(8), ([[SECOND]], [[MANAGER]]))

    def test_only_a_checked_in_draft_waits_for_release(self):
        self.give("PLM Document Controller", SECOND)
        self.frappe.tables["PLM Document"] = [
            {"name": "D%d" % n, "title": "t", "state": "Draft", "version": n, "checked_out_by": None} for n in (0, 1)]
        self.frappe.tables["PLM Document Version"] = [
            {"parent": "D%d" % n, "parenttype": "PLM Document", "version": n, "checked_in_on": NOW - DAY} for n in (0, 1)]
        self.api.remind_documents_to_release()
        self.assertEqual(self.mail[0]["subject"], "Waiting for release: 1 document checked in yesterday")
        self.assertEqual(self.told(), [[SECOND]])
        self.frappe.tables["Has Role"] = []
        self.api.remind_documents_to_release()
        self.assertEqual(self.told(), [])

    def test_the_reminders_run_every_day(self):
        daily = self.load("hooks").scheduler_events["daily"]
        for job in ("remind_aging_approvals", "remind_waiting_requests", "remind_waiting_reviews",
                    "remind_due_tasks", "remind_stale_checkouts"):
            self.assertIn("chatnext_plm.chatnext_plm.notifications." + job, daily)

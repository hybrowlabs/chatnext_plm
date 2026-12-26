# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""The owner is told once, when the automatic sync retries are used up."""

from tests.fake_frappe import FrappeTest, Row

BOM = "PLM BOM"


class SyncTest(FrappeTest):
    def setUp(self):
        super().setUp()
        self.mails = []
        self.frappe.tables[BOM] = [{"name": "B1", "owner": "eng@example.com", "sync_attempts": 0}]
        self.frappe.get_hooks = lambda name: {BOM: ["handler"]} if name == "plm_sync_handlers" else []
        self.frappe.get_attr = lambda path: self.fail_sync
        self.frappe.db.savepoint = lambda name: None
        self.frappe.db.rollback = lambda save_point=None: None
        self.frappe.log_error = lambda **kw: None
        self.frappe.clear_last_message = lambda: None
        self.frappe.get_doc = lambda values: Row(insert=lambda **kw: None)
        self.frappe.sendmail = lambda **message: self.mails.append(message)
        self.jobs = self.load("sync_jobs")

    def fail_sync(self, name):
        raise RuntimeError("Item Group <b> missing")


class TestSyncGiveUpMail(SyncTest):
    def test_one_mail_when_the_last_retry_fails(self):
        for _attempt in range(4):
            self.jobs.run_one(BOM, "B1")
        self.assertEqual(self.mails, [])
        self.jobs.run_one(BOM, "B1")
        self.assertEqual([m["recipients"] for m in self.mails], [["eng@example.com"]])
        self.assertIn("B1", self.mails[0]["subject"])
        self.assertIn("Item Group &lt;b&gt; missing", self.mails[0]["message"])

    def test_a_mail_failure_does_not_break_the_job(self):
        def refuse(**message):
            raise RuntimeError("no Email Account")

        self.frappe.sendmail = refuse
        self.frappe.tables[BOM][0]["sync_attempts"] = 4
        self.assertEqual(self.jobs.run_one(BOM, "B1"), "Failed")

    def test_managers_are_told_when_the_owner_has_left_or_is_no_person(self):
        self.frappe.tables["User"] = [{"name": "eng@example.com", "enabled": 0},
                                      {"name": "m@example.com", "enabled": 1}]
        self.frappe.tables["Has Role"] = [
            {"role": "PLM Manager", "parenttype": "User", "parent": "m@example.com"}]
        for owner in ("eng@example.com", "Administrator", "Guest", None):
            self.mails.clear()
            self.frappe.tables[BOM][0].update(owner=owner, sync_attempts=4)
            self.jobs.run_one(BOM, "B1")
            self.assertEqual([m["recipients"] for m in self.mails], [["m@example.com"]], owner)

    def test_a_failure_without_a_text_still_gives_a_reason(self):
        self.frappe.get_attr = lambda path: self.fail_without_text
        self.jobs.run_one(BOM, "B1")
        self.assertEqual(self.frappe.tables[BOM][0]["sync_error"], "Sync failed")

    def fail_without_text(self, name):
        raise RuntimeError


class TestOneMessagePerRun(SyncTest):
    """One fault can stop every sync; each person then gets one message, not one per record (#859)."""

    PART = "PLM Item Revision"

    def setUp(self):
        super().setUp()
        self.frappe.get_hooks = lambda name: (
            {BOM: ["handler"], self.PART: ["handler"]} if name == "plm_sync_handlers" else [])
        self.frappe.tables.update({
            BOM: [self.last("B1", "eng@example.com"), self.last("B2", "Administrator")],
            self.PART: [self.last("P1", "eng@example.com"), self.last("P2", "boss@example.com")],
            "User": [{"name": u + "@example.com", "enabled": 1} for u in ("eng", "boss", "m")],
            "Has Role": [{"role": "PLM Manager", "parenttype": "User", "parent": u + "@example.com"}
                         for u in ("boss", "m")]})

    def last(self, name, owner):
        """A record with one automatic retry left, due now."""
        return {"name": name, "owner": owner, "sync_status": "Failed", "sync_attempts": 4,
                "last_sync_attempt": None}

    def sent(self):
        return {tuple(m["recipients"]): [n for n in ("P1", "P2", "B1", "B2") if "/%s\"" % n in m["message"]]
                for m in self.mails}

    def test_each_person_gets_one_message_with_their_records(self):
        self.jobs.retry_due_syncs()
        self.assertEqual(len(self.mails), 3)
        self.assertEqual(self.sent(), {("eng@example.com",): ["P1", "B1"],
                                       ("boss@example.com",): ["P2", "B2"], ("m@example.com",): ["B2"]})
        two, _boss, one = self.mails
        self.assertEqual(two["subject"], "ERPNext sync failed for 2 records, automatic retries stopped")
        self.assertEqual(two["message"].count("Item Group &lt;b&gt; missing"), 2)
        self.assertEqual(one["subject"], "B2: ERPNext sync failed, automatic retries stopped")
        listed = {tuple(users): (doc["document_type"], doc["document_name"]) for users, doc in self.listed}
        self.assertEqual(listed[("eng@example.com",)], ("PLM Sync Log", None))
        self.assertEqual(listed[("m@example.com",)], (BOM, "B2"))

    def test_people_with_the_same_records_share_a_message(self):
        self.frappe.tables[self.PART] = []
        self.jobs.retry_due_syncs()
        self.assertEqual(self.sent(), {("eng@example.com",): ["B1"],
                                       ("boss@example.com", "m@example.com"): ["B2"]})

    def test_nobody_is_told_while_retries_are_left(self):
        for record in self.frappe.tables[BOM] + self.frappe.tables[self.PART]:
            record["sync_attempts"] = 1
        self.jobs.retry_due_syncs()
        self.assertEqual((self.mails, self.listed), ([], []))

    def test_a_run_that_is_cut_short_still_tells(self):
        events, write = [], self.jobs.write_log
        self.frappe.db.rollback = lambda save_point=None: save_point or events.append("rollback")
        self.frappe.sendmail = lambda **message: events.append(message["subject"].split(":")[0])
        self.frappe.db.commit = lambda: events.append("commit")

        def refuse(doctype, name, *args):
            if name == "P2":
                raise RuntimeError("no connection")
            write(doctype, name, *args)

        self.jobs.write_log = refuse
        with self.assertRaisesRegex(RuntimeError, "no connection"):
            self.jobs.retry_due_syncs()
        self.assertEqual(events[-3:], ["rollback", "P1", "commit"])


class TestDailyCheckMessage(SyncTest):
    """The daily check tells about a BOM that differs in ERPNext, which no retry corrects (#869)."""

    def setUp(self):
        super().setUp()
        self.frappe.tables[BOM] = [{"name": n, "owner": "eng@example.com", "sync_status": "Synced"}
                                   for n in ("B1", "B2")]
        self.jobs._check_items = lambda: None

    def check(self, *found):
        self.jobs.bom_drift = Row(find=lambda: iter(found))
        self.jobs.daily_drift_check()

    def test_one_bom_is_named_with_the_difference(self):
        self.check(("B1", "qty: PLM=2.0 ERPNext=9.0"))
        mail, = self.mails
        self.assertEqual((mail["recipients"], mail["subject"]),
                         (["eng@example.com"], "B1: ERPNext BOM differs from PLM"))
        self.assertIn("qty: PLM=2.0 ERPNext=9.0", mail["message"])

    def test_several_boms_are_in_one_message(self):
        self.check(("B1", "quantity"), ("B2", "missing <b>"))
        mail, = self.mails
        self.assertEqual(mail["subject"], "ERPNext BOM differs from PLM for 2 records")
        for text in ("quantity", "missing &lt;b&gt;", '/B1"', '/B2"'):
            self.assertIn(text, mail["message"])

    def test_nothing_is_sent_when_all_agree(self):
        self.check()
        self.assertEqual(self.mails, [])

    def test_a_check_that_is_cut_short_still_tells(self):
        def find():
            yield "B1", "quantity"
            raise RuntimeError("no connection")

        self.jobs.bom_drift = Row(find=find)
        with self.assertRaisesRegex(RuntimeError, "no connection"):
            self.jobs.daily_drift_check()
        self.assertEqual([m["subject"] for m in self.mails], ["B1: ERPNext BOM differs from PLM"])

# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""The approver's review page and list of past decisions."""
import unittest

from chatnext_plm.logic import persona
from tests.test_part_page import page_of
from tests.test_studio_app import blocks, scripts, sources

OPEN = "'/plm/review/' + encodeURIComponent(dataItem.%s)"


def repeaters(page):
    return " ".join(sources(blocks(page)))


class TestReviewPage(unittest.TestCase):
    def setUp(self):
        self.page = page_of("plm-review")
        self.conditions = [b.get("visibilityCondition", "") for b in blocks(self.page)]
        self.shown = " ".join(b["componentProps"].get("text") or b["componentProps"].get("label", "")
                              for b in blocks(self.page) if b["componentName"] in ("TextBlock", "Badge"))

    def test_it_reads_the_change_named_in_the_address(self):
        self.assertEqual(self.page["route"], "/review/:name")
        resources = {r["resource_name"]: (r["url"], r.get("params")) for r in self.page["resources"]}
        self.assertEqual(resources["review"], ("chatnext_plm.api.approver.get_eco_review",
                                               '{"eco": "{{ route.params.name }}"}'))

    def test_it_shows_differences_impact_and_approvals(self):
        for field in ("reason", "impact_summary", "documents", "change_description",
                      "decision", "comment"):
            self.assertIn(field, self.shown)
        self.assertIn("review.data?.items", repeaters(self.page))
        self.assertIn("review.data?.approvals", repeaters(self.page))

    def test_the_changed_fields_of_a_part_have_a_line_each(self):
        text, = [b for b in blocks(self.page) if b.get("componentProps", {}).get("text") == "{{ item.fields }}"]
        self.assertEqual(text["baseStyles"]["whiteSpace"], "pre-line")
        self.assertEqual(text["visibilityCondition"], "item.fields")

    def test_the_change_has_badges_labelled_facts_and_a_table_of_items(self):
        for label in ("Type", "Raised by", "Effective", "Affected items"):
            self.assertIn(label, self.shown)
        badges = [b["componentProps"]["label"] for b in blocks(self.page) if b["componentName"] == "Badge"]
        self.assertIn("{{ review.data?.eco?.state }}", badges)
        rows = [b["componentProps"]["items"] for b in blocks(self.page) if b["componentName"] == "ListRows"]
        self.assertIn("{{ review.data?.items || [] }}", rows)

    def test_the_approvals_go_below_the_tables_where_both_do_not_fit(self):
        # Studio's tablet styles do not reach an 820 px window, so the row itself has to wrap.
        columns, = [b for b in blocks(self.page) if b.get("baseStyles", {}).get("flexWrap") == "wrap"
                    and b["baseStyles"].get("gap") == "28px"]
        main, aside = [c["baseStyles"]["flex"].split() for c in columns["children"]]
        self.assertEqual((main[2], aside[2]), ("40rem", "20rem"))
        self.assertGreater(int(main[0]), 100 * int(aside[0]))  # the main column takes the spare room

    def test_the_header_keeps_its_height_when_the_actions_wrap(self):
        header = next(b for b in blocks(self.page) if b.get("componentName") == "header")
        self.assertEqual(header["baseStyles"]["flexShrink"], 0)

    def test_the_phone_tab_bar_is_not_see_through(self):
        # --surface-white is not a token of the theme: the page showed through the bar.
        self.assertNotIn("--surface-white", str(self.page["blocks"]))

    def test_bom_changes_are_a_table_that_can_be_filtered(self):
        self.assertIn("review.data?.bom_rows?.filter((r) => show === 'All' || r.status === show)",
                      repeaters(self.page))
        self.assertIn({"variable_name": "show", "variable_type": "String", "initial_value": '"All"'},
                      [{k: v[k] for k in ("variable_name", "variable_type", "initial_value")}
                       for v in self.page["variables"]])

    def test_the_filter_sits_under_the_heading_of_its_table(self):
        section = next(b for b in blocks(self.page)
                       if b.get("visibilityCondition") == "review.data?.bom_rows?.length")
        heading, tabs = section["children"][:2]
        self.assertIn("BOM changes", heading["componentProps"]["text"])
        self.assertEqual(tabs["componentName"], "TabButtons")

    def test_a_phone_card_has_no_label_for_an_empty_list_of_documents(self):
        label = next(b for b in blocks(self.page) if b.get("componentProps", {}).get("text") == "Documents"
                     and "mobileStyles" in b)
        # 0 documents is not a value to show.
        self.assertIn("documents?.length > 0", label["visibilityCondition"])

    def test_the_row_of_an_item_opens_its_part(self):
        opens = [s for s in scripts(self.page) if "/part/" in s]
        self.assertEqual(len(opens), 1)
        self.assertIn("if (item.item_revision_to)", opens[0])

    def test_the_account_button_shows_an_icon_when_the_name_is_missing(self):
        button = next(b for b in blocks(self.page)
                      if b.get("componentProps", {}).get("ariaLabel") == "Account")
        self.assertIn("lucide-user", button["componentProps"]["icon"])

    def test_it_shows_the_terms_being_signed_off(self):
        self.assertIn("review.data?.eco?.terms", self.shown)
        for key in ("approver", "quality"):
            page = page_of(persona.BY_KEY[key].home_page)
            texts = [b.get("componentProps", {}).get("text") for b in blocks(page)]
            self.assertIn("{{ dataItem.terms }}", texts, key)

    def test_only_a_pending_approver_gets_the_buttons(self):
        self.assertIn("review.data?.can_decide", self.conditions)
        decisions = [s for s in scripts(self.page) if "approver.decide" in s]
        self.assertEqual(len(decisions), 3)  # Approve, Reject, and Reject in the phone dialog
        for script in decisions:
            self.assertIn("eco: route.params.name", script)
            self.assertIn("review.reload()", script)
            self.assertNotIn("picked", script)
        self.assertTrue(any("Add a comment to reject" in s for s in decisions))

    def test_reject_asks_for_the_comment_in_a_dialog_on_a_phone(self):
        dialog = next(b for b in blocks(self.page) if b["componentName"] == "Dialog")
        self.assertEqual(dialog["componentProps"]["modelValue"], {"$type": "variable", "name": "asking"})
        self.assertIn("Textarea", [b["componentName"] for b in blocks_under(dialog)])
        header = next(s for s in scripts(self.page) if "window.innerWidth < 576" in s)
        self.assertIn("asking.value = true", header)
        self.assertIn("Add a comment to reject", header)
        variable = next(v for v in self.page["variables"] if v["variable_name"] == "asking")
        self.assertEqual((variable["variable_type"], variable["initial_value"]), ("Boolean", "false"))


def blocks_under(block):
    for child in block.get("children", []):
        yield child
        yield from blocks_under(child)


class TestReviewersHome(unittest.TestCase):
    def test_both_deciding_roles_open_reviews(self):
        for key in ("approver", "quality"):
            page = page_of(persona.BY_KEY[key].home_page)
            found = " ".join(scripts(page))
            self.assertIn(OPEN % "name", found, key)
            self.assertNotIn("decided.data", repeaters(page), key)  # it has its own page

    def test_past_decisions_are_a_page_that_opens_the_review(self):
        page = page_of("plm-decided")
        self.assertIn("decided.data", repeaters(page))
        self.assertIn("'/plm/review/' + encodeURIComponent(item.eco)", " ".join(scripts(page)))


if __name__ == "__main__":
    unittest.main()

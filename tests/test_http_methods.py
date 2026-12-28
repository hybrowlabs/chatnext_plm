# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Methods that change data refuse GET: Frappe answers a GET and then undoes its changes."""

import ast
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "chatnext_plm"

# Methods that only read, by module. Everything else must be @frappe.whitelist(methods=["POST"]).
# The downloads write their own log line, and Frappe is told to keep it on a GET.
READS = {
    "api.admin": "get_health get_sync_log",
    "api.approver": "card_oldest_waiting_days card_waiting_for_me get_decisions get_eco_review get_queue",
    "api.cad": "download_model get_preview",
    "api.common": "get_changes get_library_documents get_my_home get_navigation get_notifications "
                  "get_requests get_user_name",
    "api.counts": "get_counts",
    "api.doccontrol": "card_documents_to_release card_stale_checkouts get_checkouts "
                      "get_documents_to_release get_outdated_shares "
                      "get_release_document get_share_options get_share_preview get_shares "
                      "get_unlinked_documents search_draft_parts search_released_parts",
    "api.engineer": "get_bom get_bom_levels get_change get_change_options get_class_attributes get_compare "
                    "get_document get_new_part_options get_part get_workbench search_components search_parts",
    "api.first_change": "get_guide get_invitation",
    "api.invites": "get_invite_options",
    "api.manager": "card_aging_ecos get_approvers get_pending_approvals get_recent_syncs "
                   "get_release_preview get_release_sync get_request get_schedule get_stuck_ecos get_today",
    "api.planner": "card_ecos_with_open_wos get_impact get_impact_table get_old_bom_work_orders "
                   "get_planner_home get_upcoming_releases",
    "api.profiles": "get_profiles",
    "api.samples": "get_sample_status preview_removal",
    "api.quality": "card_open_quality_ecos get_summary",
    "api.readiness": "get_readiness",
    "api.setup": "get_data_sources get_next_part_number get_open_setup get_setup",
    "api.supplier": "download get_preview get_shared_parts supplier_users",
    "api.viewer": "search_parts",
    "cad.api.connector": "download get_checkin get_session get_status get_structure search",
    "chatnext_plm.doctype.plm_bom.plm_bom": "explode",
    "chatnext_plm.doctype.plm_item_revision.plm_item_revision": "compare_revisions get_revision_history",
    "chatnext_plm.report.plm_bom_compare.plm_bom_compare": "compare_boms",
    "extensions": "get_ai_context get_form_sections",
    "integration.adoption_run": "download_skipped preview",
    "integration.version_files": "zip_files",
}
# A long list of files does not fit into an address, so a read may accept POST as well.
READ = ["frappe.whitelist()", "frappe.whitelist(methods=['GET'])", "frappe.whitelist(methods=['GET', 'POST'])"]
READING = {"chatnext_plm.%s.%s" % (module, name) for module, names in READS.items() for name in names.split()}


def whitelisted():
    """The decorator of each whitelisted function and document method, by dotted path."""
    found = {}
    for path in sorted(APP.rglob("*.py")):
        module = ".".join(path.relative_to(ROOT).with_suffix("").parts)
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.FunctionDef):
                for decorator in map(ast.unparse, node.decorator_list):
                    if decorator.startswith("frappe.whitelist"):
                        found["%s.%s" % (module, node.name)] = decorator
    return found


class TestHttpMethods(unittest.TestCase):
    def test_a_method_reads_or_accepts_only_post(self):
        found = whitelisted()
        self.assertGreater(len(found), 90)
        self.assertEqual(READING - set(found), set(), "listed in READS but not whitelisted")
        for name, decorator in found.items():
            with self.subTest(method=name):
                self.assertIn(
                    decorator, READ if name in READING else ["frappe.whitelist(methods=['POST'])"],
                    "a method that only reads belongs in READS; one that changes data accepts only POST")

    def test_pages_load_their_data_with_reading_methods(self):
        urls = {resource["url"] for page in (ROOT / "studio/plm/studio_page").rglob("*.json")
                for resource in json.loads(page.read_text())["resources"]
                if resource.get("method") == "GET"}
        self.assertGreater(len(urls), 20)
        self.assertEqual({u for u in urls if u.startswith("chatnext_plm.")} - READING, set())


if __name__ == "__main__":
    unittest.main()

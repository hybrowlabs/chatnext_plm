# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

plm_release_guards = ["tests.stub_addin.handlers.release_guard"]
plm_lifecycle_events = ["tests.stub_addin.handlers.lifecycle"]
plm_impact_providers = ["tests.stub_addin.handlers.impact"]
plm_bom_validators = ["tests.stub_addin.handlers.bom_validator"]
plm_sync_extensions = ["tests.stub_addin.handlers.sync_extension"]
plm_approval_gates = ["tests.stub_addin.handlers.approval_gate"]
plm_document_download_transformers = ["tests.stub_addin.handlers.watermark"]
plm_item_file_filters = ["tests.stub_addin.handlers.item_file_filter"]
plm_cad_parsers = {"xyz": "tests.stub_addin.handlers.parse_xyz"}
plm_abac_checks = ["tests.stub_addin.handlers.abac"]
plm_form_sections = ["tests.stub_addin.handlers.form_section"]
plm_ai_context_providers = ["tests.stub_addin.handlers.ai_context"]
plm_webhook_events = ["tests.stub_addin.handlers.webhook"]

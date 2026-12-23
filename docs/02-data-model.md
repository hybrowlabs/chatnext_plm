# Chatnext PLM — Data Model

Proposed Frappe DocTypes (prefix "PLM"). State lives in `status` fields driven by Frappe Workflow. Synthetic data only.

## Conventions
- Released records: `validate()` rejects changes unless made through the ECO implementation path (server-side flag).
- Child tables are named "<Parent> <Thing>".

## PLM Settings (Single)
default_item_group (Link Item Group), default_uom (Link UOM), revision_scheme (Select: Letters/Numbers), erpnext_sync_enabled (Check), auto_sync_on_release (Check), require_eco_for_change (Check, default 1).

## PLM Item
item_code (Data, unique, reqd; autoname), item_name, description (Text Editor), item_group (Link Item Group), stock_uom (Link UOM), current_revision (Link PLM Item Revision; latest Released), erpnext_item (Link Item, read-only; set on sync).

## PLM Item Revision
Name: `{plm_item}-{revision}`.
plm_item (Link PLM Item, reqd), revision (Data, reqd; unique with plm_item), status (Draft/In Review/Released/Obsolete), released_on (Datetime), effective_from (Date), previous_revision (Link PLM Item Revision), eco (Link PLM ECO), change_note (Small Text), attributes (Table PLM Item Revision Attribute: key, value), documents (Table PLM Item Revision Document: document, document_version).

## PLM BOM
item_revision (Link PLM Item Revision, reqd), bom_revision (Data), status (same as above), quantity (Float, default 1), uom (Link UOM), effective_from (Date), components (Table PLM BOM Line), erpnext_bom (Link BOM, read-only), eco (Link PLM ECO).

### PLM BOM Line (child)
component_revision (Link PLM Item Revision), qty (Float > 0), uom (Link UOM), reference (Data), sub_bom (Link PLM BOM, optional), scrap_percent (Percent).
Validation: no cycles through sub_bom / where-used graph.

## PLM Document
title (Data, reqd), doc_type (Link PLM Document Type), status, current_version (Int), checked_out_by (Link User), checked_out_on (Datetime), versions (Table PLM Document Version), eco (Link PLM ECO).

### PLM Document Version (child)
version (Int), file (Attach), uploaded_by (Link User), uploaded_on (Datetime), comment (Small Text), file_hash (Data, SHA-256).

## PLM Document Type
type_name (Data, unique), allowed_extensions (Small Text), requires_review (Check).

## PLM ECO
title (reqd), eco_type (Item/BOM/Document/Mixed), priority (Low/Medium/High/Critical), reason (Text Editor), status (Draft/In Review/Approved/Implemented/Rejected/Cancelled), requested_by (Link User), target_date (Date), affected_items (Table PLM ECO Affected Item), approvals (Table PLM ECO Approval), implemented_on (Datetime).

### PLM ECO Affected Item (child)
object_type (Item Revision/BOM/Document), item_revision / bom / document (Links), proposed_revision (Link), action (Revise/Obsolete/New).

### PLM ECO Approval (child, read-only)
role, user, decision (Approved/Rejected), comment, decided_on.

## PLM Approval Matrix (optional)
eco_type, min_priority; rows: role, sequence.

## PLM Sync Log
reference_doctype, reference_name, target_doctype (Item/BOM), target_name, status (Success/Failed/Retry), error (Long Text), attempted_on, retry_count.

## Status workflows
- Item Revision / BOM / Document: Draft -> In Review (Engineer); In Review -> Released (Reviewer); In Review -> Draft (Reviewer, reject); Released -> Obsolete (system via ECO, or PLM Manager).
- ECO: Draft -> In Review (Engineer); In Review -> Approved (all required Reviewers); Approved -> Implemented (Change Manager); In Review -> Rejected (Reviewer); Draft/In Review -> Cancelled (Change Manager).
- Rules: at most one Draft revision per item; Obsolete is terminal.

## Permissions
PLM Engineer: create/write own Drafts. PLM Reviewer: read + workflow actions. PLM Change Manager: ECO full. PLM Manager: all + Settings. PLM User: read. Released/Obsolete: read-only for all.

## Indexes
Unique (plm_item, revision); unique (item_revision, bom_revision); index on PLM BOM Line.component_revision (where-used).

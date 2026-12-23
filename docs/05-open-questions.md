# Chatnext PLM — Open Questions for the Owner

Each has a working assumption so the team can proceed; the owner should confirm or override.

| # | Question | Working assumption |
|---|---|---|
| Q1 | Licence for Chatnext PLM (AGPL-compatible or permissive/proprietary)? Decision is pending; nothing may be copied from OdooPLM, Odoo PLM, Cascadia-App. | Clean-room: all text and code original, derived only from public behaviour. License file not added until decided. |
| Q2 | Hosting: Frappe Cloud, self-hosted bench, or both? | Standard bench-installable app; no host-specific code. |
| Q3 | ERPNext/Frappe versions to support? | Frappe/ERPNext v15 (current stable); v16 later. |
| Q4 | Is Python/Frappe app layout the final choice (repo name `chatnext_plm`)? | Yes. |
| Q5 | Revision scheme: letters, numbers, or configurable? | Configurable in PLM Settings, default letters (A, B, C...). |
| Q6 | Is PLM Item the master, or should it extend ERPNext Item directly? | Separate PLM Item, synced to Item on release. |
| Q7 | Must ECO approval support parallel and sequential approvers? | v1: all required roles, any order; sequence via Approval Matrix in v1.1. |
| Q8 | Multi-company: one PLM, several ERPNext companies? | Single default company in v1. |
| Q9 | File storage and size limits, virus scanning, retention? | Frappe File with private files; limits via site config; no scanning. |
| Q10 | Should ERPNext Item/BOM edits ever flow back to PLM? | No (out of scope v1). |
| Q11 | Needed languages/translations? | English only; strings wrapped for translation. |
| Q12 | The citations in `01-functional-spec.md` were written without network access and are unverified. | Owner/reviewer verifies each URL before the spec is treated as final. |
| Q13 | Compliance needs (21 CFR Part 11-style e-signatures, ISO 9001 audit)? | Audit trail via Version and Workflow history; no formal e-signature in v1. |
| Q14 | Who are the pilot users and what is the real data volume? | Hundreds of items, thousands of BOM lines. |

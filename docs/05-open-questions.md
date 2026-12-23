# 05 – Open questions for the owner

Each item has a **working assumption** so the team can proceed; the owner may overturn it.

| # | Question | Working assumption | Impact if changed |
|---|---|---|---|
| Q1 | **Licence** of Chatnext PLM (AGPL decision pending). | Spec phase only; no third-party code copied. Specs written from public behaviour. Owner must choose the licence before any code is written. | Decides whether any AGPL PLM code could ever be reused (we assume no). |
| Q2 | **ERPNext/Frappe version** to target. | v15 stable first; v14 not supported. | Field names, workflow and hooks APIs may differ. |
| Q3 | **Hosting model**: self-hosted bench, Frappe Cloud, or both. | Installs as a plain Frappe app via `bench get-app`, compatible with Frappe Cloud (no system-level dependencies). | Constrains file storage, CAD viewers, background workers. |
| Q4 | **CAD files**: store/preview only, or parse CAD metadata? | Store, version and download only; no CAD parsing in v1. | Large: a CAD connector is a separate product. |
| Q5 | **Part numbering**: PLM-generated sequence vs. reuse ERPNext item_code. | PLM generates a configurable naming series; it becomes the ERPNext item_code. | Affects Item sync and import of existing data. |
| Q6 | **Existing ERPNext data**: adopt existing Items/BOMs into PLM? | Later milestone (M5), one-off "adopt" action. | Needs migration tooling and reconciliation rules. |
| Q7 | **Approval model**: single vs. per-ECO-type workflow, parallel approvers, e-signature. | Configurable approver roles per ECO type; simple sign-off, no legal e-signature in v1. | Regulated industries (e.g. 21 CFR Part 11) need more. |
| Q8 | **Multi-company / multi-site**. | Single company in v1. | Sync and permission design. |
| Q9 | **Variants** (ERPNext template/variant Items). | Out of scope for v1. | Significant mapping work. |
| Q10 | **Languages / localisation**. | English only; strings wrapped for translation. | Minor. |
| Q11 | **Document storage limits and retention** (file size, malware scan, archive). | Frappe File storage with configurable max size; no scan in v1. | Security/compliance. |
| Q12 | **Source citations**: public documentation sites cannot be fetched from this environment. | Citations in doc 01 point to vendor documentation URLs from prior knowledge; reviewers should re-verify them. | Accuracy of cited behaviour. |

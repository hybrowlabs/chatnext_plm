# 05 – Open questions for the owner

Each item has a **working assumption** so the team can proceed; the owner may overturn it.

| # | Question | Working assumption | Impact if changed |
|---|---|---|---|
| Q1 | **Licence** of Chatnext PLM. | Decided: dual licence. AGPL-3.0-or-later, free (LICENSE file, `app_license = "AGPLv3"`), or a custom licence with paid support. All code is original and written from our own specs. | Closed. |
| Q2 | **ERPNext/Frappe version** to target. | Decided: v16 (issue #47); earlier majors not supported. | Field names, workflow and hooks APIs may differ. |
| Q3 | **Hosting model**: self-hosted bench, Frappe Cloud, or both. | Installs as a plain Frappe app via `bench get-app`, compatible with Frappe Cloud (no system-level dependencies). | Constrains file storage, CAD viewers, background workers. |
| Q4 | **CAD files**: store/preview only, or parse CAD metadata? | Decided: store and version, plus a file summary and a browser preview of STL, OBJ, DXF, STEP and GLB (docs/09-cad.md). | The server side of the SolidWorks connector is part of this app (docs/15-solidworks-connector.md); its add-in is a separate product. Other CAD tools can use the extension hooks (docs/13). |
| Q5 | **Part numbering**: PLM-generated sequence vs. reuse ERPNext item_code. | Decided: PLM generates a naming series (PLM Settings, default `PN-.#####`), skipping numbers already used by a part or Item; it becomes the ERPNext item_code. | Affects Item sync and import of existing data. |
| Q6 | **Existing ERPNext data**: adopt existing Items/BOMs into PLM? | Later milestone (M5), one-off "adopt" action. | Needs migration tooling and reconciliation rules. |
| Q7 | **Approval model**: single vs. per-ECO-type workflow, parallel approvers, e-signature. | Configurable approver roles per ECO type; simple sign-off, no legal e-signature in v1. | Regulated industries (e.g. 21 CFR Part 11) need more. |
| Q8 | **Multi-company / multi-site**. | Single company in v1. | Sync and permission design. |
| Q9 | **Variants** (ERPNext template/variant Items). | Basic template/variant sync is in (docs/03 section 3); configurators are out of scope. | Significant mapping work. |
| Q10 | **Languages / localisation**. | English only; strings wrapped for translation. | Minor. |
| Q11 | **Document storage limits and retention** (file size, malware scan, archive). | Frappe File storage with configurable max size; no scan in v1. | Security/compliance. |
| Q12 | **Framework references**: documentation sites cannot be fetched from this environment. | Doc 01 cites public Frappe/ERPNext documentation; reviewers should re-verify the URLs on a networked machine. | Accuracy of cited behaviour. |

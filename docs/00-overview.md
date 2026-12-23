# 00 – Overview

Chatnext PLM is a Frappe app for product lifecycle management that integrates with ERPNext (Item, BOM, Work Order, Stock). This is the specification phase: no product code is written, and nothing is copied from OdooPLM, Odoo PLM, Cascadia-App or any other source (licence decision pending, see 05).

## Problem

ERPNext manages items and BOMs for execution but has no controlled engineering lifecycle: no revision states, no change orders with approvals, no controlled documents. Engineering edits can silently affect production.

## Scope (v1)

- Controlled **item revisions** with lifecycle states (Draft, In Review, Released, Obsolete).
- **Engineering BOMs** (multi-level) with revisions, compare and where-used.
- **Engineering Change Orders (ECO)** with affected items, approval workflow, impact view, and release.
- **Document control**: versioned files linked to items/revisions, check-out/check-in.
- **Release to ERPNext**: released Items and BOMs are created/updated in ERPNext (see 03).

## Users and roles

| Role | Does |
|---|---|
| Engineer | Creates and edits draft revisions, BOMs, documents; raises ECOs. |
| Approver | Reviews ECOs; approves or rejects with a comment. |
| PLM Manager | Configures lifecycle, ECO types, approvers; overrides and retries sync. |
| Production Planner (ERPNext user) | Read-only: sees released revisions and ECO impact on Work Orders and stock. |
| Viewer | Read-only access to released data and documents. |
| PLM Sync (service role) | Technical role used by the release/sync background job. |

## Out of scope for v1

CAD parsing or in-browser CAD viewers; variants/configurators; two-way editing from ERPNext into PLM; multi-company replication; legal e-signatures; subcontracting BOMs; supplier/vendor collaboration portals; project/cost management. Items for later: see 04-roadmap.

## Principles

ERPNext remains the execution system of record; PLM owns engineering state. Released data is immutable; changes go through an ECO. Synthetic data only in repo; no secrets.

## Document map

01 functional spec · 02 data model · 03 ERPNext integration · 04 roadmap · 05 open questions.

# 00 – Overview

Chatnext PLM is a Frappe app for product lifecycle management that integrates with ERPNext (Item, BOM, Work Order, Stock). All specifications and code are original. The app has two licences: AGPL-3.0-or-later (free), or a custom licence with paid support from Hybrowlabs (see the README).

## Problem

ERPNext manages items and BOMs for execution but has no controlled engineering lifecycle: no revision states, no change orders with approvals, no controlled documents. Engineering edits can silently affect production.

## Scope (v1)

- Controlled **item revisions** with lifecycle states (Draft, In Review, Released, Obsolete, Cancelled).
- **Engineering and manufacturing BOMs** (multi-level) with revisions, compare and where-used.
- **Engineering Change Orders (ECO)** with affected items, approval workflow, impact view, and release.
- **Document control**: versioned files linked to items/revisions, check-out/check-in.
- **Release to ERPNext**: released Items and BOMs are created/updated in ERPNext (see 03).
- **CAD files**: summary and in-browser preview of common formats (see 09).
- **Supplier sharing**: a supplier sees the released parts shared with them, downloads their files and confirms receipt.
- **Adoption** of existing ERPNext Items and BOMs, and variants of template parts.

## Users and roles

| Role | Does |
|---|---|
| Engineer | Creates and edits draft revisions, BOMs, documents; raises ECOs. |
| Approver | Reviews ECOs; approves or rejects with a comment. |
| PLM Manager | Releases revisions, BOMs and change orders; reassigns approvals; retries sync. |
| Document Controller | Releases documents and shares released parts with suppliers. |
| Quality Manager | Reviews and decides change orders from the quality side. |
| Administrator (PLM) | Keeps settings, ECO types and roles; watches sync failures. |
| Supplier | External user; sees only the released parts shared with them. |
| Production Planner (ERPNext user) | Read-only: sees released revisions and ECO impact on Work Orders and stock. |
| Viewer | Read-only access to released data and documents. |
| PLM Sync (service role) | Technical role with its own permission rows; the app creates no user for it. |

## Out of scope for v1

Product configurators; two-way editing from ERPNext into PLM; multi-company replication; legal e-signatures; subcontracting BOMs; supplier collaboration beyond the sharing above; project/cost management. Items for later: see 04-roadmap.

## Principles

ERPNext remains the execution system of record; PLM owns engineering state. Released data is immutable; changes go through an ECO. Synthetic data only in repo; no secrets.

## Document map

01 functional spec · 02 data model · 03 ERPNext integration · 04 roadmap · 05 open questions · 06 Frappe mapping · 07 personas · 08 user guide · 09 CAD · 10 supplier home · 11 journeys · 13 extension hooks.

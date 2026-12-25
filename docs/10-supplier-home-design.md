# 10 – Supplier home: detailed design

Status: **proposal**. It goes beyond the supplier page built from `logic/studio_pages.py`; the table at the end says what exists.

One person is designed for: the supplier's contact, an external user who is neither a daily user nor trained on the app. Of the personas this is the one with the most potential users, so it benefits most from its own portal.

## The person and the job

A sales or production coordinator at a machining supplier. They open the portal when a buyer tells them something changed, usually on a phone, often between other work. They need to:

1. see whether anything needs them;
2. get the current drawing or model, and not an old one;
3. confirm they have it.

They do not need, and must not see: drafts, costs, change-order internals, other suppliers.

## Design rules

- What needs the person is at the top. Confirmed parts drop below.
- One thumb: full-width buttons, the confirm button at the bottom of the part screen.
- Say the revision on every button that acts on it ("Confirm I have rev B"), so nobody confirms the wrong one.
- A replaced revision is called out in words, not only by colour.
- Every screen works without any earlier knowledge of the app; no menu.

## Screens

![Home, part, confirmed, empty and error screens](design/supplier-home.png)

Editable source: [design/supplier-home.figcraft](design/supplier-home.figcraft) (open in FigCraft). All names, numbers and dates in it are made up.

| Screen | Contents | Actions |
|---|---|---|
| Home | One table of shared parts, the ones to confirm first, with revision, state and date shared | Open a part |
| Part | Revision notice; 3D model; one row per shared file with type and size | Download, confirm (in the header; at the foot on phones) |
| Confirmed | Success message; "You are up to date" | Open files |
| Empty / error | What will appear here and when; a retry | Try again |

## Flow and states

Buyer shares a released revision → the part appears in the table as "Confirm" → the contact opens it, downloads and confirms → its state becomes "Confirmed".

- Confirming does not require a download first; the contact may already have the file from a colleague.
- While confirming, the button shows progress and cannot be pressed twice. On failure the card stays and the reason is shown.
- When a newer revision is released, the old one leaves the list (only Released revisions are served) and the new one arrives as "Confirm" once the buyer shares it.

## Data

| Shown | Source | Available from `supplier.get_shared_parts` today |
|---|---|---|
| Part, revision, title, released date | PLM Item Revision | yes |
| Confirmed or not | PLM Supplier Share `acknowledged` | yes |
| Confirmed date | PLM Supplier Share `acknowledged_on` | yes (`confirmed_on`) |
| File title and download path | PLM Document (Released and visible to suppliers) | yes |
| File type and size | File | yes (`info`) |
| "Rev B replaces rev A" | the latest earlier revision of the part that this supplier confirmed (its letter only) | yes (`previous_revision`) |

Nothing from the change order is shown. The advice under the revision notice is fixed text.

## Built and not built

| Part of the design | State |
|---|---|
| Cards, download per file, confirm, sign out, empty and error messages | built |
| One table, parts to confirm first, with a state badge | built |
| Part page (`/plm/shared-part/<revision>`): breadcrumbs, Confirm in the header (at the foot on phones), one row per file | built |
| Revision notice (names the revision the supplier had confirmed) and confirmed date | built |
| File type and size on the part screen | built |
| "Try again" button | built |

# 11 – End-to-end journeys

One part, from first design to the supplier's confirmation: who does each step, where, and how the next person finds out. "Told" means the app mails or assigns them; "looks" means they only see it if they open the page or report. Page routes are under `/plm`.

Proposed screens for this journey: [12-custom-ui-mockups.md](12-custom-ui-mockups.md). "Next:" buttons there only move between roles.

## A new part

| Step | Who | Where | How the next person finds out |
|---|---|---|---|
| Create the part revision, documents and BOM | Design engineer | `/plm/engineer`, then the forms | — |
| Check out, upload, check in each document | Design engineer | Document form | — |
| Release the documents | Document controller or PLM manager | Document form | looks |
| Submit the revision for review | Design engineer | Revision form, **Submit for Review** | looks |
| Release the revision; release the BOM | PLM manager | Revision and BOM forms | looks |
| Item and BOM reach ERPNext | system | sync job | the owner is told only if retries give up; the administrator looks at `/plm/admin` |

## A change to a released part

| Step | Who | Where | How the next person finds out |
|---|---|---|---|
| New revision, edit, copy and edit the BOM | Design engineer | Revision form | — |
| Raise the change order and submit it | Design engineer | **Raise Change Order**, ECO form | approvers are told (assignment), reminded daily when late |
| Approve or reject | ECO approver, quality manager | `/plm/approver`, `/plm/quality` | the requester is told, with the reason on rejection |
| Decide what happens to stock | Production planner | `/plm/planner` | looks |
| Release | PLM manager, or automatic for ECO types set so | ECO form | the requester is told; the manager looks |
| Deal with Work Orders still on the old BOM | Production planner | *PLM Superseded BOM Work Orders* report | looks |

## Getting it to the supplier

| Step | Who | Where | How the next person finds out |
|---|---|---|---|
| Mark documents visible to suppliers | Document controller | Document form | — |
| Share the released revision | Document controller or PLM manager | **Share with Supplier** | the supplier is told |
| Download and confirm | Supplier | `/plm/supplier` | looks: the confirmation is on the share record |
| Re-share after a new revision | Document controller or PLM manager | *PLM Outdated Supplier Shares* report | looks, then the supplier is told |

## Looking things up

A read-only stakeholder searches released parts on `/plm/viewer`. The administrator watches sync failures on `/plm/admin` and keeps settings, ECO types and roles.

## Where the journey stalls

Each is a step where work waits until someone happens to look. In order of likely cost:

1. **An approved change order that does not release itself.** The manager is not told; it appears under "Waiting too long" on `/plm/manager` only after five days.
2. **A revision or document waiting for release.** Submit for Review tells nobody.
3. **A new revision of a shared part.** Nobody is prompted to share it again.
4. **A supplier's confirmation.** The buyer is not told, and no home page lists shares still unconfirmed.
5. **A change that hits open Work Orders.** The planner is not told.

# 11 – End-to-end journeys

One part, from first design to the supplier's confirmation: who does each step, where, and how the next person finds out. "Told" means the app mails or assigns them (mail needs an outgoing email account on the site); "looks" means they only see it if they open the page or report. Page routes are under `/plm`.

Proposed screens for this journey: [12-custom-ui-mockups.md](12-custom-ui-mockups.md). "Next:" buttons there only move between roles.

## A new part

| Step | Who | Where | How the next person finds out |
|---|---|---|---|
| Create the part revision, documents and BOM | Design engineer | `/plm/engineer`, then the forms | — |
| Check out, upload, check in each document | Design engineer | Document form | — |
| Release the documents | Document controller or PLM manager | Document form | a daily mail lists the documents checked in the day before; whoever created a document is told when somebody else releases it or makes it obsolete |
| Bring a revised document to the parts that use the old one | Design engineer | New revision, or the Draft's documents | the owner of the part is told when the new document is released |
| Submit the revision for review | Design engineer | Revision form, **Submit for Review** | PLM managers are told; the engineer is told when it is released, returned to Draft or cancelled |
| Release the revision; release the BOM | PLM manager | Revision and BOM forms | whoever created the revision or BOM is told of its release |
| Item and BOM reach ERPNext | system | sync job | the owner (or the PLM Managers, for Administrator's records) is told only if retries give up; the administrator looks at `/plm/admin` |

## A change to a released part

| Step | Who | Where | How the next person finds out |
|---|---|---|---|
| New revision, edit, copy and edit the BOM | Design engineer | Revision form | — |
| Raise a change request, if your process starts with one | Design engineer | Change request form | PLM Managers and PLM Quality Managers are told, and reminded daily when it waits too long |
| Approve or reject the request | PLM manager, quality manager | Change request form | whoever raised it is told; PLM Managers are reminded daily while an approved request has no change order |
| Raise the change order and submit it | Design engineer | **Raise Change Order**, ECO form | approvers are told (assignment), reminded daily when late |
| Approve or reject | ECO approver, quality manager | `/plm/approver`, `/plm/quality` | the requester is told, with the reason on rejection, and also when a manager cancels the change |
| Decide what happens to stock | Production planner | `/plm/planner` | the PLM manager asks from the release page, which assigns every planner, and a daily mail reminds them. Before that, planners look |
| Do the tasks on the change order | Whoever the task names | ECO form | they are told when they get the task, and reminded daily from its due date |
| Release | PLM manager, or automatic for ECO types set so | ECO form | the manager is told when an approved order waits for release or an automatic release fails; the requester is told of the release, and so is whoever raised the change request |
| Deal with Work Orders and Production Plans still on the old BOM | Production planner | *PLM Superseded BOM Work Orders* and *PLM Superseded BOM Production Plans* reports | the planner is told when a release leaves open ones on a replaced BOM |
| Agree with the supplier about open orders for a replaced or obsolete part | Buyer | ERPNext Purchase Order or Subcontracting Order | the person who made the order gets a mail with the orders when the part is released or made obsolete |
| Take a part that became obsolete without a new revision out of the assemblies | Design engineer | BOM form, or a new revision of the assembly | the owner of each BOM that uses the part gets a mail when the part becomes obsolete |

## Getting it to the supplier

| Step | Who | Where | How the next person finds out |
|---|---|---|---|
| Mark documents visible to suppliers | Document controller | Document form | — |
| Share the released revision | Document controller or PLM manager | **Share with Supplier** | the supplier is told |
| Add a file to a part that is already shared | Document controller or PLM manager | **Release** on the document | the supplier is told |
| Download and confirm | Supplier | `/plm/supplier` | whoever shared it is told; the document controller's home lists the shares still unconfirmed |
| Re-share after a new revision | Document controller or PLM manager | *PLM Outdated Supplier Shares* report | document controllers, or else the PLM managers, are told when the revision is released; the supplier is told on sharing |
| Tell the suppliers of a part that became obsolete without a new revision | Document controller | Outside the app | document controllers are told when the part becomes obsolete, with the names of the suppliers |

## Looking things up

A read-only stakeholder searches released parts on `/plm/viewer`. The administrator watches sync failures on `/plm/admin` and keeps settings, ECO types and roles.

## Where the journey stalls

Work waits until someone happens to look at these:

1. **A failing sync.** The owner is told only when the retries are used up, in one message if several records fail in one run; for a record of Administrator or of a disabled account the PLM Managers are told. The same people are told when the daily check finds an ERPNext BOM that differs from PLM.

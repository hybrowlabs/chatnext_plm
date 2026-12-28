# Chatnext PLM user guide

This guide has five sections:

1. [Set up the app](#set-up-the-app), for the person who installs it.
2. [Find your way](#find-your-way), for everyone.
3. [Work by role](#work-by-role): the tasks of each role, step by step.
4. [Rules](#rules): what the app allows, refuses and does by itself.
5. [Reports](#reports) and [ERPNext sync problems](#erpnext-sync-problems).

Labels that you can see on the screen are in **bold**. Two names appear often:

- An **ECO** is a change order. It lists the parts and BOMs that change, and it collects the approvals.
- An **ECR** is a change request. It describes a problem. A change order can answer it.

## Set up the app

You need ERPNext v16 and Frappe 16.60.0 or later. That is the first release found to include
Frappe Studio, so you do not install a separate Studio app.

1. Get the app: `bench get-app https://github.com/hybrowlabs/chatnext_plm`
2. Install it: `bench --site <site> install-app chatnext_plm`
3. Sign in as a System Manager or a PLM Administrator and open `/plm/admin`. Press **Continue setup**. The
   [guided setup](#the-guided-setup) checks the site and creates the change types.
4. Give each user a PLM role. [Work by role](#work-by-role) lists them.
5. Open **PLM Settings** in the desk and check the values in the table.

If an install fails part way, update the app and run step 2 again. Do not run `bench migrate` first:
on a half-installed site it deletes the DocTypes of the app. A new install restores them.

| Setting | What it does |
| --- | --- |
| **Part Number Series** | The pattern for new part numbers. The app skips a number that a part or an ERPNext Item already uses. |
| **Stale Check-out After (days)** | When the reminder for a forgotten check-out starts. 0 turns it off. |
| **Approval Reminder After (days)** | When the reminder for a waiting approval, change request, stock question, or part or BOM in review starts. 0 turns it off. |
| **Sync Released Records to ERPNext** | Sends released parts and BOMs to ERPNext. |
| **Scrap Sync Mode** | *Adjust Qty* adds the scrap to the quantities in ERPNext. A unit that must be a whole number rounds up. |

### The guided setup

The page `/plm/setup` has five steps. Only a PLM Administrator or a System Manager can use it.

1. **Check the site** lists what stops PLM from working, first what you must fix. Correct it, then press
   **Check again**.
2. **Choose a setup** creates the [change types](#choose-the-change-types) and sets the part number series. It
   shows the number that the next part gets. You can change only the series and leave the change types as they are.
3. **Bring in data** offers three ways to start. **See what is added** counts the parts and BOMs that the ERPNext
   Items would become, and creates them in the background after you confirm. To choose Item Groups, use
   **Adopt ERPNext Items** in **PLM Settings** instead. **Load samples** adds the [sample data](#sample-data), and
   **Remove samples** deletes it again. **Start empty** changes nothing.
4. **Invite people** adds the users of PLM and gives each one a role. Enter a name, an email address and a role,
   press **Add a person** for the next one, then press **Invite and continue**. A warning shows which role the team
   still lacks. Someone who already is a user only gets the role. A person who cannot be added stays in the list with
   the reason. Only a System Manager can do this step. Without an outgoing email account the button says
   **Create users and continue**, and nobody gets an invitation. **Open the user list** leads to the place
   where you set their passwords.
5. **Finish** shows what is done and what is not. Without an outgoing email account it repeats the button.

You can skip a step and open it again from the numbered row. The page remembers the step for all administrators.

The administrator's page shows the setup until somebody presses **Finish setup**, or **Dismiss setup** in the "…"
menu. To show it again, clear **Setup Finished or Dismissed** in **PLM Settings**.

**Getting started** on the same page lists what a new site does first, up to the first release in ERPNext. PLM marks
an item as done when the records exist; sample data does not count. The list goes away when everything is done. **Dismiss setup** hides it too;
clear **Getting Started List Dismissed** in **PLM Settings** to bring it back.

A site that already has parts,
changes or documents when you update the app shows neither.

### Choose the change types

Installing or updating the app adds no change types. A setup profile creates them:

| Profile | Change types | Who approves |
| --- | --- | --- |
| Small team | Design Change | PLM Manager |
| Standard | Design Change, Document Only | PLM Approver |
| Regulated | Design Change, Document Only, Quality | PLM Approver and PLM Quality Manager |

Design Change and Quality need an impact analysis. A PLM Manager releases each approved change; none
releases on its own. Nobody can approve their own change, so you need at least two people.

The guided setup applies a profile. You can also do it on the server:

    bench --site <site> execute chatnext_plm.api.profiles.apply_profile --kwargs '{"profile": "standard"}'

A PLM Administrator or a System Manager can also call the method `chatnext_plm.api.profiles.apply_profile` with
`profile` (`small_team`, `standard` or `regulated`) and, if you want your own part numbers, `part_number_series`.

You can apply a profile again, or a different one later. It adds only the types that are missing and never
changes a type you already have. You can also create or edit a **PLM ECO Type** by hand.

### Bring in existing ERPNext Items

A PLM Manager or a PLM Administrator can do this.

1. Open **PLM Settings** and press **Adopt ERPNext Items**.
2. Choose one or more **Item Groups**, or leave the field empty for all Items. **Include the groups below them** is
   on at first.
3. Press **Preview**. It shows how many parts and BOMs the app will create, and how many records it skips for each
   reason. **Download Skipped (CSV)** lists every skipped record and what to correct.
4. Press **Adopt**. One run in the background adopts everything you selected.
5. The page of the run shows its progress. You can leave it, and find it again under **Adoption Runs** in the side bar
   of the desk. When the run is finished, its **Skipped Records (CSV)** lists what it could not adopt.

Only one run works at a time. If a run stops before the end, it keeps what it has adopted: open it and press
**Start Again** to do the rest.

PLM keeps one BOM for each adopted part: the default ERPNext BOM, or else an active one. The preview lists
the other BOMs as skipped. It also skips part numbers that PLM already has.

Template Items come in before their variants, and the variants keep their attribute values. The run skips a variant,
and names its template, when the template is not in PLM and not in the selected groups, or is disabled. It also skips
a variant without a value for each attribute, and templates whose variants differ by manufacturer.

The run also skips a record that breaks a PLM rule, for example a BOM that contains its own part, and shows the
reason. Correct the record in ERPNext. It stays in the preview until then.

### Sample data

A PLM Administrator or a System Manager can fill a site with sample records, to try PLM on. Every
sample number starts with `SAMPLE-`, so your own number series stay as they are. The pages of a sample part,
BOM, document and change show the badge **Sample**.

1. Open **PLM Settings** and choose **Load** in the **Sample Data** menu. The question also tells you if the site
   already has parts of your own.
2. Press **Load sample data**. The Released samples also go to ERPNext, as Items and BOMs. Loading again adds
   only what is missing.
3. To delete them, choose **Remove** in the **Sample Data** menu. It first lists what goes and what stays.
4. Press **Delete sample data**. This cannot be undone.

The removal deletes only records with the **Sample Data** mark, and the ERPNext Items and BOMs that
PLM made from them. Nobody can set or clear that mark by hand. A sample stays if a record of
your own uses it, for example a BOM, a price, stock or an order, or if someone attached a file to it.
It also stays if you put a record of your own in it, for example your part in a sample change or BOM, and so
do the samples in it. The list gives the reason. Remove the cause first, then run the removal again.

PLM sends no daily reminders about sample records. Demo records from version 1.0 (numbers that start
with `PN-`) have no mark, so the removal leaves them alone.

### Try a first change

The guide takes you through one whole change on the sample part SAMPLE-0002: a new revision, the change, its
approval, the release, and the updated Item in ERPNext. Each step is done on its normal page.

1. Load the sample data.
2. Press **Open the guide** on the home page of the engineer or the manager, or **Try a first change** on the
   administrator's home page. The address is `/plm/first-change`. The home pages stop showing it when a change is
   released, when the samples are removed or when an administrator dismisses the setup.
3. Do the step the page shows, then come back. The page says whose turn it is and which role is needed.
   To open the Item at the end you need an ERPNext role that reads Items. Without one, the button opens the part.

If two of you do this, each person sees a button only for their own step.

Do not press **Submit for Review** on the part page here, because the change takes the revision along. If you did, a
PLM Manager returns the revision to Draft on the same page. Then you can raise the change.

If you work alone, press **Turn on practice mode** before you create the revision. The page offers
it only until then. You can then approve your own change. You still need the roles of each step: PLM Engineer,
PLM Approver and PLM Manager.

- Only a PLM Administrator or a System Manager can turn practice mode on. It is off by default.
- It works only if every record in the change is sample data. With one part, BOM or document of your own in it,
  or if a BOM of your own uses the part, somebody else must approve.
- The approval is marked **Practice** in the change's history.
- Press **Turn off** when you have finished. A change approved in practice mode cannot be released after that.

## Find your way

When you sign in, you land on the home page of your role. If you have more than one role, you land on
the home page of the first one in this order: Administrator, Manager, Approver, Document Controller,
Engineer, Planner, Quality Manager, Supplier, Viewer. The side bar shows the pages of all your roles.

- **Library** in the side bar holds the lists that you may read: **Parts** (`/plm/parts`), **BOMs** (in the
  desk), **Changes** (`/plm/changes`) and **Documents** (`/plm/documents`). Suppliers do not have it.
- The number beside a page shows how much waits for you there.
- **Search** opens the Parts page.
- **Notifications** (`/plm/notifications`) lists your messages, newest first. Click a message to open its
  record. **Mark all as read** clears the count.
- **Sign out** is at the foot of the side bar, and in the menu under your name.

On a phone, the pages are tabs at the bottom. Press your initials at the top right for **Notifications** and
**Sign out**.

If a list does not load, press **Try again**.

### The part page

Click a part in any list to open its page (`/plm/part/<name>`).

- The tabs are **BOM**, **Changes**, **Documents** and **Used in**. **Used in** lists the assemblies that
  contain the part.
- **History** lists every revision of the part.
- **Compare BOM** shows the BOM beside the one of the previous revision. If the new revision has a STEP or GLB
  model, the model shows added parts in green and changed parts in amber. Click a line to show its part in
  blue. This works only if the parts in the file are named after the part number, the item revision or the title
  of the BOM line. If no name matches, the page says so.
- A CAD file shows as a 3D model or a drawing. [CAD](09-cad.md) lists the formats.

A PLM Engineer also sees **Next step** on a Draft. It says what the revision waits for, such as a missing BOM or
an approval.

### The change page

Click a change in any list to open its page (`/plm/change/<name>`). It shows the reason, what changes, the
impact, the approvals and the step the change is at.

## Work by role

### PLM Engineer

Your home is **My work** (`/plm/engineer`). It lists your drafts, your change orders, the documents that you
checked out and the changes that were sent back to you.

#### Create a part

1. On **My work**, press **New part** (`/plm/new-part`).
2. Enter a **Title**. Leave the part number empty to get the next one. You cannot use the number of an ERPNext
   Item that PLM does not manage: ask a PLM Manager to adopt the Item, or use another number.
3. Choose the **Unit**. You cannot change the unit after the part has an ERPNext Item.
   Choose the **Item group** too: you can leave it empty in a Draft, but not when you submit the part for review.
4. Press **Create part**. The part page opens on the first revision, which is a Draft.
5. Press **Edit details** to change the text, or to set a **Part class** and its values.

#### Build a BOM

1. On the part page, open the **BOM** tab and press **Edit BOM** (`/plm/bom/<name>`).
2. If a previous revision has a BOM, press **Copy previous BOM** to start from it.
3. Press **Add component**. Enter the quantity and search for the part, then press **Add**.
4. To correct a line, press **Remove**, or press **Edit qty** and then **Save quantity**. The app saves each edit at once.
5. If a component has its own BOM, press **Show all levels** to see the structure for one unit, with scrap.
   It lists whole levels up to 500 rows, and says at which level it stops.

The page also marks what changed since the previous revision, and lists the components that you removed.

You can edit a BOM only while it is a Draft. A copy keeps the old component revisions, so replace any that have
a newer one before release. For scrap, find numbers, reference designators and phantom lines, open the BOM
from **BOMs** in the desk.

#### Add a document

1. On the part page, open the **Documents** tab and press **Add document**.
2. Enter a **Title**, choose the type, and press **Add and upload a file**. The document page opens
   (`/plm/document/<name>`).
3. If it is not checked out to you, press **Check out**.
4. Say what changed, press **Upload file and check in** and choose the file. This creates a version.

To change the file later, open the document from **Documents** and do steps 3 and 4 again. While you hold a
document, nobody else can check in a file, except a PLM Manager for you. **Cancel check-out** gives it back without a new
version.

#### Release a first revision

Press **Raise change** on the part page. The change releases the part and its BOM together.

Without a change order, submit both on the part page:

1. Press **Submit for Review**. If the part has a BOM, a note says that the BOM is still a Draft.
2. Press **Submit BOM for review** in the note.

#### Change a released part

1. Open the released part and press **New revision**. The app gives the next letter and opens the Draft.
2. Change the details, the BOM and the documents.
3. Press **Raise change** (`/plm/new-change/<name>`).
4. Enter a **Title**, a **Change type** and a **Reason**. Add an effective date if the change must wait. A type that nobody
   else can approve yet says so. The change then waits until another user has the named role and one of the roles PLM
   Approver, PLM Quality Manager or PLM Manager.
5. Press **Submit for approval**, or **Save as draft** to finish it later.

The change order replaces the old revision with the new one, and the old BOM with the new BOM. To add more
parts to a draft change, press **Open in desk** on the change page.

#### Correct a rejected change

1. On **My work**, open the change under **Sent back to you**. It shows who rejected it and why.
2. Open the change order in the desk (`/desk/plm-eco`) and choose **Reopen** in its **Actions** menu. It is a Draft again.
3. Correct the revision, the BOM or the documents.
4. On the change page, press **Submit for approval**. All approvals start again.

The timeline of the change order in the desk keeps the earlier decisions and comments.

### PLM Approver

Your home is **To review** (`/plm/approver`). It lists the changes that wait for your decision.

1. Press **All details** on a change (`/plm/review/<name>`). It shows what changes in the BOMs and the
   documents, the impact and the other approvals.
2. Press **Approve**, or press **Reject** and give a reason. The engineer sees the reason.

For a small change, press **Review** in the list and decide there. **Decided** in the side bar
(`/plm/decided`) lists your earlier decisions.

You cannot approve a change that you created or requested.

### PLM Quality Manager

Your home is **To review** (`/plm/quality`). It lists the changes that wait for you, the open quality changes and
the number of released documents. You approve and reject changes in the same way as a
[PLM Approver](#plm-approver).

You also decide change requests:

1. Open **Changes** and click a request under **Change requests** (`/plm/request/<name>`).
2. Press **Approve**, or enter a reason and press **Reject**.

### PLM Manager

Your home is **Today** (`/plm/manager`). It lists the changes to release, the change requests to decide, the
parts and BOMs in review that have no change order, and the changes that wait too long.

#### Release a change

1. On **Today**, press **Check and release**, or click a change under **Ready to release**
   (`/plm/release/<name>`).
2. Read **What will happen** and **Checks**. If something stops the release, the page says what.
3. If nobody decided what to do with the stock, press **Ask planner first**. If the planners who were asked have
   left, you can ask again.
4. Press **Release now** and confirm. If the effective date is later, the confirmation says so.

The page then shows what the release changed, and whether each record reached ERPNext.

#### Release a part or a BOM without a change order

A first revision replaces nothing, so it does not need a change order. The engineer submits it for review, and
you get a mail.

1. Open the part from **Today** and press **Release** on its page.
2. If the part has a BOM in review, press **Release BOM** in the note on the page and confirm. ERPNext gets no
   BOM until you do this.

**Return to Draft** sends the part back to the engineer, who gets a mail. If its BOM is in review too, also press
**Return BOM to Draft**. The engineer cannot edit the BOM until you do this.

You cannot release a part that you created. Another PLM Manager must do it, and the page of the part
says so. This rule does not apply to BOMs.

If parts or BOMs wait in review longer than **Approval Reminder After (days)**, you get one mail a day that lists them.
Records on a change order that is submitted or approved are not listed, because the change releases them.

#### Decide a change request

Open it from **Today**. Press **Approve**, or enter a reason and press **Reject**. To start the change order for
an approved request, open the request in the desk and press **Create Change Order**.

**Return to Draft** sends a request back without a rejection. Its author gets a mail.

#### Keep changes moving

- **Stuck** (`/plm/stuck`) lists the changes and approvals that wait too long. **Give to someone else** moves
  an approval to another person.
- **Schedule** (`/plm/schedule`) shows the changes by date, except the cancelled ones, as a table, a Gantt chart or a calendar.
- **Sync** (`/plm/sync`) lists the records that did not reach ERPNext. Correct the cause and press **Retry**.

### PLM Planner

Your home is **Changes** (`/plm/planner`). It lists the submitted changes that replace a part, with the
stock and the open Work Orders of the old part.

1. Click a change (`/plm/impact/<name>`). It shows where the old part is: the stock and the open Work Orders.
2. For each part, choose **Use as is**, **Rework** or **Scrap**. The choice is saved at once.

If a manager asked you for the decision and it waits longer than **Approval Reminder After (days)**, you get one
mail a day that lists these changes. If no planner can answer, the PLM Managers get it.

- **Work orders** (`/plm/work-orders`) lists the open Work Orders that still use a replaced BOM.
- **Upcoming** (`/plm/upcoming`) lists the open changes that have an effective date, the earliest first.

Both pages can also show a Gantt chart or a calendar.

To see Work Orders, you also need an ERPNext role that can read them, such as Manufacturing User. Without
it, **Orders on a replaced BOM** on your home shows a dash.

### PLM Document Controller

Your home is **Documents** (`/plm/doccontrol`). It lists the documents to release, the suppliers who have an old
revision, and the documents that no part uses.

#### Release a document

1. Click a document under **To release** (`/plm/document-release/<name>`).
2. Press **Open file** and check it. The page also says if suppliers can see the document.
3. Press **Release** and confirm. Nobody can check out a released document.

#### Link a document to a part

1. Click a document under **Not linked to a part**.
2. Choose the part under **Link to a draft part**. Only Draft revisions are listed, because other revisions are
   read-only.
3. Press **Link** and confirm.

#### Share a part with a supplier

1. In the desk, open each document that the supplier needs and tick **Visible to Suppliers**. The supplier sees the
   document after it is Released.
2. Open the **More actions** menu (**…**) and choose **Share a part** (`/plm/share`).
3. Choose the **Released part** and the **Supplier user**. The page lists the files they will receive.
4. Add a note if it helps, share the part and confirm.

The supplier gets a mail with a link. The note is for your team: the supplier cannot see it. **Shares** (`/plm/shares`) lists every
share, and shows if the supplier confirmed it. If a supplier has an old revision, your home page offers to share
the current one.

#### Other tasks

- **Check-outs** (`/plm/checkouts`) lists who holds a document. **Release lock** cancels the check-out of
  another person, and the app mails that person.
- **New document** in the **More actions** menu opens a new document in the desk.
- To change a released document, open it in the desk and press **Revise**.

### PLM Supplier

Your home is **My parts** (`/plm/supplier`). It lists the parts shared with you, and the ones to confirm come
first.

1. Click a part (`/plm/shared-part/<name>`).
2. If the page says that this revision replaces an older one, stop using the older files.
3. Press **Download** beside each file.
4. Press the **Confirm I have rev** button. The person who shared the part gets a mail.

You see only released files of the parts that are shared with you.

### PLM Viewer

Your home is **Search** (`/plm/viewer`). Enter a part number or a title to find a released part, then click it to
open its page. You can read parts, BOMs, changes and documents. You cannot change them.

### PLM Administrator

Your home is **Admin** (`/plm/admin`). It lists the parts and BOMs that did not reach ERPNext, with the reason.

- Correct the cause, then press **Retry**.
- **Open sync log** (`/plm/sync-log`) lists the latest attempts. During the setup it is in the "…" menu.
- **Continue setup** opens the [guided setup](#the-guided-setup) of a new site.

You can also open the pages of the other internal roles. To release a part, a BOM or a change, you need the PLM Manager
role too.

#### Limit a user to some Item Groups

In the desk, you can add a *User Permission* for a user, with *Allow* set to *Item Group*. Know what it covers:

- It hides the parts of the other Item Groups, and their titles, from the lists, pages, searches and reports.
- It does not hide the BOMs, documents and changes of those parts, because these records have no Item Group. The user
  still sees the part's name on them, and can still download its CAD files.
- On a BOM the user may open, a component from another Item Group stays on its line without a title. This
  is the same in the reports that list components.
- It does not end a supplier share. Remove the share instead.

Do not use a User Permission on an Item Group to keep drawings secret.

## Rules

### Parts and revisions

- A part has only one Released revision at a time.
- A part needs an Item Group before it can be reviewed or released, because ERPNext needs one for the Item.
- A part keeps its unit after it has an ERPNext Item. For another unit, create a new part.
- **Submit for Review** mails the PLM Managers. When someone else releases a part or a BOM from its form, the
  person who created it gets a mail. They also get one when someone else returns it to Draft or cancels it.
- A new revision has no BOM. It links the released successor of each document that the old revision used.
- A released part with a mass sets the weight of the ERPNext Item, in Kg. Without a mass, the app leaves the weight as it is.
- *Connections* on the desk form of a revision lists its BOMs and its supplier shares, as far as you may see
  them.

### BOMs

- A revision has one BOM for each BOM type and plant.
- **Copy Previous BOM** on the desk form copies every BOM of the previous revision, and opens the
  Manufacturing one. It skips a type and plant that the Draft already has.
- After you cancel a BOM, a PLM Manager or a PLM Administrator must delete it before you can start over.
- The app refuses these BOMs when you save:
  - a BOM that contains itself at any level.
  - a **Quantity** of zero or less.
  - a negative scrap %.
  - a fraction of a unit that must be a whole number, such as 1.5 Nos.
- A BOM with an ERPNext Item that is disabled or a fixed asset cannot be released, because ERPNext does not accept it.
  Enable the Item, or put another one on the line.
- **Seq** sets the order of the lines in ERPNext. **Find Number** is the number on the drawing. The ERPNext
  BOM shows both, with the reference designator, the phantom mark and the notes.
- Mark a line **Phantom** if the sub-assembly is not made or stocked on its own. ERPNext then plans its components
  and not the sub-assembly. Release the BOM of the sub-assembly before the BOM above it, or in the same change.
  Without it, ERPNext plans the sub-assembly itself. An ERPNext BOM made before this version changes with its next revision.
- Comparisons and levels show quantities for one unit of the part, so a change of the BOM **Quantity** counts.
- **Explode**, **Where Used** and **Compare with Previous** on the desk form of a BOM show its levels, the
  assemblies that use its part, and the differences from the previous revision. **Explode** lists whole levels up to
  5,000 rows, and says at which level it stops.
- When a new revision and its BOM are released, the BOM of the replaced revision becomes Obsolete.
- An obsolete BOM is no longer the default in ERPNext. The app deactivates it there when no open Work Order
  or Subcontracting Order uses it, and checks this every day. A stopped Work Order counts as open, because it can be
  resumed.
- If you retire the BOM of a sub-assembly and do not replace it, for example because you now buy the part, its ERPNext
  BOM stays active while other BOMs or Subcontracting BOMs use it. The PLM BOM shows **Failed** and lists them.
  Release a new BOM for each of those assemblies, in the same change if you can. The new BOMs take the part as
  a bought one.
- **Obsolete** on a part, in the app or on the desk form, asks first, because it cannot be undone. The question
  lists the released assemblies that use the part directly, up to five by name. Assemblies whose BOMs you may not
  read are not listed.
- If you make a part obsolete and do not replace it, the owner of each draft, submitted or released BOM that uses the part
  gets a mail with those BOMs. If the owner cannot open the BOM, the PLM Managers get the mail. You get no mail about
  your own action.
- If you make a part obsolete and do not replace it, the app disables its Item in ERPNext. While the Item has stock,
  open Work Orders, or open purchase, sales or subcontracting orders, it stays enabled and the part shows **Failed**
  with the reason. The app checks every day and disables the Item when they are gone. Receive, deliver or close the
  orders in ERPNext to finish it.
- The Item also stays enabled while active BOMs of other parts use it, and the reason lists them. Release a new BOM
  without the part for each of those assemblies. The app then disables the Item when it deactivates the old BOMs.
- An Item that stays enabled for this reason is not re-ordered. The app sets its reorder levels to 0 once, and a comment
  on the Item names the old levels. If you release a draft revision of the part later, set the levels again
  in ERPNext.
- A Purchase Order or a Material Request to buy an obsolete part shows a warning with the part number. The warning does
  not stop you, because you may need a last order. A Work Order to make an obsolete part shows a warning too.

### Change orders

- A row names one new revision, which must be Draft or In Review. It replaces a Released revision of the same
  part. A part can be on a change order only once.
- A change order needs a type, a reason and the affected parts. You cannot edit them after you submit it. A planner
  can still choose what to do with the stock.
- While a submitted change waits for approval or release, nobody can edit its new revision or the BOM on its row. The
  app releases exactly what the approvers saw. To correct something, ask an approver to reject the change and then
  reopen it. If it is already approved, a PLM Manager cancels it and you raise a new one. An empty **Item Group** can still
  be filled in on the desk form, because the release needs it.
- Until then, nobody can release or cancel that revision or BOM on its own. It is released with the change.
- After you submit, only a PLM Manager or a PLM Administrator can change the **Effective Date**. Once the change is
  released or cancelled, nobody can.
- You can delete a change order only while it is a Draft.
- The app records the impact when you submit, and does not refresh it after that. While the change is a Draft,
  **Refresh Impact** on the desk form reads it again. Some change types need it before release.
- The class, the effectivity (a range of dates, serials or lots) and the tasks are information for the
  approvers. They do not change what the app releases or sends to ERPNext. A range cannot end before it starts. Numbers count as
  numbers, so SN9 comes before SN10.

- A person gets a message when you give them a task. From the **Due Date** they get a daily mail until the task is
  Done or Cancelled, also after the release. If they cannot open change orders, or their account is disabled, the PLM
  Managers get that mail. A task of a rejected or cancelled change sends no mail. An open task does not stop the release.
- To close your task, open the change order on the desk and press **Finish Task**. This works in every state, and also if
  you can only read change orders. A PLM Manager can finish the task of another person.

### Approvals

- Only a decision records an approval. Nobody can type it in.
- An approver holds the role that the row asks for, and is a PLM Approver, a PLM Quality Manager or a PLM Manager. The
  person who created or requested the change cannot approve it.
- If nobody can decide an approval, the app says so when you submit. Give the role to someone.
- A change type can put its approver roles in stages. The app asks a later **Stage** when every earlier one
  has approved.
- A PLM Manager or a PLM Administrator can give an approval to another person, who must be enabled and hold the
  right roles. After that, only this person can decide it.
- An approver gets an assignment and reminders. The days count from the day the app asked that stage.
  If nobody can decide the approval any more, the PLM Managers get the reminder.
- A rejection needs a reason. The person who requested the change gets a mail with the decision. They also
  get one when another person cancels the change.

### Release

- When the last approval arrives, the app mails the PLM Managers.
- A change type with **Auto Release When Approved** releases itself. If it cannot, a comment on the change order
  says why, and the PLM Managers get a mail.
- If such a change has a later **Effective Date**, the app releases it on that date.
- Each day, the PLM Managers get a mail with the other approved changes whose **Effective Date** has arrived. To stop
  it, release or cancel the change, or move the date.
- A release applies the new revisions and BOMs, makes the old ones Obsolete and sends the result to ERPNext.
- If open Work Orders or Production Plans still use a replaced BOM, the planners get a mail with their names. The same
  happens when you replace a part from its form, or make a released part or BOM obsolete.
- If open Purchase Orders or Subcontracting Orders are for a replaced part, the person who made each order gets a mail
  with the orders and the quantity still to receive. The same happens when you replace a part from its form or make it
  obsolete. If that person cannot open the order, the ERPNext Purchase Managers get the mail. The app does not change
  the orders.
- The app does not change a Production Plan. ERPNext refuses to submit a Work Order from a plan line whose BOM is not
  active. Choose the new BOM in the draft Work Order, or cancel the plan and make a new one.
- A Work Order for a replaced revision shows a warning with the newer revision. The warning does not stop the
  save. If the old BOM is not active, ERPNext refuses the Work Order.

### Change requests

1. In the desk, open a new PLM ECR (`/desk/plm-ecr`). Engineers, planners, quality managers and managers can do
   this.
2. Describe the problem and set the severity.
3. Choose **Submit for Review** in the **Actions** menu, or press it on the page of the request.

The PLM Managers and the PLM Quality Managers get a mail. One of them approves the request, or rejects it with a
reason. Nobody approves their own request. The person who raised it gets the answer by mail, and also a mail when
another person cancels the request. The request shows the change order that answers it.

If a request waits longer than **Approval Reminder After (days)**, the same people get a mail every day until someone
decides it. If only its author could decide it, the PLM Managers get a mail that says so.

After the same number of days, the PLM Managers get a daily mail about an approved request that has no change order.
When the change order is released, the person who raised the request gets a mail.

### Documents

- Each check-in creates a version. Nobody can delete or replace the file of a version, move it to another record
  or change its privacy. If a file must stay private, upload it as private.
- The holder of an old check-out gets a daily reminder. If their account is disabled, the PLM Managers get it.
- A PLM Manager can check in for the holder. A PLM Manager or a PLM Document Controller can cancel the check-out, and the
  holder gets a mail.
- The PLM Document Controllers get a daily mail with the documents that were checked in the day before and are not
  released. If nobody has that role, the PLM Managers get it.
- When someone else releases a document or makes it obsolete, the person who created it gets a mail.
- **Revise** opens a Draft with the same title and a new document number. The old document stays Released until you
  choose **Make Obsolete**. Existing revisions of parts keep the old document.
- When the new document is released, the owner of each part revision that still uses an earlier one gets a mail. A new
  revision of a released part links the new document by itself. In a draft, link it yourself. The app sends no mail for a
  part that already has a revision with the new document.
- The app attaches the released documents of a released part to its ERPNext Item, and removes them when they
  become Obsolete. Everyone who can read the Item can open them. The app does not touch files that you attach yourself.
- On the desk form, **Make Obsolete** first names the parts that still use the document. You can continue.
- A Draft document with a checked-in version cannot be deleted. If nobody needs it, a PLM Document Controller or a PLM
  Manager chooses **Make Obsolete**. Nobody may have it checked out then. If **Revise** made the draft, you can revise
  the old document again after that.

### Supplier shares

- PLM Managers, PLM Document Controllers and PLM Administrators can share a Released revision.
- The app shares a revision with each supplier once.
- A supplier sees the revision, and its Released documents that have **Visible to Suppliers** ticked.
- You can share a part before its documents are released. When a document becomes available later, because you release it
  or tick **Visible to Suppliers**, each supplier who has the part gets a mail. A confirmation they already gave stays.
- If you change the revision or the user of a share, the confirmation is cleared.
- To take the access away, delete the share. You find it under *Connections* on the desk form of the
  revision.
- When a new revision of a shared part is released, the PLM Document Controllers get a mail. If nobody has that role, the
  PLM Managers get it. The supplier does not see the part until you share the new revision.
- When a shared part becomes obsolete without a new revision, the PLM Document Controllers get a mail that names its
  suppliers. If nobody has that role, the PLM Managers get it. The suppliers get no mail from the app and no longer see
  the part, so tell them if they must stop using its files.

## Reports

Open the reports in the desk.

| Report | What it lists |
| --- | --- |
| **PLM Where Used** | The assemblies that use a part. There is a row for every path up to an assembly, and at most 5,000 rows. For a bought-in part without a PLM revision, set **ERPNext Item** instead of **Component**. This needs a role that can read Items. |
| **PLM BOM Compare** | The differences between two BOMs. |
| **PLM Open ECOs** | The change orders that are not finished. **Days Waiting** counts from the submission for a change in approval, and from the last update for any other. |
| **PLM Aging Approvals** | One line for each pending approval, with the days since its approver was asked. |
| **PLM ECO History** | The history of the change orders, for an audit. |
| **PLM Superseded BOM Work Orders** | The open Work Orders on an obsolete BOM, or on a BOM of a replaced revision. This needs an ERPNext role that can read Work Orders. |
| **PLM Superseded BOM Production Plans** | The lines of open Production Plans on such a BOM that still have quantity to order. This needs an ERPNext role that can read Production Plans. |
| **PLM Superseded Components** | The released assemblies that use an obsolete component, with the current revision. |
| **PLM Outdated Supplier Shares** | The suppliers who have an earlier revision and not the current one. It leaves out users who are disabled or no longer have the PLM Supplier role. |

## ERPNext sync problems

The app tries a failed sync again every hour, and waits longer after each failure. When it stops, the owner of
the record gets a mail.

1. Find the record on **Sync** (`/plm/sync`) or on **Admin** (`/plm/admin`). It shows the reason. **PLM Sync Log**
   in the desk has every attempt.
2. Correct the cause. If a part was released without an Item Group, a PLM Manager can still fill it in on the
   desk form of the revision. If a BOM line uses a unit that ERPNext cannot convert to the part's stock unit, add
   the conversion to the ERPNext Item, in its UOMs table.
3. Press **Retry**. The desk form of the record has **Retry Sync** for PLM Managers and PLM Administrators.

A daily check compares PLM with ERPNext. It finds these differences:

- for an Item: the name, description, group, unit, disabled mark, revision and state. If the part has a mass, also the
  weight.
- for a BOM: the quantity, unit, active mark, default mark, revision and lines.

The hourly retry corrects an Item. If it cannot, the owner of the record gets a mail. For a BOM, the owner gets a
mail at once.

It also finds BOM lines whose unit had no conversion when the BOM was made, so that ERPNext counts the wrong stock
quantity. To correct one, add the conversion to the ERPNext Item, cancel the ERPNext BOM and retry. ERPNext refuses the
cancel if a submitted Work Order or another BOM uses it. In that case create the part's next revision, press
**Copy previous BOM**, and release both.

When a sub-assembly gets a new BOM, the ERPNext BOMs above it move to the new one, also if those assemblies have no
new revision. Work Orders that are already open keep their materials. The check also finds ERPNext BOMs that still use
a replaced BOM. Retry the sync of the sub-assembly's BOM to move them.

The ERPNext Subcontracting BOM of a part also moves to the new BOM. Subcontracting Orders that already exist keep
their BOM.

PLM does not hold operations, routing, quality inspection or secondary items. A new revision takes them over from the
ERPNext BOM it replaces. If ERPNext refuses some of them, the owner of the BOM gets a message with the reason.

To add or change operations, open the ERPNext BOM and choose Actions, then New Version. Add the operations, leave
Is Default on and submit. PLM then uses the new version, and the BOMs above it move to it. Do not change the lines or
the quantity there. PLM marks a BOM that differs as **Failed**.

A retry cannot change a submitted ERPNext BOM. It compares the two again, and a BOM with a difference stays
**Failed**. Correct the marks in ERPNext and retry. For other differences, cancel the ERPNext BOM and retry, which
creates it again.

ERPNext also refuses the cancel while an active Subcontracting BOM names the BOM. In that case:

1. Turn off Is Active on the Subcontracting BOM.
2. Cancel the ERPNext BOM and retry the sync.
3. Choose the new BOM in the Subcontracting BOM and turn Is Active on again.

If someone turns off the sync in **PLM Settings**, the app does not send what you release during that time. When the
sync is on again, open each of these records in the desk and press **Sync to ERPNext**. The hourly retry also pauses.
When the sync is on again, it continues with the records that are Queued or Failed, and writes the PLM values over
changes to these Items in ERPNext. **Sync to ERPNext** and **Retry** send one record, also while the sync is off.

## Tests

[tests/README.md](../tests/README.md) explains how to run the test suite without a site, and what needs a real
bench.

# SolidWorks connector

The server side of a SolidWorks add-in. The add-in is a separate product and is not in this repository. The records are in
[the data model](02-data-model.md#solidworks-files), and the code is in `chatnext_plm/cad/`.

## Switch it on

The connector is off on every site. A PLM Administrator opens **PLM CAD Settings**, sets **Default Item Group** and
**Default Unit** for new parts, and ticks **Enable the SolidWorks Connector**.

- **On:** the site gets one OAuth Client, `chatnext-plm-cad`. Its id is the same on every site, so nobody types it in. The
  add-in does not use or receive a secret, because a program on a computer cannot keep one. A sign-in uses the browser, a one-time code and a code
  verifier (PKCE), and returns only to three fixed addresses on the same computer.
- **Off:** the client goes, and every add-in that is signed in is signed out. So does removing the app. The methods below
  refuse everybody, also with a browser session or an API key.

Only a PLM Engineer, a PLM Manager or a PLM Administrator can sign in with the add-in.

## Methods

All are in `chatnext_plm.cad.api.connector`. [openapi.json](openapi.json) lists their parameters.

| Method | Does |
|---|---|
| `get_session` | says who is signed in, and gives the settings and the property map. Refuses an add-in that is too old. |
| `get_status` | gives version, state and lock of each local file, and whether a drawing is older than its model. With the last `stamp` it sends no rows when nothing changed. |
| `register_files` | gives new files a part number, a PLM Document and a check-out. All files, or none. |
| `check_out`, `undo_check_out` | work on each file alone, so one refusal does not stop the others. |
| `request_checkin` | asks the person who has a file to check it in, once per person and check-out. |
| `plan_checkin` | says what a check-in would do with each file, what stands in its way, and which properties the file must get. Writes nothing. |
| `commit_checkin` | queues one check-in of files that are already uploaded as private files. |
| `get_checkin` | gives the status, the new versions and the warnings of a check-in, to the person who sent it. |

- **One lock:** the check-out is the one of the PLM Document, so the browser and SolidWorks respect each other. PLM CAD
  Checkout only adds the computer and folder.
- **Refusals:** a refused call has the reason as plain text in `refusal`, and the add-in shows it unchanged.
- **Drawings:** a drawing is linked to the part of its model. When that part is not a Draft, waits on a submitted or approved
  change, or is closed to the user, the drawing is added without the link, and the answer has a warning.
- **Hidden files:** a file whose document a user may not read answers `readable: false`, and nothing else about it.

## Check-in

A check-in is one PLM CAD Check-in record and one background job.

- **All or nothing:** new versions, links and part properties are stored together. After any refusal or error nothing has
  changed, every file is still checked out, and `error` says why.
- **Safe to repeat:** the add-in chooses a request id. The same id again returns the first check-in, also after a lost
  connection.
- **Checked first:** each file must be checked out by the sender, start from the latest version, and arrive undamaged
  (SHA-256). A component that is not in PLM stops the check-in; it is never left out silently.
- **Links** are kept for each version: which version of an assembly or drawing uses which version of another file.
- **Properties** follow the map in PLM CAD Settings. PLM owns the part number and the revision, so a different value in the
  file gives a warning. A property that is empty leaves PLM as it is. A released part is never
  changed. Neither is a part on a submitted change, or one the user may only read: the check-in goes on, with a warning.

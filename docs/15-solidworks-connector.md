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

- **One lock:** the check-out is the one of the PLM Document, so the browser and SolidWorks respect each other. PLM CAD
  Checkout only adds the computer and folder.
- **Refusals:** a refused call has the reason as plain text in `refusal`, and the add-in shows it unchanged.
- **Drawings:** a drawing is linked to the part of its model. When that part is not a Draft, waits on a submitted or approved
  change, or is closed to the user, the drawing is added without the link, and the answer has a warning.
- **Hidden files:** a file whose document a user may not read answers `readable: false`, and nothing else about it.

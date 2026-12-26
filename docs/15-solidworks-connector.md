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
| `revise` | starts the next revision of a Released file, checked out to the caller. |
| `request_checkin` | asks the person who has a file to check it in, once per person and check-out. |
| `plan_checkin` | says what a check-in would do with each file, what stands in its way, and which properties the file must get. Writes nothing. |
| `commit_checkin` | queues one check-in of files that are already uploaded as private files. |
| `get_checkin` | gives the status, the new versions and the warnings of a check-in, to the person who sent it. |
| `create_manufacturing_bom` | copies the Engineering BOM of a part into a Draft Manufacturing BOM, once. ERPNext only builds from a Manufacturing BOM. |
| `search` | finds files by file name, title or part number, 50 at a time. |
| `get_structure` | lists a file and every file it needs, with document, version and SHA-256. |
| `download` | sends the original bytes of one version, and writes the download log. |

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

## The BOM of an assembly

A check-in with `update_bom` writes the Draft BOM of the part that the assembly stands for. PLM CAD Settings says which type;
the default is Engineering.

- **Lines from SolidWorks:** one per component file and configuration, with the instances counted. When the model changes, the
  revision and quantity follow it, and the find number, scrap and notes stay. A component that left the model leaves the BOM.
- **Lines added by hand** are never changed or removed. This includes a copy of a SolidWorks line. If the same component is
  on the BOM both ways, the check-in warns.
- **No line:** a component marked "Exclude from bill of materials".
- **Not Draft, on a submitted change, or not yours to change:** the BOM stays as it is and the check-in warns.
- **Empty model:** PLM refuses a BOM without lines. The old lines then stay, and the check-in warns that they are out of date.
- **Lines that PLM refuses:** if the new lines would put an assembly inside itself, for example, nothing of the check-in is
  stored, and the error says why.

A part cannot be released while one of its SolidWorks files, or a drawing linked to it, is checked out.

## Revise

`revise` works on a file whose PLM Document is Released. In one step it makes the next revision of its part and of its document,
points the PLM CAD File at them, and checks the document out to the caller.

- **Version 1** of the new document is the Released file, with its links. So an assembly that uses the file still opens, and the
  next check-in is based on version 1.
- **Links:** Draft parts that link to the old document link to the new one. Released parts keep the links they were released with.
  A drawing has no part of its own, so only its document is revised.
- **Not linked:** a Draft part on a submitted change, or one the user may not change or see, keeps its old link. `warnings` in
  the answer says so.
- **Safe to repeat:** a second request, or a revision that somebody began in the browser, continues that Draft.
- **Refused:** a file that is not Released, and a part that has a revision In Review.

A document or a part can also be revised in the browser. SolidWorks keeps getting the old revision until the new one is Released.
Then the PLM CAD File points at the new document, and its configurations at the new part, in whichever order the two are released.
If the last version of the new document is not a SolidWorks file of the same type, for example a PDF, the file keeps its old document.

If a Draft document that replaces a Released one is made Obsolete, the PLM CAD File goes back to the Released document. It can then
be revised again. The same holds for a STEP or PDF copy: the next check-in revises the Released copy.

If the Draft part is cancelled, the configurations go back to the Released part. The next Draft part takes them over at once if the
document of the file is still a Draft.

## STEP and PDF copies

A browser cannot show a SolidWorks file. In `derived`, a check-in can bring a STEP copy of a part or assembly and a PDF copy of a
drawing. Each copy has a PLM Document of its own, which the part links to. The comment of each version says which version of the
SolidWorks file it shows.

- A Released copy is revised first, as any document is.
- If somebody has checked out the document of the copy, the check-in stores the rest and warns.
- If the part cannot take the link, because it is on a submitted change or the user may not change it, the check-in warns.
- If a check-in brings no new copy, and PLM has one of an earlier version, it warns.

## Unused uploads

The add-in uploads files before it sends the check-in, and starts each upload name with `chatnext-plm-cad-`. A daily job deletes
private files with that start when they are older than 24 hours, attached to nothing, and used by no version and no waiting
check-in. It touches no other file.

## Open from PLM

`get_structure` lists what the add-in must have before it opens an assembly or a drawing. It downloads only the files whose
SHA-256 differs from its local copy.

- **`latest`:** the newest version of every file.
- **`as_saved`:** the versions that were stored together with one version of the top file. `document` and `version` choose
  that version; without them it is the latest.
- **Two versions of one file:** SolidWorks cannot open both, so the newer one is listed, with a warning.
- **Left out, with a warning:** a component that the user may not read (counted, not named), and one that was never checked in.
- **Unknown components, with a warning:** a check-in from the browser does not say which files an assembly or a drawing uses.
  The answer then has only the file itself, until somebody checks it in from SolidWorks.
- **Not followed:** an external reference. A part made inside an assembly opens without that assembly.
- **Library parts** are listed without a version. They come from the library folder.

`download` follows the rules of the PLM Document. An earlier version also needs write access, as in the browser. If the site
changes files on download, for example with a watermark, the add-in gets a refusal and no file: a changed SolidWorks file
could be damaged. The size limit of the browser viewer does not count here.

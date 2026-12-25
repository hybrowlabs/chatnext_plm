# CAD parsing and viewer

CAD files are checked in to a PLM Document like any other file.

| Format | Parsed | Viewer |
| --- | --- | --- |
| STL (ASCII, binary) | triangles, bounding box | yes, shaded 3D |
| OBJ | faces, lines, object names | yes |
| DXF (ASCII) | LINE, ARC, CIRCLE, LWPOLYLINE, POLYLINE, 3DFACE, units | yes, see below |
| STEP (.stp, .step) | file name, schema, products, assembly quantities | yes, shaded 3D |
| GLB (binary glTF 2) | triangle count, mesh names | yes, shaded 3D |

- On check-in a summary (format, counts, size, units) is stored on the version row
  (`cad_summary`). Part names and assembly structure are only returned by the preview.
- **View CAD** on the document form calls `chatnext_plm.api.cad.get_preview`.
  For 3D files the answer carries the address of `download_model`, which checks
  the same permissions and streams the file in 64 KB chunks.
- PLM Settings **Largest CAD File (MB)** (default 25, at most 50) limits preview
  and download. Uploading a large file also needs the site's own upload limit.
- Each file that leaves the server (a download, including a supplier's, or the
  source of a flat DXF) adds
  a **PLM Document Download Log** row: document, version, user, time, size. No
  role can edit or delete rows. The 3D preview's own geometry (up to 40,000
  triangles, which is all of a small model) is not logged. Downloading the attachment itself from the desk's
  file list goes through Frappe's own file handling and is not logged.
  Read access on the document is required; earlier versions also need write access.
  The same rule holds when the file is opened by its address (private files only).
  The File list follows both rules, so it does not show the names of files a person may not open.
- A file is parsed only if it is attached to the document, was uploaded by the
  person who checked it in, or the caller can read it.
- Limits: the size set in PLM Settings per file and 1,000,000 triangles or lines; the preview samples
  large models.

- The part page (`/plm/part/<revision>`), the BOM comparison, the document release
  screen, the approver's review and the supplier's part open the first linked model by themselves, 3D before DXF
  (`studio/plm/components/CadView.vue`). So opening such a page with an STL, STEP, GLB or
  flat DXF file adds one download log row, because the file leaves the server.
- The buttons Iso, Front, Top and Side move the camera, and two more turn the model by
  45 degrees. Dragging turns it freely. The wheel scrolls the page until the model is clicked.

- The supplier has no read access on PLM Document, so that screen asks
  `api.supplier.get_preview`. It serves only the current file of a Released document
  marked visible to outside parties, on a Released revision shared with the caller, and
  the viewer reads the file through the supplier's own logged `download`.
- The review shows the files of each changed part at its new revision, as far as the
  approver may read the revision and the document.

## 3D models

STL, STEP and GLB are drawn with `three` (MIT) from `public/js/cad_3d.bundle.js`.
STEP solids are tessellated in the browser by `occt-import-js` (LGPL-2.1), run
unmodified in its own web worker from the app's `node_modules`, which `bench`
serves under `/assets/chatnext_plm/`. The browser fetches the file from
`download_model`, which applies the same access checks as the preview. GLB files that link to external files are
rejected. If a renderer fails, STL falls back to the built-in viewer and STEP and
GLB show the summary only. That fallback is on the desk form; the pages show the error.

STL and STEP files have Z up and are turned upright; GLB has Y up. Sharp edges are
drawn as lines up to 150,000 triangle corners. Demo data gives each
assembly with a BOM a small invented bracket (`chatnext_plm/demo/model.py`), its
parts named after the BOM lines.

The BOM comparison colours the parts of a STEP or GLB model by BOM line. A part
belongs to a line when its name in the file, or that of an assembly around it, is
the line's item revision, part number or title, in any case. A copy ending such as
`:2`, `<2>` or `.002` is ignored. A title that two parts in the comparison share is not used.
Nothing else is guessed: if no name matches, the page says so. STL and other
formats without part names cannot be coloured.

## DXF drawings

Flat DXF files are drawn in the browser by the `dxf-render` package (MIT) on
`three` (MIT), so blocks, text, dimensions, hatches, splines and bulged polylines
appear, with pan and zoom. Versions are pinned in `package.json` and `yarn.lock`;
`three` 0.184 and later may drop modules the renderer imports, so upgrade the two
together. The code is loaded only when a drawing is opened
(`public/js/cad_dxf.bundle.js`). DXF files with 3D faces, and any drawing the
renderer fails on, use the built-in viewer instead.

The stored summary still counts only the entities in the table above. The file size
limit applies, but a small file with deeply nested blocks can expand enough to
slow the browser tab.

Not supported: native formats of
proprietary CAD systems, binary DXF, and creating Items or BOMs from a STEP assembly.

Still to verify on a real bench: `yarn install` and `bench build` of both bundles, the STEP worker URL,
asset serving of the viewer, the dialog, File
permissions, and parsing time for large files inside a web request.

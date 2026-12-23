# CAD parsing and viewer

CAD files are checked in to a PLM Document like any other file.

| Format | Parsed | Viewer |
| --- | --- | --- |
| STL (ASCII, binary) | triangles, bounding box | yes |
| OBJ | faces, lines, object names | yes |
| DXF (ASCII) | LINE, ARC, CIRCLE, LWPOLYLINE, POLYLINE, 3DFACE, units | yes, see below |
| STEP (.stp, .step) | file name, schema, products, assembly quantities | no, metadata only |

- On check-in a summary (format, counts, size, units) is stored on the version row
  (`cad_summary`). Part names and assembly structure are only returned by the preview.
- **View CAD** on the document form calls `chatnext_plm.api.cad.get_preview`.
  Read access on the document is required; earlier versions also need write access.
- A file is parsed only if it is attached to the document, was uploaded by the
  person who checked it in, or the caller can read it.
- Limits: 25 MB per file and 1,000,000 triangles or lines; the preview samples
  large models.

## DXF drawings

Flat DXF files are drawn in the browser by the `dxf-render` package (MIT) on
`three` (MIT), so blocks, text, dimensions, hatches, splines and bulged polylines
appear, with pan and zoom. Versions are pinned in `package.json` and `yarn.lock`;
`three` 0.184 and later may drop modules the renderer imports, so upgrade the two
together. The code is loaded only when a drawing is opened
(`public/js/cad_dxf.bundle.js`). DXF files with 3D faces, and any drawing the
renderer fails on, use the built-in viewer instead.

The stored summary still counts only the entities in the table above. The 25 MB
limit applies, but a small file with deeply nested blocks can expand enough to
slow the browser tab.

Not supported: STEP solid rendering (needs a geometry kernel), native formats of
proprietary CAD systems, binary DXF, and creating Items or BOMs from a STEP assembly.

Still to verify on a real bench: `yarn install` and `bench build` of the DXF bundle,
asset serving of the viewer, the dialog, File
permissions, and parsing time for large files inside a web request.

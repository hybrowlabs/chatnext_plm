# CAD parsing and viewer

CAD files are checked in to a PLM Document like any other file.

| Format | Parsed | Viewer |
| --- | --- | --- |
| STL (ASCII, binary) | triangles, bounding box | yes |
| OBJ | faces, lines, object names | yes |
| DXF (ASCII) | LINE, ARC, CIRCLE, LWPOLYLINE, POLYLINE, 3DFACE, units | yes |
| STEP (.stp, .step) | file name, schema, products, assembly quantities | no, metadata only |

- On check-in a summary (format, counts, size, units) is stored on the version row
  (`cad_summary`). Part names and assembly structure are only returned by the preview.
- **View CAD** on the document form calls `chatnext_plm.api.cad.get_preview`.
  Read access on the document is required; earlier versions also need write access.
- A file is parsed only if it is attached to the document, was uploaded by the
  person who checked it in, or the caller can read it.
- Limits: 25 MB per file and 1,000,000 triangles or lines; the preview samples
  large models.

Not supported: STEP solid rendering (needs a geometry kernel), native formats of
proprietary CAD systems, binary DXF, DXF block references, polyline bulges
(drawn straight), and creating Items or BOMs from a STEP assembly.

Still to verify on a real bench: asset serving of the viewer, the dialog, File
permissions, and parsing time for large files inside a web request.

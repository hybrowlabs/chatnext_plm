# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Track which README screenshots still match the UI code.

``docs/images/screens.json`` lists, for each screenshot, the files that draw the screen and
their digest when it was taken. After retaking a screenshot run
``python3 scripts/readme_screens.py docs/images/<name>.png`` to record the new digest.
"""
import hashlib
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "docs" / "images" / "screens.json"
# Everything that changes what a user sees.
UI_PATTERNS = (
    "studio/*/studio_page/*/*.json",
    "studio/**/*.vue",
    "studio/**/*.ts",
    "studio/**/*.js",
    "chatnext_plm/public/js/*.js",
    "chatnext_plm/chatnext_plm/doctype/*/*.js",
    "chatnext_plm/chatnext_plm/report/*/*.js",
    "chatnext_plm/chatnext_plm/workspace/*/*.json",
    "chatnext_plm/chatnext_plm/sidebar/*/*.json",
)
STAMPS = ("modified", "creation")  # rewritten on every rebuild; nothing on screen changes


def ui_files(root=ROOT):
    return sorted(p.relative_to(root).as_posix() for pattern in UI_PATTERNS for p in root.glob(pattern))


def digest(sources, root=ROOT):
    total = hashlib.sha256()
    for name in sorted(sources):
        path = root / name
        data = path.read_bytes()
        if path.suffix == ".json":
            record = json.loads(data)
            if isinstance(record, dict):
                record = {k: v for k, v in record.items() if k not in STAMPS}
            data = json.dumps(record, sort_keys=True).encode()
        total.update(name.encode() + b"\0" + data + b"\0")
    return total.hexdigest()[:16]


def main(images):
    manifest = json.loads(MANIFEST.read_text())
    for image in images:
        entry = manifest["screenshots"][image]
        entry["digest"] = digest(entry["sources"])
    MANIFEST.write_text(json.dumps(manifest, indent=1) + "\n")


if __name__ == "__main__":
    main(sys.argv[1:])

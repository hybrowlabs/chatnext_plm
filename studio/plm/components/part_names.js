// Copyright (c) 2026, Hybrowlabs and contributors
// License: GNU Affero General Public License v3.0 or later. See LICENSE.
// Which BOM line a part of a 3D file belongs to. A part belongs to a line when it carries one of
// the line's names, whatever the case. CAD programs number the copies of a part ("Bolt:2",
// "Bolt <2>", "Bolt.002"), so such an ending is left out. Anything else is no match: "Bolt-2"
// could be another part.

const COPY = /\s*(?:[:#]\d+|\.\d{3}|<\d+>|\(\d+\))$/
const clean = (name) => String(name).trim().toLowerCase()

// marks are BOM lines with their `names`; names are those of a part, its own first.
export function lineOf(marks, names) {
	for (const name of names.map(clean)) {
		const line = marks.find((m) => m.names.some((n) => clean(n) === name))
			|| marks.find((m) => m.names.some((n) => clean(n) === name.replace(COPY, "")))
		if (line) return line
	}
	return null
}

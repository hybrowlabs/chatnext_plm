// Copyright (c) 2026, Hybrowlabs and contributors
// License: GNU Affero General Public License v3.0 or later. See LICENSE.
// Date arithmetic for the Gantt chart. Days are "YYYY-MM-DD", read as UTC so that no time zone
// or clock change moves one.

const DAY = 86400000
const at = (day) => Date.parse(day + "T00:00:00Z")
const text = (ms) => new Date(ms).toISOString().slice(0, 10)

export const dayOf = (value) => String(value || "").slice(0, 10)
export const addDays = (day, count) => text(at(day) + count * DAY)
export const between = (from, to) => Math.round((at(to) - at(from)) / DAY)
export const monday = (day) => addDays(day, -((new Date(at(day)).getUTCDay() + 6) % 7))

// A change runs from submission to the day it lands (`lands_on`); an open one runs to today.
export function span(row, today) {
	const start = dayOf(row.submitted_on) || row.lands_on
	if (!start) return null
	const last = row.lands_on || today
	return last < start ? { start: last, end: start } : { start, end: last }
}

// Whole weeks covering every span and today, with the Monday of each.
export function weeks(spans, today) {
	const from = monday(spans.reduce((low, s) => (s.start < low ? s.start : low), today))
	const to = spans.reduce((high, s) => (s.end > high ? s.end : high), today)
	const count = Math.floor(between(from, to) / 7) + 1
	return Array.from({ length: count }, (_, i) => addDays(from, i * 7))
}

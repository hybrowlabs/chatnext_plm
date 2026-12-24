// Copyright (c) 2026, Hybrowlabs and contributors
// License: GNU Affero General Public License v3.0 or later. See LICENSE.
// Date arithmetic for the Gantt and calendar views. Days are "YYYY-MM-DD", read as UTC so that
// no time zone or clock change moves one.

const DAY = 86400000
const at = (day) => Date.parse(day + "T00:00:00Z")
const text = (ms) => new Date(ms).toISOString().slice(0, 10)

export const dayOf = (value) => String(value || "").slice(0, 10)
export const addDays = (day, count) => text(at(day) + count * DAY)
export const between = (from, to) => Math.round((at(to) - at(from)) / DAY)
export const monday = (day) => addDays(day, -((new Date(at(day)).getUTCDay() + 6) % 7))

export function addMonths(month, count) {
	const [year, number] = month.split("-").map(Number)
	return new Date(Date.UTC(year, number - 1 + count, 1)).toISOString().slice(0, 7)
}

// A change runs from submission to its decision or effective date; an open one runs to today.
export function span(row, today) {
	const decided = row.state === "Rejected" ? row.decided_on : null
	const end = dayOf(decided || row.effective_date || row.released_on || row.decided_on)
	const start = dayOf(row.submitted_on) || end
	if (!start) return null
	const last = end || today
	return last < start ? { start: last, end: start } : { start, end: last }
}

// The day a change was decided or takes effect. An open one without such a date has none.
export const landsOn = (row) => span({ ...row, submitted_on: null }, "")?.end || null

// Whole weeks covering every span and today, with the Monday of each.
export function weeks(spans, today) {
	const from = monday(spans.reduce((low, s) => (s.start < low ? s.start : low), today))
	const to = spans.reduce((high, s) => (s.end > high ? s.end : high), today)
	const count = Math.floor(between(from, to) / 7) + 1
	return Array.from({ length: count }, (_, i) => addDays(from, i * 7))
}

// The Monday-first grid of one month, padded with the neighbouring days.
export function monthDays(month) {
	const first = monday(month + "-01")
	const last = addDays(addMonths(month, 1) + "-01", -1)
	const count = Math.ceil((between(first, last) + 1) / 7) * 7
	return Array.from({ length: count }, (_, i) => addDays(first, i))
}

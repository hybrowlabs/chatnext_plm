<!-- Copyright (c) 2026, Hybrowlabs and contributors -->
<!-- License: GNU Affero General Public License v3.0 or later. See LICENSE. -->
<!-- Changes by their dates, as a table, a Gantt chart or a month calendar. -->
<script setup>
import { computed, ref } from "vue"
import { Badge, Button } from "frappe-ui"
import { addDays, addMonths, between, dayOf, monthDays, span, weeks } from "./dates"

const props = defineProps({ rows: { type: Array, default: () => [] } })

const VIEWS = ["Table", "Gantt", "Calendar"]
const THEMES = { Rejected: "red", Draft: "gray", Submitted: "orange", "In Approval": "orange", Approved: "green", Released: "green" }
const COLOURS = { red: "red", gray: "gray", orange: "amber", green: "green", blue: "blue" }

const now = new Date()
const today = new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10)
const view = ref("Table")
const month = ref(today.slice(0, 7))

const theme = (row) => THEMES[row.state] || "blue"
const tint = (row) => ({
	background: `var(--surface-${COLOURS[theme(row)]}-2)`,
	color: `var(--ink-${COLOURS[theme(row)]}-${theme(row) === "gray" ? 7 : 6})`,
})
const short = (day) =>
	day ? new Date(day + "T00:00:00Z").toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" }) : ""
const open = (row) => window.location.assign("/plm/change/" + encodeURIComponent(row.name))

const dated = computed(() =>
	props.rows.map((row) => ({ row, dates: span(row, today) })).filter((r) => r.dates),
)
const undated = computed(() => props.rows.length - dated.value.length)

const columns = computed(() => weeks(dated.value.map((r) => r.dates), today))
const percent = (days) => (100 * days) / (columns.value.length * 7) + "%"
const bar = ({ dates }) => ({
	left: percent(between(columns.value[0], dates.start)),
	width: percent(between(dates.start, dates.end) + 1),
})
const todayAt = computed(() => percent(between(columns.value[0], today) + 0.5))

const days = computed(() => monthDays(month.value))
const title = computed(() =>
	new Date(month.value + "-01T00:00:00Z").toLocaleDateString("en-GB", { month: "long", year: "numeric", timeZone: "UTC" }),
)
// A change sits on the day it was decided or takes effect.
const byDay = computed(() => {
	const found = {}
	for (const { row, dates } of dated.value) (found[dates.end] ||= []).push(row)
	return found
})
const agenda = computed(() => days.value.filter((d) => d.startsWith(month.value) && byDay.value[d]))
const decided = (row) => short(dayOf(span({ ...row, submitted_on: null }, today)?.end))
</script>

<template>
	<div class="dates">
		<div class="switch">
			<Button v-for="name in VIEWS" :key="name" :variant="view === name ? 'outline' : 'ghost'" :label="name" @click="view = name" />
		</div>
		<p v-if="!rows.length" class="muted">No change order yet</p>

		<template v-else-if="view === 'Table'">
			<div class="table">
				<div class="line head">
					<span>Change</span><span>State</span><span>Raised by</span><span>Submitted</span><span>Decision or effective</span>
				</div>
				<div v-for="row in rows" :key="row.name" class="line">
					<a @click="open(row)">{{ row.title }}</a>
					<span><Badge :theme="theme(row)" :label="row.state" variant="subtle" /></span>
					<span>{{ row.requested_by_name }}</span>
					<span>{{ short(dayOf(row.submitted_on)) }}</span>
					<span>{{ decided(row) }}</span>
				</div>
			</div>
		</template>

		<template v-else-if="view === 'Gantt'">
			<div class="scroll">
				<div class="gantt" :style="{ minWidth: 220 + columns.length * 72 + 'px' }">
					<div class="track head">
						<span class="name">Record</span>
						<div class="scale"><span v-for="week in columns" :key="week">{{ short(week) }}</span></div>
					</div>
					<div v-for="item in dated" :key="item.row.name" class="track">
						<a class="name" @click="open(item.row)">{{ item.row.title }}</a>
						<div class="scale">
							<i class="today" :style="{ left: todayAt }" />
							<span class="bar" :style="{ ...bar(item), ...tint(item.row) }">
								{{ short(item.dates.start) }} to {{ short(item.dates.end) }}
							</span>
						</div>
					</div>
				</div>
			</div>
			<p v-if="undated" class="muted">{{ undated }} without a date are only in the table.</p>
		</template>

		<template v-else>
			<div class="month">
				<strong>{{ title }}</strong>
				<span>
					<Button variant="ghost" label="Previous" @click="month = addMonths(month, -1)" />
					<Button variant="ghost" label="Next" @click="month = addMonths(month, 1)" />
				</span>
			</div>
			<div class="grid">
				<b v-for="(name, i) in ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']" :key="name">{{ name }}</b>
				<div v-for="day in days" :key="day" class="day" :class="{ other: !day.startsWith(month) }">
					<span :class="{ now: day === today }">{{ Number(day.slice(8)) }}</span>
					<template v-for="row in byDay[day] || []" :key="row.name">
						<a class="event" :style="tint(row)" :title="row.title" @click="open(row)">{{ row.title }}</a>
					</template>
				</div>
			</div>
			<div class="agenda">
				<p v-if="!agenda.length" class="muted">Nothing this month.</p>
				<div v-for="day in agenda" :key="day">
					<b>{{ short(day) }}</b>
					<a v-for="row in byDay[day]" :key="row.name" class="event" :style="tint(row)" @click="open(row)">{{ row.title }}</a>
				</div>
			</div>
		</template>
	</div>
</template>

<style scoped>
.dates { display: flex; flex-direction: column; gap: 16px; width: 100%; font-size: 13px; }
.switch { display: flex; gap: 4px; align-self: flex-start; padding: 2px; border-radius: 10px; background: var(--surface-gray-2); }
.muted { color: var(--ink-gray-5); }
a { cursor: pointer; font-weight: 500; }
.line { display: grid; grid-template-columns: 3fr 1fr 1fr 1fr 1.3fr; gap: 8px; align-items: center; padding: 10px 8px; border-bottom: 1px solid var(--outline-gray-1); }
.head { background: var(--surface-gray-2); color: var(--ink-gray-5); }
.scroll { overflow-x: auto; border: 1px solid var(--outline-gray-2); border-radius: 10px; }
.track { display: flex; border-bottom: 1px solid var(--outline-gray-1); }
.name { flex: 0 0 220px; padding: 10px 12px; border-right: 1px solid var(--outline-gray-2); overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.scale { position: relative; flex: 1; display: flex; align-items: center; min-height: 36px; }
.scale > span:not(.bar) { flex: 1; padding-left: 6px; }
.bar { position: absolute; padding: 2px 6px; border-radius: 6px; font-size: 11px; white-space: nowrap; overflow: hidden; }
.today { position: absolute; top: 0; bottom: 0; width: 1px; background: var(--ink-gray-5); }
.month { display: flex; justify-content: space-between; align-items: center; }
.grid { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); border-top: 1px solid var(--outline-gray-2); border-left: 1px solid var(--outline-gray-2); }
.grid > * { border-right: 1px solid var(--outline-gray-2); border-bottom: 1px solid var(--outline-gray-2); padding: 6px; }
.day { display: flex; flex-direction: column; gap: 4px; min-height: 84px; }
.other { background: var(--surface-gray-1); color: var(--ink-gray-4); }
.now { align-self: flex-start; min-width: 20px; border-radius: 10px; text-align: center; background: var(--surface-gray-7); color: var(--ink-white); }
.event { display: block; padding: 2px 6px; border-radius: 6px; font-size: 11px; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.agenda { display: none; flex-direction: column; gap: 12px; }

@media (max-width: 640px) {
	.line { display: flex; flex-wrap: wrap; border: 1px solid var(--outline-gray-2); border-radius: 10px; margin-bottom: 8px; }
	.line > :first-child { flex: 0 0 100%; }
	.line.head { display: none; }
	.scroll .gantt { min-width: 0 !important; }
	.track { flex-direction: column; }
	.track.head { display: none; }
	.name { flex: none; border-right: 0; padding-bottom: 0; white-space: normal; }
	.grid { font-size: 11px; }
	.day { min-height: 40px; }
	.day .event { width: 6px; height: 6px; padding: 0; border-radius: 3px; background: var(--ink-gray-6) !important; color: transparent !important; }
	.agenda { display: flex; }
}
</style>

<!-- Copyright (c) 2026, Hybrowlabs and contributors -->
<!-- License: GNU Affero General Public License v3.0 or later. See LICENSE. -->
<!-- Records as a Gantt chart, one bar a record. frappe-ui has no Gantt component.
     A row has name, title, theme, starts_on and lands_on; route is where a name opens. -->
<script setup>
import { computed, onMounted, ref, watch } from "vue"
import { between, span, weeks } from "./dates"

const props = defineProps({
	rows: { type: Array, default: () => [] },
	route: { type: String, required: true },
})

const COLOURS = ["red", "gray", "amber", "green", "blue"]

const now = new Date()
const today = new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10)

const tint = (row) => {
	const colour = COLOURS.includes(row.theme) ? row.theme : "blue"
	return { background: `var(--surface-${colour}-2)`, color: `var(--ink-${colour}-${colour === "gray" ? 7 : 6})` }
}
const short = (day) =>
	new Date(day + "T00:00:00Z").toLocaleDateString("en-GB", {
		day: "numeric",
		month: "short",
		year: day.slice(0, 4) === today.slice(0, 4) ? undefined : "numeric",
		timeZone: "UTC",
	})
const label = ({ start, end }) => (start === end ? short(start) : `${short(start)} to ${short(end)}`)
const heading = (row) => (row.title?.startsWith(row.name) ? row.title : `${row.name} ${row.title || ""}`)
const open = (row) => window.location.assign(props.route + encodeURIComponent(row.name))

const dated = computed(() =>
	(props.rows || []).map((row) => ({ row, dates: span(row, today) })).filter((r) => r.dates),
)
const undated = computed(() => (props.rows || []).length - dated.value.length)

const columns = computed(() => weeks(dated.value.map((r) => r.dates), today))
const percent = (days) => (100 * days) / (columns.value.length * 7) + "%"
const bar = ({ dates }) => ({
	left: percent(between(columns.value[0], dates.start)),
	width: percent(between(dates.start, dates.end) + 1),
})
const late = ({ dates }) => between(columns.value[0], dates.start) > columns.value.length * 3.5
const todayAt = computed(() => percent(between(columns.value[0], today) + 0.5))

// A long chart opens on today, not on its first week.
const scroller = ref()
function showToday() {
	const line = scroller.value?.querySelector(".today")
	if (!line) return
	const names = scroller.value.querySelector(".name").offsetWidth
	const room = scroller.value.clientWidth - names
	scroller.value.scrollLeft = line.offsetLeft - room / 2
}
onMounted(showToday)
watch(columns, showToday, { flush: "post" })
</script>

<template>
	<div class="chart">
		<div ref="scroller" class="scroll">
			<div class="gantt" :style="{ minWidth: 248 + columns.length * 72 + 'px' }">
				<div class="track head">
					<span class="name">Record</span>
					<div class="scale"><span v-for="week in columns" :key="week">{{ short(week) }}</span></div>
				</div>
				<div v-for="item in dated" :key="item.row.name" class="track">
					<a class="name" :title="heading(item.row)" @click="open(item.row)">{{ heading(item.row) }}</a>
					<div class="scale">
						<i class="today" :style="{ left: todayAt }" />
						<span class="bar" :class="{ late: late(item) }" :style="{ ...bar(item), ...tint(item.row) }">
							{{ label(item.dates) }}
						</span>
					</div>
				</div>
			</div>
		</div>
		<p v-if="undated" class="muted">{{ undated }} without a date {{ undated === 1 ? "is" : "are" }} only in the table.</p>
	</div>
</template>

<style scoped>
.chart { display: flex; flex-direction: column; gap: 12px; width: 100%; font-size: 13px; }
a { cursor: pointer; font-weight: 500; }
.head { background: var(--surface-gray-2); color: var(--ink-gray-5); }
.muted { color: var(--ink-gray-5); }
.scroll { overflow-x: auto; border: 1px solid var(--outline-gray-2); border-radius: 10px; }
.track { display: flex; border-bottom: 1px solid var(--outline-gray-1); }
.name { flex: 0 0 248px; padding: 10px 12px; border-right: 1px solid var(--outline-gray-2); overflow: hidden; white-space: nowrap; text-overflow: ellipsis;
	position: sticky; left: 0; z-index: 1; background: var(--surface-base); }
.head .name { background: inherit; }
.scale { position: relative; flex: 1; display: flex; align-items: center; min-height: 36px; }
.scale > span:not(.bar) { flex: 1; padding-left: 6px; }
/* A short bar keeps its length; its dates run past it, away from the edge of the chart. */
.bar { position: absolute; display: flex; padding: 2px 6px; border-radius: 6px; font-size: 11px; white-space: nowrap; }
.bar.late { justify-content: flex-end; }
.today { position: absolute; top: 0; bottom: 0; width: 1px; background: var(--ink-gray-5); }

@media (max-width: 640px) {
	.scroll .gantt { min-width: 0 !important; }
	.track { flex-direction: column; }
	.track.head { display: none; }
	.scale { margin-right: 16px; }
	.name { flex: none; border-right: 0; padding-bottom: 0; white-space: normal; }
}
</style>

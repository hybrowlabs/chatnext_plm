<!-- Copyright (c) 2026, Hybrowlabs and contributors -->
<!-- License: GNU Affero General Public License v3.0 or later. See LICENSE. -->
<!-- The model of a part, open on the page and drawn by the desk form's viewers. -->
<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue"
import { Button, ErrorMessage, LoadingText, Select, TabButtons, call } from "frappe-ui"
import { lineOf } from "./part_names.js"

const CAD = /\.(stl|obj|dxf|stp|step|glb)$/i
const DRAWING = /\.dxf$/i
const VIEWS = ["Iso", "Front", "Top", "Side"]
const CHANGES = "Changes"
const COLORS = { Added: "#4cb782", Changed: "#eda12f", Selected: "#2b7fff" }
// Every other part, as the file's own colours could pass for one of these.
const PLAIN = "#b4bcc4"

const props = defineProps({
	documents: { type: Array, default: () => [] },
	// The method that checks access and returns the preview.
	preview: { type: String, default: "chatnext_plm.api.cad.get_preview" },
	// BOM lines to find in the model: component, status, names (what a part may be called in
	// the file) and groups (the document groups the line is in).
	lines: { type: Array, default: () => [] },
	// The component to light up.
	selected: { type: String, default: "" },
})

const models = computed(() => props.documents.filter((d) => CAD.test(d.file || "")))
// Documents may carry a group, a revision for instance: then one group shows at a time.
const groups = computed(() => [...new Set(models.value.map((d) => d.group).filter(Boolean))])
// The last group is the newest revision. The changes are shown on it, and open first.
const newest = computed(() => groups.value.at(-1) || "")
const offered = computed(() => [...groups.value, ...(props.lines.length ? [CHANGES] : [])])
const tabs = computed(() => offered.value.map((g) => ({ label: g, value: g })))
const picked = ref("")
const first = computed(() => (props.lines.length && groups.value.length > 1 ? CHANGES : newest.value))
const tab = computed(() => (offered.value.includes(picked.value) ? picked.value : first.value))
const changes = computed(() => tab.value === CHANGES)
const group = computed(() => (changes.value ? newest.value : tab.value))
const line = computed(() => props.lines.find((l) => l.component === props.selected))
const files = computed(() => {
	const found = models.value.filter((d) => (d.group || "") === group.value)
	return [...found.filter((d) => !DRAWING.test(d.file)), ...found.filter((d) => DRAWING.test(d.file))]
})
const choices = computed(() => files.value.map((d) => ({ label: d.title || d.name, value: d.name })))
const open = ref(null)
const shown = computed(() => files.value.find((d) => d.name === open.value))
const fileName = computed(() => (shown.value?.file || "").split("/").pop())
// The named view the camera stands in, or "" after it was turned. Drawings have none.
const view = ref("")
const turns = ref(false)
const busy = ref(false)
const error = ref("")
const stage = ref(null)
let release = null
// A slower, earlier file must not draw over the one asked for last.
let latest = 0

function close() {
	latest += 1
	release?.()
	release = null
	stage.value?.replaceChildren()
	open.value = null
	busy.value = false
	error.value = ""
	turns.value = false
	note.value = ""
}

function look(name) {
	view.value = name
	release.look(name.toLowerCase())
}

function turn(degrees) {
	view.value = ""
	release.turn(degrees)
}

// Colours the picked line's parts, and in Changes what was added or changed. The note says
// why nothing is coloured, so that a file without the names does not look like "no change".
const note = ref("")
function paint() {
	note.value = ""
	if (!release || (!line.value && !changes.value)) return release?.paint?.(() => null)
	if (!release.paint) return (note.value = "Parts cannot be coloured in this kind of file.")
	const here = props.lines.filter((l) => l.groups.includes(group.value))
	let known = false
	let lit = false
	release.paint((names) => {
		const found = lineOf(here, names)
		known ||= Boolean(found)
		if (found && found === line.value) {
			lit = true
			return COLORS.Selected
		}
		return (changes.value && COLORS[found?.status]) || PLAIN
	})
	if (!known || (!lit && !changes.value)) release.paint(() => null)
	if (!known) note.value = "No part in this file is named after a BOM line, so none can be coloured."
	else if (line.value && !here.includes(line.value)) note.value = `${line.value.component} is not in ${group.value}.`
	else if (line.value && !lit) note.value = `No part in this file is named ${line.value.names.join(" or ")}.`
}

async function draw(container, { geometry, drawing, model, summary }) {
	if (drawing) {
		await import("../../../chatnext_plm/public/js/cad_dxf.bundle.js")
		return window.chatnext_plm_dxf.mount(container, drawing)
	}
	if (model) {
		await import("../../../chatnext_plm/public/js/cad_3d.bundle.js")
		return window.chatnext_plm_3d.mount(container, summary.format, model, { in_page: true })
	}
	// The desk loads this file as a plain script; a bundler takes its CommonJS export instead.
	const module = await import("../../../chatnext_plm/public/js/cad_viewer.js")
	const canvas = document.createElement("canvas")
	canvas.width = container.clientWidth
	canvas.height = container.clientHeight
	canvas.style.touchAction = "none"
	container.appendChild(canvas)
	;(window.chatnext_plm_cad || module.default).mount(canvas, geometry)
	return () => canvas.remove()
}

async function show(name) {
	close()
	if (!name) return
	const mine = latest
	// The next file opens in the same view, so that two revisions can be told apart.
	const standing = view.value || "Iso"
	open.value = name
	busy.value = true
	try {
		const preview = await call(props.preview, { document: name })
		await nextTick()
		if (mine !== latest) return
		const done = await draw(stage.value, preview)
		if (mine !== latest) return done?.()
		release = done
		turns.value = Boolean(done?.look)
		if (turns.value) look(standing)
		paint()
	} catch (e) {
		if (mine !== latest) return
		// The raised error is the last message; any before it are notices, and they carry HTML.
		const message = e.messages?.filter(Boolean).at(-1) || e.message || "The model could not be shown."
		error.value = message.replace(/<[^>]*>/g, "")
	} finally {
		if (mine === latest) busy.value = false
	}
}

watch(() => files.value.map((d) => d.name + d.file).join(), () => show(files.value[0]?.name), { immediate: true })
// A line that is in one revision only is shown on that one's model.
watch(line, (now) => {
	if (!now || now.groups.includes(group.value)) return
	picked.value = now.groups.includes(newest.value) ? "" : now.groups.find((g) => groups.value.includes(g)) || picked.value
})
watch([line, tab], paint)
onBeforeUnmount(close)
</script>

<template>
	<div v-if="files.length" class="viewer">
		<div class="bar">
			<div v-if="groups.length" class="switch">
				<TabButtons fluid :options="tabs" :modelValue="tab" @update:modelValue="picked = $event" />
			</div>
			<template v-if="turns">
				<Button
					v-for="name in VIEWS"
					:key="name"
					:label="name"
					:variant="view === name ? 'solid' : 'subtle'"
					@click="look(name)"
				/>
				<Button icon="lucide-rotate-ccw" label="Turn left" tooltip="Turn left" @click="turn(-45)" />
				<Button icon="lucide-rotate-cw" label="Turn right" tooltip="Turn right" @click="turn(45)" />
			</template>
			<div v-if="files.length > 1" class="files">
				<Select aria-label="File shown" :options="choices" :modelValue="open" @update:modelValue="show" />
			</div>
			<span v-else class="file" :title="fileName">{{ fileName }}</span>
		</div>
		<LoadingText v-if="busy" class="note" text="Loading the model…" />
		<div v-if="error" class="note"><ErrorMessage :message="error" /></div>
		<div v-show="!error" ref="stage" class="stage" @pointerdown="view = ''"></div>
		<div v-if="!busy && !error && (note || changes || line)" class="legend">
			<span v-if="note">{{ note }}</span>
			<template v-else>
				<template v-if="changes">
					<span><i :style="{ background: COLORS.Added }"></i>Added</span>
					<span><i :style="{ background: COLORS.Changed }"></i>Changed</span>
				</template>
				<span v-if="line"><i :style="{ background: COLORS.Selected }"></i>{{ line.title || line.component }}</span>
				<span v-if="changes && groups.length > 1">Removed parts show in {{ groups[0] }}</span>
			</template>
		</div>
	</div>
</template>

<style scoped>
.viewer { position: relative; width: 100%; overflow: hidden; border: 1px solid var(--outline-gray-1); border-radius: 12px; }
.bar { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; min-height: 41px; padding: 6px; border-bottom: 1px solid var(--outline-gray-1); }
/* Its buttons share the width equally, so it has to be three times the longest. */
.switch { min-width: 260px; }
.file { margin-left: auto; padding: 0 6px; overflow: hidden; color: var(--ink-gray-5); font-size: 13px; text-overflow: ellipsis; white-space: nowrap; }
.files { margin-left: auto; }
.note { padding: 12px; }
.legend { display: flex; flex-wrap: wrap; gap: 4px 14px; padding: 8px 12px; border-top: 1px solid var(--outline-gray-1); color: var(--ink-gray-6); font-size: 13px; }
.legend i { display: inline-block; width: 10px; height: 10px; margin-right: 6px; border-radius: 3px; }
.stage { width: 100%; height: min(320px, 50vh); overflow: hidden; background: var(--surface-gray-1); }

@media (max-width: 640px) {
	.file { display: none; }
	.switch { flex: 0 0 100%; }
}
</style>

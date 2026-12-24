<!-- Copyright (c) 2026, Hybrowlabs and contributors -->
<!-- License: GNU Affero General Public License v3.0 or later. See LICENSE. -->
<!-- Models and drawings of a part, opened in place with the desk form's viewers. -->
<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue"
import { Button, call } from "frappe-ui"

const CAD = /\.(stl|obj|dxf|stp|step|glb)$/i

const props = defineProps({ documents: { type: Array, default: () => [] } })

const files = computed(() => props.documents.filter((d) => CAD.test(d.file || "")))
const open = ref(null)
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
}

async function draw(container, { geometry, drawing, model, summary }) {
	if (drawing) {
		await import("../../../chatnext_plm/public/js/cad_dxf.bundle.js")
		return window.chatnext_plm_dxf.mount(container, drawing)
	}
	if (model) {
		await import("../../../chatnext_plm/public/js/cad_3d.bundle.js")
		return window.chatnext_plm_3d.mount(container, summary.format, model)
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

async function view(doc) {
	close()
	const mine = latest
	open.value = doc.name
	busy.value = true
	try {
		const preview = await call("chatnext_plm.api.cad.get_preview", { document: doc.name })
		await nextTick()
		if (mine !== latest) return
		const done = await draw(stage.value, preview)
		if (mine !== latest) return done?.()
		release = done
	} catch (e) {
		if (mine !== latest) return
		// The raised error is the last message; any before it are notices, and they carry HTML.
		const message = e.messages?.filter(Boolean).at(-1) || e.message || "The model could not be shown."
		error.value = message.replace(/<[^>]*>/g, "")
	} finally {
		if (mine === latest) busy.value = false
	}
}

watch(() => files.value.map((d) => d.name).join(), close)
onBeforeUnmount(close)
</script>

<template>
	<div v-if="files.length" style="display: flex; flex-direction: column; gap: 8px; width: 100%">
		<div style="display: flex; flex-wrap: wrap; gap: 8px">
			<Button
				v-for="doc in files"
				:key="doc.name"
				:label="'View ' + doc.title"
				:variant="open === doc.name ? 'solid' : 'outline'"
				iconLeft="lucide-box"
				@click="view(doc)"
			/>
			<Button v-if="open" label="Close view" variant="ghost" @click="close" />
		</div>
		<p v-if="busy" style="color: var(--ink-gray-5)">Loading the model…</p>
		<p v-if="error" style="color: var(--ink-red-5)">{{ error }}</p>
		<div
			v-show="open && !error"
			ref="stage"
			style="width: 100%; height: min(460px, 60vh); overflow: hidden; border-radius: 12px;
				border: 1px solid var(--outline-gray-1); background: #fff"
		></div>
	</div>
</template>

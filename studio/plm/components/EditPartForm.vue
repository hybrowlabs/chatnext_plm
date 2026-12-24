<!-- Copyright (c) 2026, Hybrowlabs and contributors -->
<!-- License: GNU Affero General Public License v3.0 or later. See LICENSE. -->
<!-- The details of a Draft part, filled in with what it has now. -->
<script setup>
import { onMounted, reactive, ref } from "vue"
import { Button, FormControl, call } from "frappe-ui"

const props = defineProps({ part: { type: String, required: true } })

const form = reactive({ title: "", stock_uom: "", item_group: "", description: "" })
const units = ref([])
const groups = ref([])
const ready = ref(false)
const busy = ref(false)
const error = ref("")
// The stored text is rich text; a save leaves it alone unless the plain text was edited.
let loaded = ""

function show(e) {
	const message = e.messages?.filter(Boolean).at(-1) || e.message || "That did not work."
	error.value = message.replace(/<[^>]*>/g, "")
}

onMounted(async () => {
	try {
		const [found, options] = await Promise.all([
			call("chatnext_plm.api.engineer.get_part", { name: props.part }),
			call("chatnext_plm.api.engineer.get_new_part_options"),
		])
		loaded = found.part.description_text || ""
		form.title = found.part.title || ""
		form.stock_uom = found.part.stock_uom || ""
		form.item_group = found.part.item_group || ""
		form.description = loaded
		units.value = options.units
		// An empty string is dropped from a select, and a chosen group could not be cleared.
		groups.value = [{ label: "None", value: "" }, ...options.item_groups]
		ready.value = true
	} catch (e) {
		show(e)
	}
})

async function save() {
	busy.value = true
	error.value = ""
	const values = { title: form.title, stock_uom: form.stock_uom, item_group: form.item_group }
	if (form.description !== loaded) values.description = form.description
	try {
		await call("chatnext_plm.api.engineer.save_part", { values, name: props.part })
		window.location.assign("/plm/part/" + encodeURIComponent(props.part))
	} catch (e) {
		show(e)
		busy.value = false
	}
}
</script>

<template>
	<div style="display: flex; flex-direction: column; gap: 12px; width: 100%">
		<p v-if="error" style="color: var(--ink-red-5)">{{ error }}</p>
		<template v-if="ready">
			<FormControl v-model="form.title" label="Title" size="lg" />
			<FormControl v-model="form.stock_uom" type="select" label="Unit" :options="units" />
			<FormControl v-model="form.item_group" type="select" label="Item group" :options="groups" />
			<FormControl v-model="form.description" type="textarea" label="Description" />
			<div><Button variant="solid" label="Save" :loading="busy" @click="save" /></div>
		</template>
		<p v-else-if="!error" style="color: var(--ink-gray-5)">Loading…</p>
	</div>
</template>

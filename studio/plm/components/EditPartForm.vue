<!-- Copyright (c) 2026, Hybrowlabs and contributors -->
<!-- License: GNU Affero General Public License v3.0 or later. See LICENSE. -->
<!-- The details of a Draft part, filled in with what it has now. -->
<script setup>
import { onMounted, reactive, ref, watch } from "vue"
import { Button, ErrorMessage, FormControl, LoadingText, call } from "frappe-ui"

const props = defineProps({ part: { type: String, required: true } })

const form = reactive({ title: "", stock_uom: "", item_group: "", description: "", part_class: "" })
const units = ref([])
const classes = ref([])
const attributes = ref([])
const values_of_class = reactive({})
const schemaReady = ref(true)
const groups = ref([])
const ready = ref(false)
const busy = ref(false)
const error = ref("")
// The stored text is rich text; a save leaves it alone unless the plain text was edited.
let loaded = ""
// Sent back on save, which is refused if someone else saved the part meanwhile.
let modified = ""
let stored = { part_class: "", values: {} }
// A slower answer for an earlier class must not replace the fields of the chosen one.
let latest = 0

function show(e) {
	const message = e.messages?.filter(Boolean).at(-1) || e.message || "That did not work."
	error.value = message.replace(/<[^>]*>/g, "")
}

async function loadAttributes(partClass) {
	const mine = ++latest
	attributes.value = []
	schemaReady.value = !partClass
	if (!partClass) return
	try {
		const found = await call("chatnext_plm.api.engineer.get_class_attributes", { part_class: partClass })
		if (mine !== latest) return
		for (const row of found) {
			const value = stored.values[row.attribute_name]
			values_of_class[row.attribute_name] = row.attribute_type === "Check" ? Boolean(value) : String(value ?? "")
		}
		attributes.value = found
		schemaReady.value = true
	} catch (e) {
		if (mine === latest) show(e)
	}
}

watch(() => form.part_class, loadAttributes)

// Only what the chosen class has: the server refuses a value of any other attribute.
function classValues() {
	const given = {}
	for (const row of attributes.value) {
		const name = row.attribute_name
		const value = values_of_class[name]
		if (row.attribute_type === "Check") given[name] = value ? 1 : 0
		else if (value !== "" && value != null) {
			given[name] = ["Int", "Float"].includes(row.attribute_type) ? Number(value) : value
		}
	}
	return given
}

function choices(row) {
	const lines = (row.options || "").split("\n").map((line) => line.trim()).filter(Boolean)
	return [{ label: "Not set", value: "" }, ...lines]
}

function labelOf(row) {
	const unit = row.uom ? ` (${row.uom})` : ""
	return row.attribute_name + unit + (row.reqd ? " · needed to release" : "")
}

onMounted(async () => {
	try {
		const [found, options] = await Promise.all([
			call("chatnext_plm.api.engineer.get_part", { name: props.part }),
			call("chatnext_plm.api.engineer.get_new_part_options"),
		])
		modified = found.part.modified
		loaded = found.part.description_text || ""
		form.title = found.part.title || ""
		form.stock_uom = found.part.stock_uom || ""
		form.item_group = found.part.item_group || ""
		form.description = loaded
		const given = found.part.class_attributes
		stored = {
			part_class: found.part.part_class || "",
			values: (typeof given === "string" ? JSON.parse(given || "{}") : given) || {},
		}
		form.part_class = stored.part_class
		classes.value = [{ label: "None", value: "" }, ...options.classes]
		units.value = options.units
		// An empty string is dropped from a select, and a chosen group could not be cleared.
		groups.value = [{ label: "None", value: "" }, ...options.item_groups]
		ready.value = true
	} catch (e) {
		show(e)
	}
})

const leave = () => window.location.assign("/plm/part/" + encodeURIComponent(props.part))

async function save() {
	busy.value = true
	error.value = ""
	const values = { title: form.title, stock_uom: form.stock_uom, item_group: form.item_group }
	if (form.description !== loaded) values.description = form.description
	if (form.part_class || stored.part_class) {
		values.part_class = form.part_class
		values.class_attributes = form.part_class ? JSON.stringify(classValues()) : ""
	}
	try {
		await call("chatnext_plm.api.engineer.save_part", { values, name: props.part, modified })
		leave()
	} catch (e) {
		show(e)
		busy.value = false
	}
}
</script>

<template>
	<div style="display: flex; flex-direction: column; gap: 16px; width: 100%; max-width: 576px; margin: 0 auto">
		<template v-if="ready">
			<FormControl v-model="form.title" label="Title" size="lg" />
			<FormControl v-model="form.stock_uom" type="select" label="Unit" :options="units" />
			<FormControl v-model="form.item_group" type="select" label="Item group" :options="groups" />
			<FormControl v-model="form.description" type="textarea" label="Description" />
			<FormControl v-model="form.part_class" type="select" label="Part class" :options="classes" />
			<template v-for="row in attributes" :key="row.attribute_name">
				<FormControl
					v-if="row.attribute_type === 'Check'"
					v-model="values_of_class[row.attribute_name]"
					type="checkbox"
					:label="labelOf(row)"
				/>
				<FormControl
					v-else-if="row.attribute_type === 'Select'"
					v-model="values_of_class[row.attribute_name]"
					type="select"
					:label="labelOf(row)"
					:options="choices(row)"
				/>
				<FormControl
					v-else
					v-model="values_of_class[row.attribute_name]"
					:type="['Int', 'Float'].includes(row.attribute_type) ? 'number' : 'text'"
					:label="labelOf(row)"
				/>
			</template>
		</template>
		<LoadingText v-else-if="!error" />
		<ErrorMessage :message="error" />
		<div v-if="ready" style="display: flex; justify-content: flex-end; gap: 8px">
			<Button variant="ghost" label="Cancel" @click="leave" />
			<Button variant="solid" label="Save" :loading="busy" :disabled="!schemaReady" @click="save" />
		</div>
	</div>
</template>

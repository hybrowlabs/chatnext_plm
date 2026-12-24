<!-- Copyright (c) 2026, Hybrowlabs and contributors -->
<!-- License: GNU Affero General Public License v3.0 or later. See LICENSE. -->
<!-- Uploads the new file of a checked-out document and checks it in. -->
<script setup>
import { ref } from "vue"
import { Button, FileUploader, TextInput, call } from "frappe-ui"

const props = defineProps({ document: { type: String, required: true } })

const uploadArgs = { private: true, doctype: "PLM Document", docname: props.document }
const comment = ref("")
const busy = ref(false)
const error = ref("")

async function checkIn(file) {
	busy.value = true
	error.value = ""
	try {
		await call("chatnext_plm.api.engineer.check_in", {
			name: props.document,
			file_url: file.file_url,
			comment: comment.value,
		})
		// The page's own data is out of reach from here.
		window.location.reload()
	} catch (e) {
		const message = e.messages?.filter(Boolean).at(-1) || e.message || "The check-in failed."
		error.value = message.replace(/<[^>]*>/g, "")
		busy.value = false
	}
}
</script>

<template>
	<div style="display: flex; flex-direction: column; gap: 8px; width: 100%">
		<TextInput v-model="comment" size="lg" placeholder="What changed? (optional)" />
		<FileUploader
			:upload-args="uploadArgs"
			@success="checkIn"
		>
			<template #default="{ openFileSelector, uploading, progress }">
				<Button
					variant="solid"
					iconLeft="lucide-upload"
					:label="uploading ? `Uploading ${progress}%` : 'Upload file and check in'"
					:loading="uploading || busy"
					@click="openFileSelector"
				/>
			</template>
		</FileUploader>
		<p v-if="error" style="color: var(--ink-red-5)">{{ error }}</p>
	</div>
</template>

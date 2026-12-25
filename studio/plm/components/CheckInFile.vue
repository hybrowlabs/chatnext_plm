<!-- Copyright (c) 2026, Hybrowlabs and contributors -->
<!-- License: GNU Affero General Public License v3.0 or later. See LICENSE. -->
<!-- Uploads the new file of a checked-out document and checks it in. -->
<script setup>
import { ref } from "vue"
import { Button, ErrorMessage, FileUploader, TextInput, call } from "frappe-ui"

const props = defineProps({ document: { type: String, required: true } })

const comment = ref("")
const busy = ref(false)
const error = ref("")
const failures = ref(0)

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
		showError(e)
		busy.value = false
	}
}

function showError(e) {
	const message = e.messages?.filter(Boolean).at(-1) || e.message || "The check-in failed."
	error.value = message.replace(/<[^>]*>/g, "")
	// A new uploader: the browser reports no change when the same file is chosen again.
	failures.value++
}
</script>

<template>
	<div style="display: flex; flex-direction: column; gap: 8px; width: 100%">
		<TextInput v-model="comment" size="lg" label="What changed? (optional)" />
		<!-- The check-in attaches the file; naming the document here too would attach it twice. -->
		<FileUploader
			:key="failures"
			:private="true"
			@success="checkIn"
			@failure="showError"
		>
			<template #default="{ openFileSelector, uploading, progress }">
				<Button
					variant="solid"
					iconLeft="lucide-upload"
					:label="uploading ? `Uploading ${progress}%` : 'Upload file and check in'"
					:loading="uploading || busy"
					@click="error = ''; openFileSelector()"
				/>
			</template>
		</FileUploader>
		<ErrorMessage :message="error" />
	</div>
</template>

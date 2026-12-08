<script setup>
import { ref, computed } from 'vue'
import { useDeviceId } from '../composables/useDeviceId'

/**
 * "Is this translation right?" controls under a translation.
 *
 * ✓ Correct marks it verified; Edit lets the user write the right
 * translation, which is saved and verified. Verified translations are what
 * the translation memory reuses first, so the next time the same text comes
 * up it's answered from them instead of asking the AI again.
 */
const props = defineProps({
  recordId: { type: String, default: null },
  text: { type: String, default: '' },
  verified: { type: Boolean, default: false },
  fromMemory: { type: Boolean, default: false },
  fromGlossary: { type: Boolean, default: false },
  // The memory entry this result was reused from had been verified.
  fromVerifiedMemory: { type: Boolean, default: false },
})

const emit = defineEmits(['updated'])
const deviceId = useDeviceId()

const isEditing = ref(false)
const draft = ref('')
const isSaving = ref(false)
const errorMessage = ref('')

const sourceLabel = computed(() => {
  if (props.fromGlossary) return 'From your glossary'
  if (props.fromMemory) return props.fromVerifiedMemory ? 'From your verified translations' : 'From your saved translations'
  return ''
})

async function send(body) {
  isSaving.value = true
  errorMessage.value = ''
  try {
    const res = await fetch(`/translate/history/text/${props.recordId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ device_id: deviceId, ...body }),
    })
    if (!res.ok) throw new Error()
    emit('updated', await res.json())
    return true
  } catch {
    errorMessage.value = 'Could not save. Try again.'
    return false
  } finally {
    isSaving.value = false
  }
}

function toggleVerified() {
  send({ verified: !props.verified })
}

function startEdit() {
  draft.value = props.text
  isEditing.value = true
}

async function saveEdit() {
  if (!draft.value.trim()) return
  if (await send({ translated_text: draft.value.trim() })) isEditing.value = false
}
</script>

<template>
  <div v-if="recordId || sourceLabel" class="verify-bar">
    <p v-if="sourceLabel" class="source-label">{{ sourceLabel }}</p>

    <template v-if="recordId && !fromGlossary">
      <div v-if="isEditing" class="edit">
        <textarea v-model="draft" rows="3" aria-label="Corrected translation"></textarea>
        <div class="row">
          <button class="btn primary" :disabled="isSaving || !draft.trim()" @click="saveEdit">Save correction</button>
          <button class="btn" :disabled="isSaving" @click="isEditing = false">Cancel</button>
        </div>
      </div>

      <div v-else class="row">
        <button
          class="btn"
          :class="{ on: verified }"
          :disabled="isSaving"
          :aria-pressed="verified"
          @click="toggleVerified"
        >
          {{ verified ? '✓ Verified' : '✓ Correct' }}
        </button>
        <button class="btn" :disabled="isSaving" @click="startEdit">Edit</button>
      </div>
    </template>

    <p v-if="errorMessage" class="error" role="alert">{{ errorMessage }}</p>
  </div>
</template>

<style scoped>
.verify-bar {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.source-label {
  margin: 0;
  font-size: 12.5px;
  color: var(--text-muted);
}

.row {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.btn {
  background: var(--surface);
  border: 1px solid var(--border);
  color: var(--text);
  font-size: 13px;
  font-weight: 500;
  padding: 7px 14px;
  border-radius: 999px;
  cursor: pointer;
}

.btn.on {
  border-color: var(--accent);
  color: var(--accent);
}

.btn.primary {
  background: var(--accent);
  border-color: var(--accent);
  color: var(--accent-text);
}

.btn:disabled {
  opacity: 0.55;
  cursor: default;
}

.edit {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.edit textarea {
  width: 100%;
  box-sizing: border-box;
  font: inherit;
  font-size: 15px;
  line-height: 1.5;
  padding: 10px 12px;
  border-radius: 12px;
  border: 1px solid var(--border);
  background: var(--surface);
  color: var(--text);
  resize: vertical;
}

.error {
  margin: 0;
  font-size: 12.5px;
  color: var(--danger);
}
</style>

<script setup>
import { ref, onMounted } from 'vue'
import { labelFor } from '../constants/languages'
import { useDeviceId } from '../composables/useDeviceId'
import VerifyBar from './VerifyBar.vue'
import { useTravelMode } from '../composables/useTravelMode'

const { travel } = useTravelMode()

const deviceId = useDeviceId()
const props = defineProps({
  recordId: { type: String, required: true },
})

const emit = defineEmits(['back', 'deleted', 'reuse'])

const record = ref(null)
const isLoading = ref(true)
const errorMessage = ref('')

async function load() {
  isLoading.value = true
  try {
    const res = await fetch(`/translate/history/text/${props.recordId}?device_id=${encodeURIComponent(deviceId)}`)
    if (!res.ok) throw new Error('Could not load this translation.')
    record.value = await res.json()
  } catch (err) {
    errorMessage.value = err.message || 'Something went wrong.'
  } finally {
    isLoading.value = false
  }
}

async function shareAudio() {
  try {
    const res = await fetch(`/translate/history/text/${props.recordId}/audio?device_id=${encodeURIComponent(deviceId)}`)
    if (!res.ok) throw new Error('Could not fetch audio.')
    const blob = await res.blob()
    const file = new File([blob], `translation-${props.recordId.slice(0, 8)}.wav`, { type: 'audio/wav' })

    if (navigator.share && navigator.canShare?.({ files: [file] })) {
      await navigator.share({ files: [file], title: 'Translation recording' })
    } else {
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = file.name
      a.click()
      URL.revokeObjectURL(url)
    }
  } catch {
    errorMessage.value = 'Could not share the audio.'
  }
}

async function shareTranscript() {
  try {
    const res = await fetch(`/translate/history/text/${props.recordId}/export?device_id=${encodeURIComponent(deviceId)}`)
    if (!res.ok) throw new Error('Could not export this translation.')
    const blob = await res.blob()
    const file = new File([blob], `translation-${props.recordId.slice(0, 8)}.txt`, { type: 'text/plain' })

    if (navigator.share && navigator.canShare?.({ files: [file] })) {
      await navigator.share({ files: [file], title: 'Translation' })
    } else {
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = file.name
      a.click()
      URL.revokeObjectURL(url)
    }
  } catch {
    errorMessage.value = 'Could not share this translation.'
  }
}

async function handleDelete() {
  try {
    const res = await fetch(`/translate/history/text/${props.recordId}?device_id=${encodeURIComponent(deviceId)}`, { method: 'DELETE' })
    if (!res.ok) throw new Error('Delete failed.')
    emit('deleted', props.recordId)
  } catch {
    errorMessage.value = 'Could not delete this translation.'
  }
}

function handleReuse() {
  if (record.value) emit('reuse', record.value.source_text)
}

onMounted(load)
</script>

<template>
  <div class="detail">
    <header class="detail-header">
      <button class="back-btn" @click="emit('back')" aria-label="Back to history list">
        <svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <path d="M19 12H5M12 19l-7-7 7-7" />
        </svg>
      </button>
      <h2 class="detail-title">Translation</h2>
      <button class="delete-btn" @click="handleDelete" aria-label="Delete translation">
        <svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <path d="M3 6h18M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2m3 0-1 14a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1L5 6" />
        </svg>
      </button>
    </header>

    <div v-if="isLoading" class="state-msg">Loading…</div>
    <div v-else-if="errorMessage && !record" class="state-msg error">{{ errorMessage }}</div>

    <template v-else-if="record">
      <h1 class="record-title">{{ record.source_text }}</h1>
      <p class="record-sub">
        {{ labelFor(record.source_lang) }} → {{ labelFor(record.target_lang) }}
        <span v-if="record.context && record.context !== 'General'"> · {{ record.context }}</span>
      </p>

      <!-- Only present when this translation came from the mic (dictation) -->
      <audio
        v-if="record.audio_filename"
        class="player"
        controls
        :src="`/translate/history/text/${recordId}/audio?device_id=${encodeURIComponent(deviceId)}`"
        preload="metadata"
      ></audio>

      <div class="content-card">
        <span class="content-label">Translation</span>
        <p class="content-text">{{ record.translated_text }}</p>
        <p v-if="record.edited && record.machine_translation" class="machine-text">
          Originally: {{ record.machine_translation }}
        </p>
      </div>

      <VerifyBar
        v-if="!travel"
        :record-id="recordId"
        :text="record.translated_text"
        :verified="Boolean(record.verified)"
        :from-memory="Boolean(record.from_memory)"
        :from-glossary="Boolean(record.from_glossary)"
        @updated="record = $event"
      />

      <div v-if="record.translator_notes" class="content-card muted">
        <span class="content-label">Translator's notes</span>
        <p class="content-text">{{ record.translator_notes }}</p>
      </div>

      <div class="share-row">
        <button class="share-btn" @click="handleReuse">
          <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M3 12a9 9 0 1 1 3 6.7M3 12v5h5" />
          </svg>
          Use again
        </button>
        <button v-if="record.audio_filename" class="share-btn" @click="shareAudio">
          <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M4 12v6a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-6M16 6l-4-4-4 4M12 2v14" />
          </svg>
          Share audio
        </button>
        <button class="share-btn" @click="shareTranscript">
          <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" />
            <path d="M14 3v5h5" />
          </svg>
          Share as .txt
        </button>
      </div>

      <p v-if="errorMessage" class="error-inline">{{ errorMessage }}</p>
    </template>
  </div>
</template>

<style scoped>
.machine-text {
  margin: 8px 0 0;
  font-size: 12.5px;
  color: var(--text-muted);
  text-decoration: line-through;
}

.detail {
  display: flex;
  flex-direction: column;
  min-height: 100dvh;
  padding-bottom: 24px;
}

.detail-header {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 14px 0 8px;
}

.detail-title {
  flex: 1;
  font-family: var(--font-display);
  font-size: 18px;
  font-weight: 600;
  margin: 0;
}

.back-btn,
.delete-btn {
  background: none;
  border: none;
  color: var(--text);
  cursor: pointer;
  padding: 4px;
  display: grid;
  place-items: center;
}

.delete-btn {
  color: var(--danger);
}

.state-msg {
  color: var(--text-muted);
  font-size: 15px;
  text-align: center;
  padding: 40px 0;
}

.state-msg.error {
  color: var(--danger);
}

.record-title {
  font-family: var(--font-display);
  font-size: 22px;
  font-weight: 700;
  margin: 12px 0 4px;
  line-height: 1.35;
}

.record-sub {
  font-size: 13.5px;
  color: var(--text-muted);
  margin: 0 0 16px;
}

.player {
  width: 100%;
  margin-bottom: 16px;
}

.content-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 16px;
  padding: 14px 16px;
  margin-bottom: 12px;
}

.content-card.muted {
  background: var(--surface-alt);
}

.content-label {
  display: block;
  font-family: var(--font-display);
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--text-muted);
  margin-bottom: 8px;
}

.content-text {
  font-size: 16px;
  line-height: 1.5;
  margin: 0;
  white-space: pre-wrap;
}

.content-card.muted .content-text {
  font-size: 14px;
  color: var(--text-muted);
}

.share-row {
  display: flex;
  gap: 8px;
  margin-top: 8px;
  flex-wrap: wrap;
}

.share-btn {
  flex: 1;
  min-width: 100px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  background: var(--pill);
  border: none;
  border-radius: 12px;
  padding: 10px 12px;
  font-size: 13px;
  font-weight: 500;
  color: var(--text);
  cursor: pointer;
}

.error-inline {
  color: var(--danger);
  font-size: 13px;
  margin-top: 12px;
}
</style>

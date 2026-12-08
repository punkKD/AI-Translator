<script setup>
import { useBackLayer } from '../composables/useBackNavigation'
import { ref, onMounted } from 'vue'
import { labelFor } from '../constants/languages'
import { useDeviceId } from '../composables/useDeviceId'
import TextRecordDetail from '../components/TextRecordDetail.vue'

const deviceId = useDeviceId()
const emit = defineEmits(['back', 'reuse'])

const records = ref([])
const isLoading = ref(true)
const errorMessage = ref('')
const openRecordId = ref(null)
// Device Back closes the open record and returns to the list.
useBackLayer(() => openRecordId.value, () => { openRecordId.value = null })
const isClearing = ref(false)

async function load() {
  isLoading.value = true
  errorMessage.value = ''
  try {
    const res = await fetch(`/translate/history/text?limit=100&device_id=${encodeURIComponent(deviceId)}`)
    if (!res.ok) throw new Error('Could not load history.')
    records.value = await res.json()
  } catch (err) {
    errorMessage.value = err.message || 'Something went wrong.'
  } finally {
    isLoading.value = false
  }
}

async function clearAll() {
  if (!records.value.length) return
  if (!confirm('Delete all text translations? This also removes any linked recordings and cannot be undone.')) return

  isClearing.value = true
  try {
    const res = await fetch(`/translate/history/text?device_id=${encodeURIComponent(deviceId)}`, { method: 'DELETE' })
    if (!res.ok) throw new Error('Could not clear history.')
    records.value = []
  } catch (err) {
    errorMessage.value = err.message || 'Something went wrong.'
  } finally {
    isClearing.value = false
  }
}

function handleDeleted(recordId) {
  records.value = records.value.filter((r) => r.id !== recordId)
  openRecordId.value = null
}

function handleReuse(sourceText) {
  emit('reuse', sourceText)
}

onMounted(load)
</script>

<template>
  <div class="view">
    <template v-if="!openRecordId">
      <header class="view-header">
        <button class="back-btn" @click="emit('back')" aria-label="Back">
          <svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M19 12H5M12 19l-7-7 7-7" />
          </svg>
        </button>
        <h2 class="view-title">History</h2>
        <button
          v-if="records.length"
          class="clear-btn"
          @click="clearAll"
          :disabled="isClearing"
        >
          {{ isClearing ? 'Clearing…' : 'Clear all' }}
        </button>
      </header>

      <div class="scroll">
        <div v-if="isLoading" class="state-msg">Loading…</div>
        <div v-else-if="errorMessage" class="state-msg error">{{ errorMessage }}</div>
        <div v-else-if="!records.length" class="state-msg">No translations yet.</div>

        <button
          v-for="record in records"
          :key="record.id"
          class="entry"
          @click="openRecordId = record.id"
        >
          <p class="entry-title">{{ record.source_text }}</p>
          <div class="entry-meta">
            <span v-if="record.audio_filename" class="mic-tag">
              <svg viewBox="0 0 24 24" width="11" height="11" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round">
                <path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3z" />
                <path d="M5 11a7 7 0 0 0 14 0" />
              </svg>
            </span>
            <span>{{ labelFor(record.source_lang) }} → {{ labelFor(record.target_lang) }}</span>
            <template v-if="record.context && record.context !== 'General'">
              <span class="dot" aria-hidden="true">·</span>
              <span>{{ record.context }}</span>
            </template>
          </div>
        </button>
      </div>
    </template>

    <TextRecordDetail
      v-else
      :record-id="openRecordId"
      @back="openRecordId = null"
      @deleted="handleDeleted"
      @reuse="handleReuse"
    />
  </div>
</template>

<style scoped>
.view {
  display: flex;
  flex-direction: column;
  min-height: 100dvh;
}

.view-header {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 14px 0 18px;
}

.back-btn {
  background: none;
  border: none;
  color: var(--text);
  cursor: pointer;
  padding: 0;
  display: grid;
  place-items: center;
}

.view-title {
  flex: 1;
  font-family: var(--font-display);
  font-size: 21px;
  font-weight: 600;
  margin: 0;
}

.clear-btn {
  background: none;
  border: none;
  color: var(--danger);
  font-size: 13.5px;
  font-weight: 500;
  font-family: var(--font-body);
  cursor: pointer;
  padding: 0;
  white-space: nowrap;
}

.clear-btn:disabled {
  opacity: 0.5;
  cursor: wait;
}

.scroll {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding-bottom: 32px;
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

.entry {
  width: 100%;
  text-align: left;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 16px;
  padding: 14px 16px;
  cursor: pointer;
  font-family: var(--font-body);
}

.entry-title {
  font-size: 15.5px;
  font-weight: 600;
  color: var(--text);
  margin: 0 0 6px;
  overflow: hidden;
  text-overflow: ellipsis;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}

.entry-meta {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  font-size: 12px;
  color: var(--text-muted);
}

.mic-tag {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 16px;
  height: 16px;
  border-radius: 999px;
  background: var(--pill);
  color: var(--live);
}

.dot {
  opacity: 0.5;
}
</style>

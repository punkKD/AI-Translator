<script setup>
import { useBackLayer } from '../composables/useBackNavigation'
import { ref, onMounted } from 'vue'
import { labelFor } from '../constants/languages'
import { useDeviceId } from '../composables/useDeviceId'
import RealtimeSessionDetail from '../components/RealtimeSessionDetail.vue'

const deviceId = useDeviceId()
const emit = defineEmits(['back'])

const sessions = ref([])
const isLoading = ref(true)
const errorMessage = ref('')
const openSessionId = ref(null)
// Device Back closes the open session and returns to the list.
useBackLayer(() => openSessionId.value, () => { openSessionId.value = null })
const isClearing = ref(false)

async function load() {
  isLoading.value = true
  errorMessage.value = ''
  try {
    const res = await fetch(`/translate/history/realtime?limit=100&device_id=${encodeURIComponent(deviceId)}`)
    if (!res.ok) throw new Error('Could not load history.')
    sessions.value = await res.json()
  } catch (err) {
    errorMessage.value = err.message || 'Something went wrong.'
  } finally {
    isLoading.value = false
  }
}

async function clearAll() {
  if (!sessions.value.length) return
  if (!confirm('Delete all recordings? This also removes their audio and cannot be undone.')) return

  isClearing.value = true
  try {
    const res = await fetch(`/translate/history/realtime?device_id=${encodeURIComponent(deviceId)}`, { method: 'DELETE' })
    if (!res.ok) throw new Error('Could not clear history.')
    sessions.value = []
  } catch (err) {
    errorMessage.value = err.message || 'Something went wrong.'
  } finally {
    isClearing.value = false
  }
}

function formatDate(iso) {
  try {
    return new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
  } catch {
    return iso
  }
}

function formatDuration(seconds) {
  const m = Math.floor(seconds / 60)
  const s = Math.round(seconds % 60)
  return `${m}:${String(s).padStart(2, '0')}`
}

async function handleDeleted(sessionId) {
  sessions.value = sessions.value.filter((s) => s.id !== sessionId)
  openSessionId.value = null
}

onMounted(load)
</script>

<template>
  <div class="view">
    <template v-if="!openSessionId">
      <header class="view-header">
        <button class="back-btn" @click="emit('back')" aria-label="Back">
          <svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M19 12H5M12 19l-7-7 7-7" />
          </svg>
        </button>
        <h2 class="view-title">History</h2>
        <button
          v-if="sessions.length"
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
        <div v-else-if="!sessions.length" class="state-msg">No recordings yet.</div>

        <button
          v-for="session in sessions"
          :key="session.id"
          class="entry"
          @click="openSessionId = session.id"
        >
          <p class="entry-title">{{ session.title }}</p>
          <div class="entry-meta">
            <span>{{ formatDate(session.started_at) }}</span>
            <span class="dot" aria-hidden="true">·</span>
            <span class="duration">
              <svg viewBox="0 0 24 24" width="12" height="12" fill="currentColor">
                <circle cx="12" cy="12" r="10" opacity="0.3" />
                <path d="M12 6v6l4 2" stroke="currentColor" stroke-width="2" fill="none" stroke-linecap="round" />
              </svg>
              {{ formatDuration(session.duration_seconds) }}
            </span>
            <span class="dot" aria-hidden="true">·</span>
            <span>{{ labelFor(session.source_lang) }} → {{ labelFor(session.target_lang) }}</span>
          </div>
        </button>
      </div>
    </template>

    <RealtimeSessionDetail
      v-else
      :session-id="openSessionId"
      @back="openSessionId = null"
      @deleted="handleDeleted"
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
}

.entry-meta {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  font-size: 12px;
  color: var(--text-muted);
}

.duration {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.dot {
  opacity: 0.5;
}
</style>

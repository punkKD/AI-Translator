<script setup>
import { onMounted, ref } from 'vue'
import { useBackLayer } from '../composables/useBackNavigation'
import { useDeviceId } from '../composables/useDeviceId'
import { useAccount } from '../composables/useAccount'

const emit = defineEmits(['close'])
useBackLayer(() => true, () => emit('close'))

const deviceId = useDeviceId()
const { user } = useAccount()
const keepDays = ref(null) // null while loading or unknown
const deleting = ref(false)
const error = ref('')

// What this phone keeps for the person (not settings like theme or languages).
const ON_DEVICE_KEYS = [
  'kd-translate-history',
  'kd-recent-translations',
  'kd-word-lookups',
  'kd-recent-quick',
  'kd-phrasebook',
  'kd-words',
  'kd-translate-device-id',
]

onMounted(async () => {
  try {
    const res = await fetch('/translate/history/retention')
    if (res.ok) keepDays.value = (await res.json()).keep_days
  } catch {
    // Offline: the sheet just doesn't say how long history is kept.
  }
})

async function deleteAll() {
  const ok = confirm(
    'Delete all your data?\n\n' +
      'This removes your translation history, live-speech transcripts and voice recordings from the server, ' +
      (user.value ? 'and your saved phrases and words from your account and this phone. ' : 'and your saved phrases and words from this phone. ') +
      'It cannot be undone.' +
      (user.value ? ' Your account itself stays; delete it under Account.' : ''),
  )
  if (!ok) return
  deleting.value = true
  error.value = ''
  try {
    const res = await fetch(`/translate/history/all?device_id=${encodeURIComponent(deviceId)}`, { method: 'DELETE' })
    if (!res.ok) throw new Error()
  } catch {
    error.value = "Couldn't reach the server, so nothing was deleted. Try again when you're online."
    deleting.value = false
    return
  }
  for (const key of ON_DEVICE_KEYS) {
    try {
      localStorage.removeItem(key)
    } catch {
      // Storage unavailable: nothing was kept there anyway.
    }
  }
  // Start fresh, with a new device id and nothing left in memory.
  location.reload()
}
</script>

<template>
  <div class="backdrop" @click.self="emit('close')">
    <div class="sheet" role="dialog" aria-labelledby="your-data-title">
      <div class="grab"></div>
      <div class="head">
        <h2 id="your-data-title">Your data</h2>
        <button class="close" @click="emit('close')" aria-label="Close">✕</button>
      </div>

      <h3>Kept on the server</h3>
      <ul>
        <li>Your translations, so you can find them in History.</li>
        <li>Live-speech and conversation transcripts.</li>
        <li>Voice recordings, only if you turned recording on.</li>
      </ul>
      <p class="keep">
        <template v-if="keepDays">Deleted automatically after {{ keepDays }} days.</template>
        <template v-else-if="keepDays === 0">Kept until you delete them.</template>
      </p>
      <p class="muted">Photos you scan are read and then thrown away, not stored.</p>

      <template v-if="user">
        <h3>Kept with your account</h3>
        <ul>
          <li>All of the above, plus your saved phrases and words, so they follow you to other phones.</li>
        </ul>
        <p class="muted">Recent lookups stay on this phone only.</p>
      </template>
      <template v-else>
        <h3>Kept on this phone</h3>
        <ul>
          <li>Saved phrases and words, and recent lookups.</li>
        </ul>
        <p class="muted">
          None of it is linked to your name. Your history is tied to this browser, so clearing the browser's data also
          hides it from you.
        </p>
      </template>

      <button class="delete" :disabled="deleting" @click="deleteAll">
        {{ deleting ? 'Deleting…' : 'Delete all my data' }}
      </button>
      <p v-if="error" class="error">{{ error }}</p>
    </div>
  </div>
</template>

<style scoped>
.backdrop {
  position: fixed;
  inset: 0;
  z-index: 45;
  background: rgba(0, 0, 0, 0.35);
  display: flex;
  align-items: flex-end;
  justify-content: center;
}

.sheet {
  width: 100%;
  max-width: 520px;
  max-height: 80vh;
  overflow-y: auto;
  background: var(--bg);
  border: 1px solid var(--border);
  border-bottom: none;
  border-radius: 22px 22px 0 0;
  padding: 10px 20px calc(18px + env(safe-area-inset-bottom));
  box-shadow: 0 -10px 30px rgba(0, 0, 0, 0.35);
  color: var(--text);
}

.grab {
  width: 40px;
  height: 4px;
  border-radius: 999px;
  background: var(--border);
  margin: 0 auto 12px;
}

.head {
  display: flex;
  align-items: center;
}

h2 {
  flex: 1;
  margin: 0;
  font-family: var(--font-display);
  font-size: 24px;
}

.close {
  background: none;
  border: none;
  color: var(--text-muted);
  font-size: 16px;
  cursor: pointer;
  padding: 4px;
}

h3 {
  margin: 18px 0 6px;
  font-size: 13px;
  font-weight: 700;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: var(--accent);
}

ul {
  margin: 0;
  padding-left: 18px;
  font-size: 14.5px;
  line-height: 1.55;
}

.keep {
  margin: 8px 0 0;
  font-size: 14.5px;
  font-weight: 600;
}

.keep:empty {
  display: none;
}

.muted {
  margin: 10px 0 0;
  font-size: 13px;
  color: var(--text-muted);
  line-height: 1.5;
}

.delete {
  margin-top: 20px;
  width: 100%;
  padding: 13px;
  border-radius: 14px;
  border: 1px solid var(--danger);
  background: transparent;
  color: var(--danger);
  font-family: var(--font-body);
  font-size: 15px;
  font-weight: 700;
  cursor: pointer;
}

.delete:disabled {
  opacity: 0.6;
}

.error {
  margin: 10px 0 0;
  font-size: 13px;
  color: var(--danger);
}
</style>

<script setup>
import { computed, ref } from 'vue'
import { usePhrasebook } from '../composables/usePhrasebook'
import { labelFor } from '../constants/languages'
import { canSpeak, speak } from '../lib/speech'
import { showText } from '../composables/useShow'

const emit = defineEmits(['back', 'reuse'])
const { phrases, remove } = usePhrasebook()
const query = ref('')
const copiedId = ref(null)

const filtered = computed(() => {
  const q = query.value.trim().toLowerCase()
  if (!q) return phrases.value
  return phrases.value.filter((p) => p.source.toLowerCase().includes(q) || p.translated.toLowerCase().includes(q))
})

async function copy(p) {
  try {
    await navigator.clipboard.writeText(p.translated)
    copiedId.value = p.id
    setTimeout(() => (copiedId.value = null), 1400)
  } catch {
    // clipboard needs HTTPS -- fail quietly
  }
}
</script>

<template>
  <div class="view">
    <header class="view-header">
      <button class="back-btn" @click="emit('back')" aria-label="Back">
        <svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <path d="M19 12H5M12 19l-7-7 7-7" />
        </svg>
      </button>
      <h2 class="view-title">Phrasebook</h2>
    </header>

    <p class="hint">Saved on this phone, so it works offline. Tap ☆ Save under any translation to add one.</p>

    <input v-if="phrases.length" v-model="query" class="search" type="search" placeholder="Search saved phrases" />

    <p v-if="!phrases.length" class="empty">Nothing saved yet.</p>
    <p v-else-if="!filtered.length" class="empty">No saved phrase matches “{{ query }}”.</p>

    <ul class="list">
      <li v-for="p in filtered" :key="p.id" class="item">
        <span class="pair">{{ labelFor(p.sourceLang) }} → {{ labelFor(p.targetLang) }}</span>
        <p class="source">{{ p.source }}</p>
        <p class="translated">{{ p.translated }}</p>
        <div class="actions">
          <button class="act" @click="showText(p.translated, p.targetLang, p.source)">Show</button>
          <button v-if="canSpeak()" class="act" @click="speak(p.translated, p.targetLang)">Listen</button>
          <button class="act" @click="copy(p)">{{ copiedId === p.id ? 'Copied' : 'Copy' }}</button>
          <button class="act" @click="emit('reuse', p.source)">Edit</button>
          <button class="act danger" @click="remove(p.id)">Remove</button>
        </div>
      </li>
    </ul>
  </div>
</template>

<style scoped>
.view {
  display: flex;
  flex-direction: column;
  min-height: calc(100dvh - var(--tabbar-h, 0px));
  padding-bottom: 32px;
}

.view-header {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 14px 0 10px;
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

.hint,
.empty {
  color: var(--text-muted);
  font-size: 14px;
  margin: 0 0 14px;
}

.search {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 12px;
  color: var(--text);
  padding: 12px 14px;
  font-size: 15px;
  margin-bottom: 14px;
}

.list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.item {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 16px;
  padding: 14px 16px;
}

.pair {
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--text-muted);
}

.source {
  margin: 6px 0 2px;
  color: var(--text-muted);
  font-size: 14.5px;
}

.translated {
  margin: 0 0 10px;
  font-size: 18px;
  line-height: 1.45;
}

.actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.act {
  background: var(--pill);
  border: 1px solid var(--border);
  color: var(--text-muted);
  font-size: 13px;
  padding: 6px 12px;
  border-radius: 999px;
  cursor: pointer;
}

.act.danger {
  color: var(--danger);
}
</style>

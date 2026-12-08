<script setup>
import { computed, ref, watch } from 'vue'
import { usePhrasebook } from '../composables/usePhrasebook'
import { labelFor } from '../constants/languages'
import { canSpeak, speak } from '../lib/speech'
import { showText } from '../composables/useShow'
import { useWordList, isDue } from '../composables/useWordList'
import { useBackLayer } from '../composables/useBackNavigation'
import Flashcards from '../components/Flashcards.vue'
import { openWord } from '../composables/useWordSheet'
import { useRecent } from '../lib/recentStore'
import { canRomanize, romanize } from '../lib/romanize'
import TappableText from '../components/TappableText.vue'

const emit = defineEmits(['back', 'reuse'])
const { phrases, remove } = usePhrasebook()
const query = ref('')
const copiedId = ref(null)

// Phrases (saved translations) or Words (kept with ★ / everything looked up).
const TAB_KEY = 'kd-saved-tab'
const tab = ref(localStorage.getItem(TAB_KEY) === 'words' ? 'words' : 'phrases')
watch(tab, (v) => localStorage.setItem(TAB_KEY, v))
const wordFilter = ref('kept') // 'kept' | 'all'

const filtered = computed(() => {
  const q = query.value.trim().toLowerCase()
  if (!q) return phrases.value
  return phrases.value.filter((p) => p.source.toLowerCase().includes(q) || p.translated.toLowerCase().includes(q))
})

const wordList = useWordList()
const practising = ref(false)
useBackLayer(() => practising.value, () => (practising.value = false))
const dueWords = computed(() => wordList.words.value.filter((w) => isDue(w)).length)
const lookedUp = useRecent('word')
const readings = ref({})

// One row per word: kept words, or every lookup (newest first, one per
// dictionary form), each marked if it's kept.
const wordRows = computed(() => {
  const q = query.value.trim().toLowerCase()
  const rows = wordFilter.value === 'kept'
    ? wordList.words.value.map((w) => ({ ...w, kept: true }))
    : dedupe(lookedUp.value.map((e) => ({
        id: `${e.sourceLang}|${e.lemma || e.source}`,
        word: e.source,
        lemma: e.lemma || e.source,
        lang: e.sourceLang,
        meaning: e.translated,
        meaningLang: e.targetLang,
        pos: e.pos,
        note: e.note,
        sentence: e.sentence,
        savedAt: e.at,
      }))).map((w) => ({ ...w, kept: wordList.isKept(w) }))
  if (!q) return rows
  return rows.filter((w) => [w.word, w.lemma, w.meaning].some((x) => (x || '').toLowerCase().includes(q)))
})

function dedupe(rows) {
  const seen = new Set()
  return rows.filter((r) => (seen.has(r.id) ? false : seen.add(r.id)))
}

// Korean romanisation is instant; Chinese pinyin loads on demand.
watch(wordRows, async (rows) => {
  const next = { ...readings.value }
  for (const w of rows.slice(0, 80)) {
    const key = `${w.lang}|${w.lemma}`
    if (next[key] === undefined && canRomanize(w.lang)) next[key] = await romanize(w.lemma, w.lang)
  }
  readings.value = next
}, { immediate: true })

function openRow(w) {
  openWord({ word: w.word, lang: w.lang, sentence: w.sentence || w.word, explainLang: w.meaningLang })
}

function sentenceSnippet(w) {
  const s = w.sentence || ''
  if (!s || s.trim() === w.word) return ''
  return s.length > 90 ? s.slice(0, 88) + '…' : s
}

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
      <h2 class="view-title">Saved</h2>
    </header>

    <div class="tabs" role="tablist" aria-label="Saved">
      <button role="tab" :aria-selected="tab === 'phrases'" :class="{ on: tab === 'phrases' }" @click="tab = 'phrases'">
        Phrases <span class="count">{{ phrases.length }}</span>
      </button>
      <button role="tab" :aria-selected="tab === 'words'" :class="{ on: tab === 'words' }" @click="tab = 'words'">
        Words <span class="count">{{ wordList.words.value.length }}</span>
      </button>
    </div>

    <!-- Words: kept with ★, or everything looked up -->
    <template v-if="tab === 'words'">
      <div class="word-filter">
        <button :class="{ on: wordFilter === 'kept' }" @click="wordFilter = 'kept'">★ Kept</button>
        <button :class="{ on: wordFilter === 'all' }" @click="wordFilter = 'all'">All looked up</button>
      </div>
      <button v-if="wordList.words.value.length" class="practise" @click="practising = true">
        <span class="practise-icon" aria-hidden="true">
          <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="6" width="14" height="14" rx="2" /><path d="M7 3h12a2 2 0 0 1 2 2v12" /></svg>
        </span>
        <span class="practise-text">
          <span class="practise-title">Practise with flashcards</span>
          <span class="practise-sub">{{ dueWords ? `${dueWords} word${dueWords > 1 ? 's' : ''} due` : 'All caught up' }} · works offline</span>
        </span>
        <span aria-hidden="true">›</span>
      </button>
      <input v-if="wordRows.length || query" v-model="query" class="search" type="search" placeholder="Search words or meanings" />
      <p v-if="!wordRows.length && !query" class="empty">
        {{ wordFilter === 'kept'
          ? 'No words kept yet. Tap any word in a translation, sign, menu or transcript, then ☆ Keep.'
          : 'Words you tap anywhere in the app show up here.' }}
      </p>
      <p v-else-if="!wordRows.length" class="empty">No word matches “{{ query }}”.</p>

      <ul class="words">
        <li v-for="w in wordRows" :key="w.id" class="word-row" @click="openRow(w)">
          <div class="word-main">
            <p class="word-head">
              <span class="word-lemma">{{ w.lemma || w.word }}</span>
              <span v-if="readings[`${w.lang}|${w.lemma}`]" class="word-reading">{{ readings[`${w.lang}|${w.lemma}`] }}</span>
            </p>
            <p class="word-meaning"><span v-if="w.pos" class="word-pos">{{ w.pos }}</span>{{ w.meaning }}</p>
            <p v-if="sentenceSnippet(w)" class="word-sentence">{{ sentenceSnippet(w) }}</p>
          </div>
          <button v-if="canSpeak()" class="mini" @click.stop="speak(w.lemma || w.word, w.lang)" aria-label="Listen">
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M11 5L6 9H2v6h4l5 4zM15.5 8.5a5 5 0 0 1 0 7" /></svg>
          </button>
          <button
            class="mini star"
            :class="{ on: w.kept }"
            :aria-label="w.kept ? 'Remove from kept words' : 'Keep this word'"
            @click.stop="wordList.toggle(w)"
          >{{ w.kept ? '★' : '☆' }}</button>
        </li>
      </ul>
    </template>

    <template v-else>
    <p class="hint">Saved on this phone, so it works offline. Tap ☆ Save under any translation to add one.</p>

    <input v-if="phrases.length" v-model="query" class="search" type="search" placeholder="Search saved phrases" />

    <p v-if="!phrases.length" class="empty">Nothing saved yet.</p>
    <p v-else-if="!filtered.length" class="empty">No saved phrase matches “{{ query }}”.</p>

    <ul class="list">
      <li v-for="p in filtered" :key="p.id" class="item">
        <span class="pair">{{ labelFor(p.sourceLang) }} → {{ labelFor(p.targetLang) }}</span>
        <p class="source">{{ p.source }}</p>
        <p class="translated">
          <TappableText :text="p.translated" :lang="p.targetLang" :lookup-lang="p.sourceLang" inline />
        </p>
        <div class="actions">
          <button class="act" @click="showText(p.translated, p.targetLang, p.source)">Show</button>
          <button v-if="canSpeak()" class="act" @click="speak(p.translated, p.targetLang)">Listen</button>
          <button class="act" @click="copy(p)">{{ copiedId === p.id ? 'Copied' : 'Copy' }}</button>
          <button class="act" @click="emit('reuse', p.source)">Edit</button>
          <button class="act danger" @click="remove(p.id)">Remove</button>
        </div>
      </li>
    </ul>
    </template>

    <Teleport to="body">
      <Flashcards v-if="practising" @close="practising = false" />
    </Teleport>
  </div>
</template>

<style scoped>
.practise {
  display: flex;
  align-items: center;
  gap: 12px;
  width: 100%;
  margin: 0 0 12px;
  padding: 12px 14px;
  border-radius: 16px;
  border: 1px solid var(--accent);
  background: var(--accent-glow);
  color: var(--text);
  text-align: left;
  cursor: pointer;
}

.practise-icon {
  display: grid;
  place-items: center;
  width: 38px;
  height: 38px;
  border-radius: 12px;
  background: var(--accent);
  color: var(--accent-text);
  flex-shrink: 0;
}

.practise-text {
  flex: 1;
  display: flex;
  flex-direction: column;
}

.practise-title {
  font-weight: 700;
  font-size: 15px;
}

.practise-sub {
  font-size: 12.5px;
  color: var(--text-muted);
}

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

.tabs,
.word-filter {
  display: flex;
  background: var(--pill);
  border: 1px solid var(--border);
  border-radius: 999px;
  padding: 3px;
  margin-bottom: 14px;
}

.tabs button,
.word-filter button {
  flex: 1;
  background: none;
  border: none;
  border-radius: 999px;
  padding: 8px 10px;
  font-size: 13.5px;
  font-weight: 600;
  color: var(--text-muted);
  font-family: var(--font-body);
  cursor: pointer;
}

.tabs button.on {
  background: var(--accent);
  color: var(--accent-text);
}

.count {
  font-weight: 500;
  opacity: 0.7;
  margin-left: 2px;
}

.word-filter {
  align-self: flex-start;
  background: none;
  border: none;
  padding: 0;
  gap: 8px;
}

.word-filter button {
  flex: 0 0 auto;
  border: 1px solid var(--border);
  background: var(--pill);
  padding: 6px 13px;
  font-size: 13px;
}

.word-filter button.on {
  background: var(--accent-glow);
  border-color: var(--accent);
  color: var(--accent);
}

.words {
  list-style: none;
  margin: 0;
  padding: 0;
}

.word-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 12px 0;
  border-bottom: 1px solid var(--border);
  cursor: pointer;
}

.word-main {
  flex: 1;
  min-width: 0;
}

.word-head {
  margin: 0;
  display: flex;
  align-items: baseline;
  gap: 8px;
  flex-wrap: wrap;
}

.word-lemma {
  font-family: var(--font-display);
  font-size: 20px;
  font-weight: 700;
}

.word-reading {
  font-size: 13px;
  color: var(--accent);
}

.word-meaning {
  margin: 2px 0 0;
  font-size: 15px;
}

.word-pos {
  display: inline-block;
  margin-right: 6px;
  padding: 1px 7px;
  border-radius: 999px;
  background: var(--pill);
  color: var(--text-muted);
  font-size: 11.5px;
  font-weight: 600;
}

.word-sentence {
  margin: 4px 0 0;
  font-size: 12.5px;
  color: var(--text-placeholder);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.mini {
  flex-shrink: 0;
  display: grid;
  place-items: center;
  width: 38px;
  height: 38px;
  background: var(--pill);
  border: 1px solid var(--border);
  border-radius: 999px;
  color: var(--text);
  font-size: 17px;
  cursor: pointer;
}

.mini.star.on {
  color: #e0b341;
  border-color: #e0b341;
}

.act.danger {
  color: var(--danger);
}
</style>

<script setup>
import { computed, ref, watch } from 'vue'
import { openedWord, closeWord } from '../composables/useWordSheet'
import { useBackLayer } from '../composables/useBackNavigation'
import { useWordList } from '../composables/useWordList'
import { glossaryDraft } from '../composables/useGlossaryAdmin'
import { useTravelMode } from '../composables/useTravelMode'
import { useAccount } from '../composables/useAccount'
import { lookupWord, homeLang } from '../lib/lookupWord'
import { canRomanize, romanize } from '../lib/romanize'
import { canSpeak, speak } from '../lib/speech'
import { labelFor } from '../constants/languages'

/**
 * Tap a word anywhere -> this sheet: dictionary form, how to say it, what
 * it means in that sentence, the grammar attached, and ★ to keep it in
 * Saved > Words.
 */
const result = ref(null)
const loading = ref(false)
const failed = ref('')
const readings = ref({ word: '', lemma: '' })
const list = useWordList()
const { travel } = useTravelMode()
const account = useAccount()
// Glossary buttons: editors and admins (or anyone with the PIN before accounts exist).
const glossaryTools = computed(() => !travel.value && (account.canEditGlossary.value || account.setupNeeded.value))

useBackLayer(() => openedWord.value, closeWord)

const w = computed(() => openedWord.value)
const lang = computed(() => result.value?.lang || (w.value?.lang !== 'auto' ? w.value?.lang : '') || '')
// Explain in your own language -- unless the word already IS in your
// language (a word in a translation), then in the language it came from.
const explainLang = computed(() => {
  if (!w.value) return homeLang()
  if (w.value.explainLang) return w.value.explainLang
  const home = homeLang()
  return w.value.lang === home && w.value.sourceLang ? w.value.sourceLang : home
})

const keepEntry = computed(() => result.value && {
  word: w.value.word,
  lemma: result.value.lemma,
  lang: lang.value,
  meaning: result.value.meaning,
  meaningLang: explainLang.value,
  pos: result.value.pos,
  note: result.value.note,
  sentence: w.value.sentence,
})
const kept = computed(() => keepEntry.value && list.isKept(keepEntry.value))
const showLemma = computed(() => result.value && result.value.lemma && result.value.lemma !== w.value.word)

// The sentence, with the tapped word picked out.
const sentenceParts = computed(() => {
  const s = w.value?.sentence || ''
  const i = s.indexOf(w.value?.word || '\u0000')
  if (!s || s.trim() === w.value.word || i < 0) return null
  const start = Math.max(0, i - 40)
  const end = Math.min(s.length, i + w.value.word.length + 40)
  return {
    before: (start > 0 ? '…' : '') + s.slice(start, i),
    word: w.value.word,
    after: s.slice(i + w.value.word.length, end) + (end < s.length ? '…' : ''),
  }
})

watch(
  () => openedWord.value?.at,
  async () => {
    result.value = null
    failed.value = ''
    readings.value = { word: '', lemma: '' }
    const opened = openedWord.value
    if (!opened || opened.entry) return
    loading.value = true
    try {
      const r = await lookupWord({ word: opened.word, lang: opened.lang, explainLang: explainLang.value, sentence: opened.sentence })
      if (openedWord.value?.at !== opened.at) return // another word was tapped meanwhile
      result.value = r
      if (canRomanize(r.lang)) {
        readings.value = {
          word: await romanize(opened.word, r.lang),
          lemma: r.lemma && r.lemma !== opened.word ? await romanize(r.lemma, r.lang) : '',
        }
      }
    } catch (err) {
      if (openedWord.value?.at === opened.at) failed.value = err.message || 'Lookup failed.'
    } finally {
      if (openedWord.value?.at === opened.at) loading.value = false
    }
  },
)

// From a translation, a word can go straight into the glossary.
function addToGlossary() {
  const opened = w.value
  const custom = opened.context && opened.context !== 'General' ? opened.context : 'wmd'
  glossaryDraft.value = {
    term: opened.sourceLang ? result.value?.meaning || '' : opened.word,
    en: opened.lang === 'en' ? opened.word : '',
    zh: opened.lang === 'zh' ? opened.word : '',
    source_lang: opened.sourceLang || opened.lang || 'ko',
    scope: 'private',
    context: custom,
  }
  closeWord()
}

function editInGlossary() {
  glossaryDraft.value = { id: w.value.entry.id }
  closeWord()
}
</script>

<template>
  <Transition name="sheet">
    <div v-if="w" class="backdrop" @click.self="closeWord">
      <div class="sheet" role="dialog" :aria-label="`Word: ${w.word}`">
        <div class="grab" aria-hidden="true"></div>

        <!-- A glossary rule produced this word -->
        <template v-if="w.entry">
          <p class="word">{{ w.word }}</p>
          <p class="meaning">{{ w.entry.term }} → {{ w.entry.translation }}</p>
          <p class="meta">From your {{ w.entry.scope === 'private' ? 'private' : 'public' }} glossary</p>
          <div class="actions">
            <button v-if="w.entry.id && glossaryTools" class="act" @click="editInGlossary">Edit in glossary</button>
          </div>
        </template>

        <template v-else>
          <div class="head">
            <div class="head-text">
              <p class="word">{{ w.word }}</p>
              <p v-if="readings.word" class="reading">{{ readings.word }}</p>
            </div>
            <button v-if="canSpeak() && lang" class="icon-btn" @click="speak(w.word, lang)" aria-label="Listen">
              <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M11 5L6 9H2v6h4l5 4zM15.5 8.5a5 5 0 0 1 0 7M18.5 5.5a9 9 0 0 1 0 13" /></svg>
            </button>
            <button
              v-if="result"
              class="icon-btn star"
              :class="{ on: kept }"
              :aria-pressed="kept"
              :aria-label="kept ? 'Remove from my words' : 'Keep in my words'"
              @click="list.toggle(keepEntry)"
            >{{ kept ? '★' : '☆' }}</button>
          </div>

          <div v-if="loading" class="loading" role="status" aria-label="Looking up">
            <span class="dot"></span><span class="dot"></span><span class="dot"></span>
          </div>
          <p v-else-if="failed" class="meta error">{{ failed }}</p>

          <template v-if="result">
            <p v-if="showLemma" class="lemma">
              <span class="label">Dictionary form</span>
              <span class="lemma-word" @click="speak(result.lemma, lang)">{{ result.lemma }}</span>
              <span v-if="readings.lemma" class="reading inline">{{ readings.lemma }}</span>
            </p>
            <p class="meaning">
              <span v-if="result.pos" class="pos">{{ result.pos }}</span>
              {{ result.meaning }}
            </p>
            <p v-if="result.note" class="note">{{ result.note }}</p>
            <p v-if="result.otherMeanings.length" class="meta">Also: {{ result.otherMeanings.join(' · ') }}</p>
            <p v-if="sentenceParts" class="sentence">
              {{ sentenceParts.before }}<mark>{{ sentenceParts.word }}</mark>{{ sentenceParts.after }}
            </p>
            <p v-if="result.fromDevice" class="meta">Saved on this phone (offline)</p>
            <p v-else-if="result.basic" class="meta">Simple translation only — the detailed lookup didn't answer.</p>
          </template>

          <div class="actions">
            <button v-if="result" class="act primary" :class="{ on: kept }" @click="list.toggle(keepEntry)">
              {{ kept ? '★ In my words' : '☆ Keep in my words' }}
            </button>
            <button v-if="w.sourceLang && !loading && glossaryTools" class="act" @click="addToGlossary">+ Glossary</button>
            <span class="lang-note">{{ labelFor(lang) }} → {{ labelFor(explainLang) }}</span>
          </div>
        </template>
      </div>
    </div>
  </Transition>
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
  max-height: 70vh;
  overflow-y: auto;
  background: var(--bg);
  border: 1px solid var(--border);
  border-bottom: none;
  border-radius: 22px 22px 0 0;
  padding: 10px 20px calc(18px + env(safe-area-inset-bottom));
  box-shadow: 0 -10px 30px rgba(0, 0, 0, 0.35);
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
  align-items: flex-start;
  gap: 8px;
}

.head-text {
  flex: 1;
  min-width: 0;
}

.word {
  margin: 0;
  font-family: var(--font-display);
  font-size: 30px;
  font-weight: 700;
  line-height: 1.15;
  overflow-wrap: anywhere;
}

.reading {
  margin: 2px 0 0;
  font-size: 14px;
  color: var(--accent);
}

.reading.inline {
  margin-left: 6px;
}

.icon-btn {
  flex-shrink: 0;
  width: 42px;
  height: 42px;
  border-radius: 999px;
  display: grid;
  place-items: center;
  background: var(--pill);
  border: 1px solid var(--border);
  color: var(--text);
  font-size: 20px;
  cursor: pointer;
}

.icon-btn.star.on {
  color: #e0b341;
  border-color: #e0b341;
}

.lemma {
  margin: 12px 0 0;
  font-size: 16px;
}

.label {
  display: block;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.05em;
  text-transform: uppercase;
  color: var(--text-muted);
}

.lemma-word {
  font-weight: 700;
  cursor: pointer;
}

.meaning {
  margin: 12px 0 0;
  font-size: 20px;
  font-weight: 600;
  line-height: 1.35;
}

.pos {
  display: inline-block;
  margin-right: 6px;
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--pill);
  color: var(--text-muted);
  font-size: 12px;
  font-weight: 600;
  vertical-align: middle;
}

.note {
  margin: 8px 0 0;
  font-size: 14.5px;
  line-height: 1.45;
  color: var(--text);
}

.meta {
  margin: 8px 0 0;
  font-size: 13px;
  color: var(--text-muted);
}

.meta.error {
  color: var(--danger);
}

.sentence {
  margin: 12px 0 0;
  padding: 10px 12px;
  border-radius: 12px;
  background: var(--surface);
  font-size: 14px;
  color: var(--text-muted);
  line-height: 1.5;
}

.sentence mark {
  background: var(--accent-glow);
  color: var(--accent);
  border-radius: 4px;
  padding: 0 2px;
  font-weight: 700;
}

.actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-top: 16px;
}

.act {
  background: var(--pill);
  border: 1px solid var(--border);
  color: var(--text);
  border-radius: 999px;
  padding: 9px 14px;
  font-size: 13.5px;
  font-weight: 600;
  cursor: pointer;
}

.act.primary {
  background: var(--accent);
  border-color: var(--accent);
  color: var(--accent-text);
}

.act.primary.on {
  background: var(--accent-glow);
  color: var(--accent);
}

.lang-note {
  margin-left: auto;
  font-size: 11.5px;
  color: var(--text-placeholder);
}

.loading {
  display: flex;
  gap: 6px;
  padding: 16px 0 4px;
}

.dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--accent);
  animation: pulse 1.1s ease-in-out infinite;
}
.dot:nth-child(2) { animation-delay: 0.15s; }
.dot:nth-child(3) { animation-delay: 0.3s; }

@keyframes pulse {
  0%, 80%, 100% { opacity: 0.25; transform: scale(0.85); }
  40% { opacity: 1; transform: scale(1); }
}

.sheet-enter-active,
.sheet-leave-active {
  transition: opacity 0.2s ease;
}

.sheet-enter-active .sheet,
.sheet-leave-active .sheet {
  transition: transform 0.22s ease;
}

.sheet-enter-from,
.sheet-leave-to {
  opacity: 0;
}

.sheet-enter-from .sheet,
.sheet-leave-to .sheet {
  transform: translateY(40px);
}
</style>

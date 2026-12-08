<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useWordList, isDue } from '../composables/useWordList'
import { canRomanize, romanize } from '../lib/romanize'
import { canSpeak, speak, stopSpeaking } from '../lib/speech'

/**
 * Flashcards from your kept words (Saved > Words), on the phone, offline.
 *
 * Words that are due come first; "Got it" sends a word further out
 * (1, 3, 7, 16, 35 days), "Again" brings it back later in this round and
 * resets its spacing. Three ways to practise:
 *   word:    see the word, recall the meaning
 *   meaning: see the meaning (and the sentence, word blanked), recall the word
 *   listen:  hear the word, recall what it means
 */
const emit = defineEmits(['close'])
const list = useWordList()

const DIRECTIONS = [
  { value: 'word', label: 'Word → meaning' },
  { value: 'meaning', label: 'Meaning → word' },
  ...(canSpeak() ? [{ value: 'listen', label: 'Listen → meaning' }] : []),
]
const saved = localStorage.getItem('kd-cards-direction')
const direction = ref(DIRECTIONS.some((d) => d.value === saved) ? saved : 'word')
watch(direction, (v) => localStorage.setItem('kd-cards-direction', v))

const ROUND = 20
const queue = ref([]) // word ids still to go this round
const total = ref(0)
const flipped = ref(false)
const results = ref({ got: 0, again: 0 })
const missed = new Set()
const reading = ref('')

const dueCount = computed(() => list.words.value.filter((w) => isDue(w)).length)
const current = computed(() => list.words.value.find((w) => w.id === queue.value[0]) || null)
const finished = computed(() => total.value > 0 && !queue.value.length)

function shuffle(arr) {
  const a = [...arr]
  for (let i = a.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1))
    ;[a[i], a[j]] = [a[j], a[i]]
  }
  return a
}

/** due: only words that are due (oldest first); otherwise any, mixed. */
function startRound(dueOnly = true) {
  const words = list.words.value
  const pick = dueOnly
    ? shuffle(words.filter((w) => isDue(w))).sort((a, b) => (a.due || 0) - (b.due || 0))
    : shuffle(words)
  queue.value = pick.slice(0, ROUND).map((w) => w.id)
  total.value = queue.value.length
  results.value = { got: 0, again: 0 }
  missed.clear()
  flipped.value = false
}

onMounted(() => startRound(dueCount.value > 0))

watch(current, async (w) => {
  flipped.value = false
  reading.value = ''
  stopSpeaking()
  if (!w) return
  if (direction.value === 'listen') speak(w.lemma || w.word, w.lang)
  if (canRomanize(w.lang)) {
    const r = await romanize(w.lemma || w.word, w.lang)
    if (current.value?.id === w.id) reading.value = r
  }
}, { immediate: true })

watch(direction, () => {
  flipped.value = false
  if (direction.value === 'listen' && current.value) say()
})

function say() {
  const w = current.value
  if (w) speak(w.lemma || w.word, w.lang)
}

function flip() {
  flipped.value = true
  if (direction.value !== 'listen') say()
}

function answer(gotIt) {
  const w = current.value
  if (!w) return
  // "Got it" always moves the word on (after a miss: back in a day);
  // "Again" resets it once per round.
  if (gotIt || !missed.has(w.id)) list.review(w.id, gotIt)
  const [, ...rest] = queue.value
  if (gotIt) {
    if (!missed.has(w.id)) results.value.got++
    queue.value = rest
  } else {
    if (!missed.has(w.id)) results.value.again++
    missed.add(w.id)
    // Back in a few cards, not straight away.
    const at = Math.min(rest.length, 3)
    queue.value = [...rest.slice(0, at), w.id, ...rest.slice(at)]
  }
  // The same card again (last one left): the watch on `current` won't fire.
  if (queue.value[0] === w.id) {
    flipped.value = false
    if (direction.value === 'listen') say()
  }
}

const word = computed(() => current.value && (current.value.lemma || current.value.word))

// The sentence the word was met in: blanked on the front of
// "Meaning -> word", marked on the back.
const sentence = computed(() => {
  const w = current.value
  const s = w?.sentence || ''
  if (!s || s.trim() === w.word) return null
  const i = s.indexOf(w.word)
  if (i < 0) return { before: s, word: '', after: '' }
  return { before: s.slice(0, i), word: w.word, after: s.slice(i + w.word.length) }
})

const progress = computed(() => (total.value ? (total.value - new Set(queue.value).size) / total.value : 0))
</script>

<template>
  <div class="cards" role="dialog" aria-label="Flashcards">
    <header class="top">
      <button class="close" @click="emit('close')" aria-label="Close">✕</button>
      <div class="bar" aria-hidden="true"><span :style="{ width: `${progress * 100}%` }"></span></div>
      <span class="count">{{ total - new Set(queue).size }}/{{ total }}</span>
    </header>

    <select v-model="direction" class="direction" aria-label="How to practise">
      <option v-for="d in DIRECTIONS" :key="d.value" :value="d.value">{{ d.label }}</option>
    </select>

    <!-- Round over -->
    <div v-if="finished" class="done">
      <p class="done-title">Round done</p>
      <p class="done-line"><strong>{{ results.got }}</strong> got it first time · <strong>{{ results.again }}</strong> to practise more</p>
      <p class="done-note">
        {{ dueCount ? `${dueCount} word${dueCount > 1 ? 's' : ''} still due.` : 'Nothing else is due — come back tomorrow.' }}
      </p>
      <div class="done-actions">
        <button v-if="dueCount" class="btn primary" @click="startRound(true)">Next round</button>
        <button class="btn" :class="{ primary: !dueCount }" @click="startRound(false)">Practise any words</button>
        <button class="btn" @click="emit('close')">Close</button>
      </div>
    </div>

    <!-- Nothing due when opened -->
    <div v-else-if="!total" class="done">
      <p class="done-title">All caught up</p>
      <p class="done-note">No words are due right now.</p>
      <div class="done-actions">
        <button class="btn primary" @click="startRound(false)">Practise anyway</button>
        <button class="btn" @click="emit('close')">Close</button>
      </div>
    </div>

    <template v-else-if="current">
      <div class="card" :class="{ flipped }" @click="!flipped && flip()">
        <!-- Front -->
        <template v-if="direction === 'word' || flipped">
          <p class="word" :lang="current.lang">{{ word }}</p>
          <p v-if="reading && (flipped || direction === 'word')" class="reading">{{ reading }}</p>
        </template>
        <template v-if="direction === 'listen' && !flipped">
          <button class="listen" @click.stop="say" aria-label="Play the word again">
            <svg viewBox="0 0 24 24" width="40" height="40" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M11 5L6 9H2v6h4l5 4zM15.5 8.5a5 5 0 0 1 0 7M18.5 5.5a9 9 0 0 1 0 13" /></svg>
          </button>
          <p class="hint">What does it mean?</p>
        </template>
        <template v-if="direction === 'meaning' && !flipped">
          <p class="meaning big"><span v-if="current.pos" class="pos">{{ current.pos }}</span>{{ current.meaning }}</p>
          <p v-if="sentence && sentence.word" class="sentence" :lang="current.lang">
            {{ sentence.before }}<span class="blank">＿＿</span>{{ sentence.after }}
          </p>
          <p class="hint">Say the word, then check.</p>
        </template>
        <p v-if="direction === 'word' && !flipped" class="hint">What does it mean?</p>

        <!-- Back -->
        <template v-if="flipped">
          <p class="meaning"><span v-if="current.pos" class="pos">{{ current.pos }}</span>{{ current.meaning }}</p>
          <p v-if="current.note" class="note">{{ current.note }}</p>
          <p v-if="sentence" class="sentence" :lang="current.lang">
            {{ sentence.before }}<mark v-if="sentence.word">{{ sentence.word }}</mark>{{ sentence.after }}
          </p>
          <button v-if="canSpeak()" class="again-listen" @click.stop="say">Listen again</button>
        </template>
      </div>

      <div class="answer">
        <button v-if="!flipped" class="btn primary wide" @click="flip">Show answer</button>
        <template v-else>
          <button class="btn again" @click="answer(false)">Again</button>
          <button class="btn primary" @click="answer(true)">Got it</button>
        </template>
      </div>
    </template>
  </div>
</template>

<style scoped>
.cards {
  position: fixed;
  inset: 0;
  z-index: 40;
  background: var(--bg);
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: calc(12px + env(safe-area-inset-top)) 18px calc(18px + env(safe-area-inset-bottom));
  max-width: 560px;
  margin: 0 auto;
}

.top {
  display: flex;
  align-items: center;
  gap: 12px;
}

.close {
  width: 38px;
  height: 38px;
  border-radius: 50%;
  border: 1px solid var(--border);
  background: var(--pill);
  color: var(--text);
  font-size: 15px;
  cursor: pointer;
}

.bar {
  flex: 1;
  height: 6px;
  border-radius: 999px;
  background: var(--pill);
  overflow: hidden;
}

.bar span {
  display: block;
  height: 100%;
  background: var(--accent);
  transition: width 0.25s ease;
}

.count {
  font-size: 13px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}

.direction {
  align-self: flex-start;
  background: var(--pill);
  color: var(--text);
  border: 1px solid var(--border);
  border-radius: 999px;
  padding: 6px 12px;
  font-size: 14px;
}

.card {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  padding: 24px 20px;
  text-align: center;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 22px;
  cursor: pointer;
}

.card.flipped {
  cursor: default;
  border-color: var(--accent);
}

.word {
  margin: 0;
  font-family: var(--font-display);
  font-size: 44px;
  font-weight: 700;
  line-height: 1.15;
  overflow-wrap: anywhere;
}

.reading {
  margin: -6px 0 0;
  font-size: 16px;
  color: var(--accent);
}

.meaning {
  margin: 0;
  font-size: 21px;
  font-weight: 600;
  line-height: 1.35;
}

.meaning.big {
  font-size: 26px;
}

.pos {
  display: inline-block;
  margin-right: 8px;
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--pill);
  color: var(--text-muted);
  font-size: 12px;
  font-weight: 600;
  vertical-align: middle;
}

.note {
  margin: 0;
  font-size: 14.5px;
  line-height: 1.45;
  color: var(--text-muted);
}

.sentence {
  margin: 4px 0 0;
  padding: 10px 14px;
  border-radius: 12px;
  background: var(--bg);
  font-size: 15px;
  line-height: 1.5;
  color: var(--text-muted);
}

.sentence mark {
  background: var(--accent-glow);
  color: var(--accent);
  border-radius: 4px;
  padding: 0 2px;
  font-weight: 700;
}

.blank {
  color: var(--accent);
  font-weight: 700;
}

.hint {
  margin: 8px 0 0;
  font-size: 13px;
  color: var(--text-placeholder);
}

.listen {
  width: 96px;
  height: 96px;
  border-radius: 50%;
  display: grid;
  place-items: center;
  border: 1px solid var(--accent);
  background: var(--accent-glow);
  color: var(--accent);
  cursor: pointer;
}

.again-listen {
  background: none;
  border: 1px solid var(--border);
  border-radius: 999px;
  padding: 6px 14px;
  color: var(--text);
  font-size: 13px;
  cursor: pointer;
}

.answer {
  display: flex;
  gap: 10px;
}

.btn {
  flex: 1;
  padding: 14px;
  border-radius: 14px;
  border: 1px solid var(--border);
  background: var(--pill);
  color: var(--text);
  font-size: 16px;
  font-weight: 600;
  font-family: var(--font-display);
  cursor: pointer;
}

.btn.primary {
  background: var(--accent);
  border-color: var(--accent);
  color: var(--accent-text);
}

.btn.again {
  color: var(--danger);
}

.done {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  text-align: center;
}

.done-title {
  margin: 0;
  font-family: var(--font-display);
  font-size: 28px;
  font-weight: 700;
}

.done-line,
.done-note {
  margin: 0;
  color: var(--text-muted);
}

.done-actions {
  display: flex;
  flex-direction: column;
  gap: 8px;
  width: 100%;
  max-width: 320px;
  margin-top: 12px;
}
</style>

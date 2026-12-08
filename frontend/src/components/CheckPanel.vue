<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import TranslateInput from './TranslateInput.vue'
import FormalitySelect from './FormalitySelect.vue'
import { TARGET_LANGUAGES, labelFor } from '../constants/languages'
import { diffChars } from '../lib/diff'
import { canSpeak, speak } from '../lib/speech'
import { showText } from '../composables/useShow'
import { usePhrasebook } from '../composables/usePhrasebook'
import TappableText from './TappableText.vue'

/**
 * Check my sentence: you write it yourself in the local language; get
 * back the natural version with each change explained, what yours
 * actually says, and how polite it is. Words you don't know can go in
 * [brackets] in your own language and get filled in.
 *
 * Shares the text box (and formality/setting) with Translate, so you can
 * flip between "translate this for me" and "check what I wrote".
 */
const props = defineProps({
  t: { type: Object, required: true },
  dictation: { type: Object, required: true },
})

const LANG_KEY = 'kd-check-lang'
const EXPLAIN_KEY = 'kd-explain-lang'

function initialLang() {
  const saved = localStorage.getItem(LANG_KEY)
  if (saved) return saved
  const target = props.t.targetLang.value
  return target && target !== 'en' ? target : 'ko'
}

const lang = ref(initialLang())
const explainLang = ref(localStorage.getItem(EXPLAIN_KEY) || 'en')
watch(lang, (v) => localStorage.setItem(LANG_KEY, v))
watch(explainLang, (v) => localStorage.setItem(EXPLAIN_KEY, v))

const result = ref(null)
const checkedText = ref('')
const isLoading = ref(false)
const errorMessage = ref('')
const copied = ref(false)
const verdictEl = ref(null)

// A result belongs to the exact text it was checked against.
watch(() => props.t.sourceText.value, (v) => {
  if (result.value && v !== checkedText.value) result.value = null
})

async function check() {
  errorMessage.value = ''
  const text = props.t.sourceText.value
  if (!text.trim()) {
    errorMessage.value = `Write a sentence in ${labelFor(lang.value)} to check.`
    return
  }
  isLoading.value = true
  result.value = null
  try {
    const res = await fetch('/translate/check', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        text,
        lang: lang.value,
        explain_lang: explainLang.value,
        context: props.t.context.value,
        formality: props.t.formality.value === 'auto' ? null : props.t.formality.value,
      }),
    })
    if (!res.ok) {
      const body = await res.json().catch(() => ({}))
      throw new Error(body.detail || `Check failed (${res.status})`)
    }
    result.value = await res.json()
    checkedText.value = text
    await nextTick()
    verdictEl.value?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  } catch (err) {
    errorMessage.value = err.message || 'Something went wrong. Try again.'
  } finally {
    isLoading.value = false
  }
}

const VERDICT = {
  natural: { icon: '✓', title: 'Natural', sub: 'A native speaker would say it like this.' },
  understandable: { icon: '≈', title: 'Understandable', sub: "They'll get it, but this sounds more natural." },
  wrong: { icon: '!', title: 'Needs fixing', sub: 'This could be misunderstood. Use the version below.' },
}
const verdict = computed(() => (result.value ? VERDICT[result.value.verdict] || VERDICT.understandable : null))
const changed = computed(() => result.value && result.value.corrected !== checkedText.value)
const diff = computed(() => (changed.value ? diffChars(checkedText.value, result.value.corrected) : []))

function useText(text) {
  props.t.sourceText.value = text
  // the box now holds the corrected sentence; it doesn't need re-checking
  checkedText.value = text
  if (result.value) result.value = { ...result.value, corrected: text, verdict: 'natural', changes: [] }
}

async function copy(text) {
  try {
    await navigator.clipboard.writeText(text)
    copied.value = true
    setTimeout(() => (copied.value = false), 1400)
  } catch {
    // clipboard unavailable -- ignore
  }
}

const phrasebook = usePhrasebook()
const entry = computed(() => result.value && ({
  source: checkedText.value,
  translated: result.value.corrected,
  sourceLang: result.value.lang || lang.value,
  targetLang: result.value.lang || lang.value,
}))
const saved = computed(() => entry.value && phrasebook.isSaved(entry.value))
</script>

<template>
  <div class="scroll">
    <div class="lang-row">
      <label class="lang-field">
        <span class="field-label">I'm writing in</span>
        <select v-model="lang">
          <option v-for="l in TARGET_LANGUAGES" :key="l.code" :value="l.code">{{ l.label }}</option>
        </select>
      </label>
      <label class="lang-field">
        <span class="field-label">Explain in</span>
        <select v-model="explainLang">
          <option v-for="l in TARGET_LANGUAGES" :key="l.code" :value="l.code">{{ l.label }}</option>
        </select>
      </label>
    </div>

    <div class="aim-row">
      <span class="field-label">Aim for</span>
      <FormalitySelect v-model="t.formality.value" />
    </div>

    <TranslateInput
      v-model="t.sourceText.value"
      :placeholder="`Write it yourself in ${labelFor(lang)}. Don't know a word? Put it in [brackets] in English.`"
      :rows="4"
      :is-recording="dictation.isRecording.value"
      :is-connecting="dictation.isConnecting.value"
      :is-transcribing="dictation.isTranscribing.value"
      @mic="dictation.toggle"
    />

    <p v-if="errorMessage" class="error" role="alert">{{ errorMessage }}</p>

    <div v-if="isLoading" class="loading" role="status" aria-label="Checking">
      <span class="dot"></span><span class="dot"></span><span class="dot"></span>
    </div>

    <template v-if="result && !isLoading">
      <div ref="verdictEl" class="verdict" :class="result.verdict">
        <span class="verdict-icon" aria-hidden="true">{{ verdict.icon }}</span>
        <div>
          <p class="verdict-title">{{ verdict.title }}</p>
          <p class="verdict-sub">{{ verdict.sub }}</p>
        </div>
      </div>

      <section class="corrected-card">
        <header class="card-label">{{ changed ? 'Say it like this' : 'Your sentence' }}</header>
        <p class="corrected">
          <template v-if="changed">
            <template v-for="(part, i) in diff" :key="i">
              <mark v-if="part.type === 'add'" class="add">{{ part.text }}</mark>
              <span v-else-if="part.type === 'same'">{{ part.text }}</span>
            </template>
          </template>
          <TappableText v-else :text="result.corrected" :lang="result.lang" :context="t.context.value" inline />
        </p>
        <p v-if="changed" class="you-wrote">
          <span class="you-wrote-label">You wrote</span>
          <template v-for="(part, i) in diff" :key="i">
            <del v-if="part.type === 'del'">{{ part.text }}</del>
            <span v-else-if="part.type === 'same'">{{ part.text }}</span>
          </template>
        </p>
        <div class="tools">
          <button class="tool" @click="showText(result.corrected, result.lang, result.meaning)">Show</button>
          <button v-if="canSpeak()" class="tool" @click="speak(result.corrected, result.lang)">Listen</button>
          <button class="tool" @click="copy(result.corrected)">{{ copied ? 'Copied' : 'Copy' }}</button>
          <button class="tool" :class="{ on: saved }" @click="phrasebook.toggle(entry)">{{ saved ? '★ Saved' : '☆ Save' }}</button>
          <button v-if="changed" class="tool use" @click="useText(result.corrected)">Use this</button>
        </div>
      </section>

      <div v-if="result.meaning || result.register" class="facts">
        <p v-if="result.meaning" class="fact">
          <span class="fact-label">{{ changed ? 'Yours sounds like' : 'It means' }}</span>
          {{ result.meaning }}
        </p>
        <p v-if="result.register" class="fact">
          <span class="fact-label">Politeness</span>
          {{ result.register }}
        </p>
      </div>

      <section v-if="result.changes.length" class="changes">
        <h4 class="section-title">What changed</h4>
        <ul>
          <li v-for="(c, i) in result.changes" :key="i" class="change">
            <p class="change-pair">
              <del v-if="c.from_text">{{ c.from_text }}</del>
              <span v-if="c.from_text && c.to_text" class="arrow">→</span>
              <mark v-if="c.to_text" class="add">{{ c.to_text }}</mark>
            </p>
            <p class="change-why">{{ c.why }}</p>
          </li>
        </ul>
      </section>

      <section v-if="result.alternatives.length" class="changes">
        <h4 class="section-title">Other ways to say it</h4>
        <ul>
          <li v-for="(a, i) in result.alternatives" :key="i" class="alt">
            <div class="alt-text">
              <p class="alt-sentence"><TappableText :text="a.text" :lang="result.lang" :context="t.context.value" inline /></p>
              <p class="change-why">{{ a.note }}</p>
            </div>
            <button v-if="canSpeak()" class="mini" @click="speak(a.text, result.lang)" aria-label="Listen">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M11 5L6 9H2v6h4l5 4zM15.5 8.5a5 5 0 0 1 0 7" /></svg>
            </button>
            <button class="mini" @click="useText(a.text)">Use</button>
          </li>
        </ul>
      </section>
    </template>
  </div>

  <footer class="footer">
    <button class="check-btn" @click="check" :disabled="isLoading">
      {{ isLoading ? 'Checking…' : result ? 'Check again' : 'Check my sentence' }}
    </button>
  </footer>
</template>

<style scoped>
.scroll {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding-bottom: 12px;
}

.lang-row {
  display: flex;
  gap: 10px;
}

.lang-field {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.field-label {
  font-size: 12px;
  color: var(--text-muted);
}

.lang-field select {
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 10px 12px;
  background: var(--surface);
  color: var(--text);
  font-size: 15px;
  font-weight: 600;
  font-family: var(--font-body);
}

.aim-row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.error {
  color: var(--danger);
  font-size: 14px;
  margin: 0 0 0 4px;
}

.loading {
  display: flex;
  gap: 6px;
  justify-content: center;
  padding: 18px 0;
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

.verdict {
  scroll-margin-top: 12px;
  display: flex;
  align-items: center;
  gap: 12px;
  border-radius: 16px;
  padding: 12px 14px;
  border: 1px solid var(--border);
  background: var(--surface);
  animation: rise 0.25s ease;
}

.verdict-icon {
  flex-shrink: 0;
  width: 34px;
  height: 34px;
  border-radius: 999px;
  display: grid;
  place-items: center;
  font-size: 17px;
  font-weight: 800;
}

.verdict.natural .verdict-icon { background: var(--accent); color: var(--accent-text); }
.verdict.natural { border-color: var(--accent); }
.verdict.understandable .verdict-icon { background: #e0b341; color: #1d1a10; }
.verdict.wrong .verdict-icon { background: #d0574a; color: #fff; }
.verdict.wrong { border-color: #d0574a; }

.verdict-title {
  margin: 0;
  font-family: var(--font-display);
  font-size: 16px;
  font-weight: 700;
}

.verdict-sub {
  margin: 2px 0 0;
  font-size: 13px;
  color: var(--text-muted);
}

.corrected-card {
  background: var(--surface-alt);
  border: 1px solid var(--accent);
  box-shadow: 0 0 0 4px var(--accent-glow);
  border-radius: 18px;
  padding: 16px 18px;
  animation: rise 0.3s ease;
}

@keyframes rise {
  from { opacity: 0; transform: translateY(8px); }
  to { opacity: 1; transform: none; }
}

.card-label {
  font-family: var(--font-display);
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--accent);
  margin-bottom: 8px;
}

.corrected {
  margin: 0;
  font-size: 23px;
  line-height: 1.5;
  font-weight: 500;
  white-space: pre-wrap;
}

mark.add {
  background: var(--accent-glow);
  color: var(--accent);
  border-radius: 4px;
  padding: 0 1px;
  font-weight: 700;
}

.you-wrote {
  margin: 10px 0 0;
  font-size: 14.5px;
  color: var(--text-muted);
  white-space: pre-wrap;
}

.you-wrote-label {
  display: block;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.05em;
  text-transform: uppercase;
  color: var(--text-placeholder);
  margin-bottom: 2px;
}

del {
  color: #e07b6f;
  text-decoration-thickness: 2px;
}

.tools {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 14px;
}

.tool {
  background: var(--pill);
  border: 1px solid var(--border);
  color: var(--text-muted);
  border-radius: 999px;
  padding: 7px 13px;
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
}

.tool.on {
  color: var(--accent);
  border-color: var(--accent);
}

.tool.use {
  background: var(--accent);
  border-color: var(--accent);
  color: var(--accent-text);
  font-weight: 700;
}

.facts {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.fact {
  margin: 0;
  font-size: 14.5px;
  line-height: 1.5;
}

.fact-label {
  display: block;
  font-size: 11.5px;
  font-weight: 600;
  letter-spacing: 0.05em;
  text-transform: uppercase;
  color: var(--text-muted);
}

.section-title {
  font-family: var(--font-display);
  font-size: 12.5px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--text-muted);
  margin: 4px 0 6px;
}

.changes ul {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.change,
.alt {
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 10px 12px;
  background: var(--surface);
}

.change-pair {
  margin: 0;
  font-size: 16px;
}

.arrow {
  color: var(--text-placeholder);
  margin: 0 6px;
}

.change-why {
  margin: 4px 0 0;
  font-size: 13px;
  color: var(--text-muted);
  line-height: 1.45;
}

.alt {
  display: flex;
  align-items: center;
  gap: 8px;
}

.alt-text {
  flex: 1;
  min-width: 0;
}

.alt-sentence {
  margin: 0;
  font-size: 16px;
}

.mini {
  flex-shrink: 0;
  display: grid;
  place-items: center;
  min-width: 36px;
  height: 34px;
  padding: 0 10px;
  background: var(--pill);
  border: 1px solid var(--border);
  border-radius: 999px;
  color: var(--text);
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}

.footer {
  position: sticky;
  bottom: var(--tabbar-h, 0px);
  padding: 12px 0 24px;
  background: linear-gradient(to top, var(--bg) 62%, transparent);
}

.check-btn {
  width: 100%;
  background: var(--accent);
  color: var(--accent-text);
  border: none;
  border-radius: 14px;
  padding: 16px;
  font-size: 17px;
  font-weight: 600;
  font-family: var(--font-display);
  cursor: pointer;
}

.check-btn:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}
</style>

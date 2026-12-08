<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import LanguageBar from '../components/LanguageBar.vue'
import TranslateInput from '../components/TranslateInput.vue'
import OutputCard from '../components/OutputCard.vue'
import VerifyBar from '../components/VerifyBar.vue'
import SettingSelect from '../components/SettingSelect.vue'
import { useTravelMode } from '../composables/useTravelMode'
import CautionNote from '../components/CautionNote.vue'
import FormalitySelect from '../components/FormalitySelect.vue'
import ResultTools from '../components/ResultTools.vue'
import CheckPanel from '../components/CheckPanel.vue'
import { useDictation } from '../composables/useDictation'
import { labelFor } from '../constants/languages'
import { useConnection, onConnectionChange } from '../composables/useConnection'
import { search as searchRecent } from '../lib/recentStore'

const props = defineProps({
  // The shared translate state, passed down from App.vue
  t: { type: Object, required: true },
  initialText: { type: String, default: '' },
})

const emit = defineEmits(['back', 'navigate', 'open-history'])
const { travel } = useTravelMode()

// Mic dictates straight into the text box in this view -- it does not
// navigate to the realtime interpreter.
const dictation = useDictation(props.t)

// Alternatives past the top pick, filtered to ones actually worth showing --
// a candidate under 3% confidence is noise, not a real second guess.
const alternateLangs = computed(() =>
  props.t.detectedLangCandidates.value.slice(1).filter((c) => c.confidence >= 0.03),
)

// Result first: once something is translated, the translation takes the
// top of the screen and what you typed shrinks to a strip under it --
// tap the strip to edit, or "New" to start over. Editing brings the full
// input (and its settings) back.
const editing = ref(!props.t.translatedText.value)

// Translate (do it for me) or Check (I wrote it, is it right?).
const MODE_KEY = 'kd-text-mode'
const mode = ref(localStorage.getItem(MODE_KEY) === 'check' ? 'check' : 'translate')
watch(mode, (m) => {
  localStorage.setItem(MODE_KEY, m)
  if (m === 'translate') editing.value = !props.t.translatedText.value
})
const inputWrap = ref(null)
const resultFirst = computed(() => !editing.value && (props.t.translatedText.value || props.t.isLoading.value))

onMounted(() => {
  if (props.initialText) {
    props.t.sourceText.value = props.initialText
    editing.value = true
  }
})

async function runTranslate() {
  // Every translation is logged server-side (storage.py) for History.
  if (!props.t.sourceText.value.trim()) return props.t.translate() // shows the hint
  editing.value = false
  window.scrollTo({ top: 0, behavior: 'smooth' })
  const ok = await props.t.translate()
  if (!ok) editing.value = true // keep the text in front of you to fix or retry
}

async function edit({ clear = false } = {}) {
  if (clear) props.t.reset()
  editing.value = true
  await nextTick()
  const box = inputWrap.value?.querySelector('textarea')
  if (box) {
    box.focus()
    box.setSelectionRange(box.value.length, box.value.length)
  }
}

// Changing the target language while looking at a result re-translates
// straight away -- no need to go back into the editor for it.
let keepTarget = false // set when a saved result changes the target itself
watch(
  () => props.t.targetLang.value,
  () => {
    if (keepTarget) {
      keepTarget = false
      return
    }
    if (!editing.value && props.t.sourceText.value.trim() && !props.t.isLoading.value) runTranslate()
  },
)

// --- Offline: answer from the phone, and catch up when back online ---
const { isOnline } = useConnection()

// Translate what was waiting as soon as the server answers again.
const stopWatching = onConnectionChange((next) => {
  if (next !== 'online' || !props.t.waitingForConnection.value) return
  if (mode.value === 'translate' && props.t.sourceText.value.trim()) runTranslate()
  else props.t.waitingForConnection.value = false
})
onUnmounted(stopWatching)

// Recent translations kept on this phone, shown while offline (matching
// what's typed, if anything).
const recentOnPhone = computed(() =>
  !isOnline.value && mode.value === 'translate' && !resultFirst.value ? searchRecent(props.t.sourceText.value, 'text', 20) : [],
)

function openSaved(item) {
  keepTarget = item.targetLang !== props.t.targetLang.value
  props.t.showSaved(item)
  editing.value = false
  window.scrollTo({ top: 0, behavior: 'smooth' })
}

function savedWhen(at) {
  const days = Math.floor((Date.now() - at) / 86400000)
  if (days < 1) return 'today'
  if (days === 1) return 'yesterday'
  if (days < 30) return `${days} days ago`
  return new Date(at).toLocaleDateString()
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
      <h2 class="view-title">Text</h2>
      <button class="history-btn" @click="emit('open-history')" aria-label="View history">
        <svg viewBox="0 0 24 24" width="21" height="21" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
          <path d="M3 12a9 9 0 1 0 3-6.7M3 4v5h5" />
          <path d="M12 8v4l3 2" />
        </svg>
      </button>
    </header>

    <div class="mode-switch" role="tablist" aria-label="Mode">
      <button role="tab" :aria-selected="mode === 'translate'" :class="{ on: mode === 'translate' }" @click="mode = 'translate'">Translate</button>
      <button role="tab" :aria-selected="mode === 'check'" :class="{ on: mode === 'check' }" @click="mode = 'check'">Check my sentence</button>
    </div>

    <CheckPanel v-if="mode === 'check'" :t="t" :dictation="dictation" />

    <div v-else class="scroll">
      <LanguageBar
        :source-lang="t.sourceLang.value"
        :target-lang="t.targetLang.value"
        auto-warning="Auto-detect works well for full sentences, but can misread short phrases or mixed-language text. If you know the language, selecting it directly is more reliable."
        @update:source-lang="t.sourceLang.value = $event"
        @update:target-lang="t.targetLang.value = $event"
        @swap="t.swapLanguages"
      />

      <!-- Editing: settings + full input -->
      <template v-if="!resultFirst">
        <div class="settings-row">
          <SettingSelect v-if="!travel" v-model="t.context.value" />
          <FormalitySelect v-model="t.formality.value" />
        </div>

        <div ref="inputWrap">
          <TranslateInput
            v-model="t.sourceText.value"
            :is-recording="dictation.isRecording.value"
            :is-connecting="dictation.isConnecting.value"
            :is-transcribing="dictation.isTranscribing.value"
            @mic="dictation.toggle"
          />
        </div>

        <p v-if="dictation.errorMessage.value" class="error" role="alert">
          {{ dictation.errorMessage.value }}
        </p>

        <p v-if="t.waitingForConnection.value && t.sourceText.value.trim()" class="waiting">
          <span class="waiting-dot" aria-hidden="true"></span>
          Will translate as soon as the connection is back.
        </p>

        <section v-if="recentOnPhone.length" class="recent">
          <h4 class="recent-title">{{ t.sourceText.value.trim() ? 'Matching on this phone' : 'Recent on this phone' }}</h4>
          <button v-for="item in recentOnPhone" :key="item.at" class="recent-item" @click="openSaved(item)">
            <span class="recent-translated">{{ item.translated }}</span>
            <span class="recent-source">{{ item.source }}</span>
            <span class="recent-meta">{{ labelFor(item.sourceLang) || 'Detected' }} → {{ labelFor(item.targetLang) }}</span>
          </button>
        </section>
      </template>

      <!-- Result first: the translation leads, the source follows -->
      <template v-else>
        <div class="result-hero">
          <OutputCard
            :label="labelFor(t.targetLang.value)"
            :text="t.translatedText.value"
            :is-loading="t.isLoading.value"
            placeholder="Translation appears here"
            :lang="t.targetLang.value"
            :lookup-lang="t.resultSourceLang.value"
            :terms="t.glossaryTerms.value"
            :context="t.context.value"
            large
          />
        </div>

        <ResultTools
          v-if="t.translatedText.value && !t.isLoading.value && t.resultSourceLang.value"
          :source="t.sourceText.value"
          :translated="t.translatedText.value"
          :source-lang="t.resultSourceLang.value"
          :target-lang="t.targetLang.value"
          :context="t.context.value"
        />

        <button class="source-strip" @click="edit()" aria-label="Edit the original text">
          <span class="source-meta">
            {{ labelFor(t.resultSourceLang.value) || 'Original' }}
            <span v-if="t.context.value !== 'General'" class="source-setting">· {{ t.context.value }}</span>
            <span v-if="t.formality.value !== 'auto'" class="source-setting">· {{ t.formality.value }}</span>
          </span>
          <span class="source-text">{{ t.sourceText.value }}</span>
          <span class="source-edit" aria-hidden="true">
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M4 20h4L19 9l-4-4L4 16z" /><path d="M13.5 6.5l4 4" />
            </svg>
          </span>
        </button>

        <p v-if="t.examplesUsed.value && !t.isLoading.value && !travel" class="examples-note">
          Guided by {{ t.examplesUsed.value }} similar past translation{{ t.examplesUsed.value > 1 ? 's' : '' }}
        </p>

        <p v-if="t.fromDevice.value && !t.isLoading.value" class="device-note">
          Saved on this phone · translated {{ savedWhen(t.fromDevice.value) }}
        </p>

        <VerifyBar
          v-if="t.translatedText.value && !t.isLoading.value && !t.fromDevice.value && !travel"
          :record-id="t.recordId.value"
          :text="t.translatedText.value"
          :verified="t.verified.value"
          :from-memory="t.fromMemory.value"
          :from-glossary="t.fromGlossary.value"
          :from-verified-memory="t.fromVerifiedMemory.value"
          @updated="t.applyRecordUpdate"
        />

        <OutputCard
          v-if="t.translatorNotes.value && !t.isLoading.value"
          label="Translator's notes"
          :text="t.translatorNotes.value"
          muted
        />

        <CautionNote
          v-if="t.context.value === 'Medical' && t.translatedText.value && !t.isLoading.value"
          text="Medical setting: machine translation can be wrong. For a diagnosis, medicines or consent, use a professional interpreter."
        />

        <p v-if="t.detectedLang.value && !t.isLoading.value" class="detected">
          Detected: {{ labelFor(t.detectedLang.value) }}
          <span v-if="t.detectedLangCandidates.value[0]" class="detected-pct">
            ({{ Math.round(t.detectedLangCandidates.value[0].confidence * 100) }}%)
          </span>
          <span v-if="alternateLangs.length" class="detected-alt">
            · also considered:
            <span v-for="(c, i) in alternateLangs" :key="c.lang">
              {{ labelFor(c.lang) }} ({{ Math.round(c.confidence * 100) }}%){{ i < alternateLangs.length - 1 ? ',' : '' }}
            </span>
          </span>
        </p>
      </template>

      <!-- While a translation is queued for the connection, the banner and
           the "will translate" note already say what's wrong. -->
      <p v-if="t.errorMessage.value && !t.waitingForConnection.value" class="error" role="alert">
        {{ t.errorMessage.value }}
      </p>
    </div>

    <footer v-if="mode === 'translate'" class="footer">
      <button v-if="!resultFirst" class="translate-btn" @click="runTranslate" :disabled="t.isLoading.value">
        {{ t.isLoading.value ? 'Translating…' : 'Translate' }}
      </button>
      <!-- Editing the source: tap its strip (pencil) above. -->
      <button v-else class="translate-btn" @click="edit({ clear: true })" :disabled="t.isLoading.value">New translation</button>
    </footer>
  </div>
</template>

<style scoped>
.view {
  display: flex;
  flex-direction: column;
  min-height: calc(100dvh - var(--tabbar-h, 0px));
}

.view-header {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 14px 0 18px;
}

.back-btn,
.history-btn {
  background: none;
  border: none;
  color: var(--text);
  cursor: pointer;
  padding: 0;
  display: grid;
  place-items: center;
}

.history-btn {
  color: var(--text-muted);
}

.view-title {
  flex: 1;
  font-family: var(--font-display);
  font-size: 21px;
  font-weight: 600;
  margin: 0;
}

.scroll {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding-bottom: 12px;
}

.waiting {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: -4px 0 0 4px;
  font-size: 13px;
  color: #e0b341;
}

.waiting-dot {
  width: 8px;
  height: 8px;
  border-radius: 999px;
  background: currentColor;
  animation: blink 1.4s ease-in-out infinite;
}

@keyframes blink {
  50% { opacity: 0.3; }
}

.device-note {
  margin: -4px 0 0 4px;
  font-size: 12.5px;
  color: var(--text-muted);
}

.recent {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.recent-title {
  font-family: var(--font-display);
  font-size: 12.5px;
  font-weight: 700;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--text-muted);
  margin: 4px 0 0;
}

.recent-item {
  display: flex;
  flex-direction: column;
  gap: 2px;
  text-align: left;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 10px 12px;
  color: var(--text);
  font-family: var(--font-body);
  cursor: pointer;
}

.recent-translated {
  font-size: 15px;
  font-weight: 600;
}

.recent-source {
  font-size: 13px;
  color: var(--text-muted);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.recent-meta {
  font-size: 11.5px;
  color: var(--text-placeholder);
}

.mode-switch {
  display: flex;
  background: var(--pill);
  border: 1px solid var(--border);
  border-radius: 999px;
  padding: 3px;
  margin: -6px 0 14px;
}

.mode-switch button {
  flex: 1;
  background: none;
  border: none;
  border-radius: 999px;
  padding: 8px 10px;
  font-size: 13.5px;
  font-weight: 600;
  color: var(--text-muted);
  cursor: pointer;
  font-family: var(--font-body);
}

.mode-switch button.on {
  background: var(--accent);
  color: var(--accent-text);
}

.settings-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

.examples-note {
  font-size: 12.5px;
  color: var(--text-muted);
  margin: -6px 0 0 4px;
}

.detected {
  font-size: 13px;
  color: var(--text-muted);
  margin: -4px 0 0 4px;
}

.detected-pct {
  opacity: 0.8;
}

.detected-alt {
  opacity: 0.7;
}

.error {
  color: var(--danger);
  font-size: 14px;
  margin: 0 0 0 4px;
}

.footer {
  position: sticky;
  bottom: var(--tabbar-h, 0px);
  padding: 12px 0 24px;
  background: linear-gradient(to top, var(--bg) 62%, transparent);
}

.translate-btn {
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

.result-hero {
  animation: rise 0.28s ease;
}

@keyframes rise {
  from { opacity: 0; transform: translateY(8px); }
  to { opacity: 1; transform: none; }
}

.source-strip {
  display: grid;
  grid-template-columns: 1fr auto;
  gap: 2px 12px;
  width: 100%;
  text-align: left;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 16px;
  padding: 12px 14px;
  color: var(--text);
  font-family: var(--font-body);
  cursor: pointer;
}

.source-meta {
  grid-column: 1;
  font-size: 11.5px;
  font-weight: 600;
  letter-spacing: 0.05em;
  text-transform: uppercase;
  color: var(--text-muted);
}

.source-setting {
  text-transform: none;
  letter-spacing: 0;
  font-weight: 500;
}

.source-text {
  grid-column: 1;
  font-size: 15px;
  line-height: 1.45;
  color: var(--text-muted);
  white-space: pre-wrap;
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.source-edit {
  grid-column: 2;
  grid-row: 1 / span 2;
  align-self: center;
  color: var(--text-muted);
}

.translate-btn:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}
</style>

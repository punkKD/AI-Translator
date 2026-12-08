<script setup>
import { computed, onMounted } from 'vue'
import LanguageBar from '../components/LanguageBar.vue'
import TranslateInput from '../components/TranslateInput.vue'
import OutputCard from '../components/OutputCard.vue'
import VerifyBar from '../components/VerifyBar.vue'
import SettingSelect from '../components/SettingSelect.vue'
import FormalitySelect from '../components/FormalitySelect.vue'
import ResultTools from '../components/ResultTools.vue'
import { useDictation } from '../composables/useDictation'
import { labelFor } from '../constants/languages'

const props = defineProps({
  // The shared translate state, passed down from App.vue
  t: { type: Object, required: true },
  initialText: { type: String, default: '' },
})

const emit = defineEmits(['back', 'navigate', 'open-history'])

// Mic dictates straight into the text box in this view -- it does not
// navigate to the realtime interpreter.
const dictation = useDictation(props.t)

// Alternatives past the top pick, filtered to ones actually worth showing --
// a candidate under 3% confidence is noise, not a real second guess.
const alternateLangs = computed(() =>
  props.t.detectedLangCandidates.value.slice(1).filter((c) => c.confidence >= 0.03),
)

onMounted(() => {
  if (props.initialText) {
    props.t.sourceText.value = props.initialText
  }
})

async function runTranslate() {
  await props.t.translate()
  // Every translation is already logged server-side (storage.py), which is
  // what the History page reads from -- no separate local bookkeeping
  // needed here anymore.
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

    <div class="scroll">
      <LanguageBar
        :source-lang="t.sourceLang.value"
        :target-lang="t.targetLang.value"
        auto-warning="Auto-detect works well for full sentences, but can misread short phrases or mixed-language text. If you know the language, selecting it directly is more reliable."
        @update:source-lang="t.sourceLang.value = $event"
        @update:target-lang="t.targetLang.value = $event"
        @swap="t.swapLanguages"
      />

      <div class="settings-row">
        <SettingSelect v-model="t.context.value" />
        <FormalitySelect v-model="t.formality.value" />
      </div>

      <TranslateInput
        v-model="t.sourceText.value"
        :is-recording="dictation.isRecording.value"
        :is-connecting="dictation.isConnecting.value"
        :is-transcribing="dictation.isTranscribing.value"
        @mic="dictation.toggle"
      />

      <p v-if="dictation.errorMessage.value" class="error" role="alert">
        {{ dictation.errorMessage.value }}
      </p>

      <OutputCard
        label="Translation"
        :text="t.translatedText.value"
        :is-loading="t.isLoading.value"
        placeholder="Translation appears here"
        :lang="t.targetLang.value"
        :lookup-lang="t.resultSourceLang.value"
        :terms="t.glossaryTerms.value"
        :context="t.context.value"
      />

      <p v-if="t.examplesUsed.value && !t.isLoading.value" class="examples-note">
        Guided by {{ t.examplesUsed.value }} similar past translation{{ t.examplesUsed.value > 1 ? 's' : '' }}
      </p>

      <ResultTools
        v-if="t.translatedText.value && !t.isLoading.value && t.resultSourceLang.value"
        :source="t.sourceText.value"
        :translated="t.translatedText.value"
        :source-lang="t.resultSourceLang.value"
        :target-lang="t.targetLang.value"
        :context="t.context.value"
      />

      <VerifyBar
        v-if="t.translatedText.value && !t.isLoading.value"
        :record-id="t.recordId.value"
        :text="t.translatedText.value"
        :verified="t.verified.value"
        :from-memory="t.fromMemory.value"
        :from-glossary="t.fromGlossary.value"
        :from-verified-memory="t.fromVerifiedMemory.value"
        @updated="t.applyRecordUpdate"
      />

      <OutputCard
        v-if="t.translatorNotes.value || t.isLoading.value"
        label="Translator's notes"
        :text="t.translatorNotes.value"
        :is-loading="t.isLoading.value"
        placeholder="Notes appear here"
        muted
      />

      <p v-if="t.detectedLang.value" class="detected">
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

      <p v-if="t.errorMessage.value" class="error" role="alert">
        {{ t.errorMessage.value }}
      </p>
    </div>

    <footer class="footer">
      <button class="translate-btn" @click="runTranslate" :disabled="t.isLoading.value">
        {{ t.isLoading.value ? 'Translating…' : 'Translate' }}
      </button>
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

.translate-btn:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}
</style>

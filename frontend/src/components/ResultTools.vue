<script setup>
import { computed, ref, watch } from 'vue'
import { canSpeak, speak } from '../lib/speech'
import { canRomanize, romanize } from '../lib/romanize'
import { quickTranslate } from '../lib/quickTranslate'
import { usePhrasebook } from '../composables/usePhrasebook'
import { showText } from '../composables/useShow'
import { labelFor } from '../constants/languages'

/**
 * Actions under a translation: read aloud, pronunciation guide, save to
 * the phrasebook, and a back-translation check ("does it still mean what I
 * wrote?") for languages you can't read.
 */
const props = defineProps({
  source: { type: String, required: true },
  translated: { type: String, required: true },
  sourceLang: { type: String, required: true }, // resolved, never "auto"
  targetLang: { type: String, required: true },
  context: { type: String, default: 'General' },
})

const phrasebook = usePhrasebook()
const entry = computed(() => ({
  source: props.source,
  translated: props.translated,
  sourceLang: props.sourceLang,
  targetLang: props.targetLang,
}))
const saved = computed(() => phrasebook.isSaved(entry.value))

const pronunciation = ref('')
const showPronunciation = ref(false)
const backText = ref('')
const backLoading = ref(false)
const backError = ref('')

watch(
  () => props.translated,
  () => {
    pronunciation.value = ''
    showPronunciation.value = false
    backText.value = ''
    backError.value = ''
  },
)

async function togglePronunciation() {
  showPronunciation.value = !showPronunciation.value
  if (showPronunciation.value && !pronunciation.value) {
    pronunciation.value = await romanize(props.translated, props.targetLang)
  }
}

async function checkMeaning() {
  if (backText.value) {
    backText.value = ''
    return
  }
  backLoading.value = true
  backError.value = ''
  try {
    const data = await quickTranslate(props.translated, props.targetLang, props.sourceLang, { context: props.context })
    backText.value = data.translated_text
  } catch (err) {
    backError.value = err.message
  } finally {
    backLoading.value = false
  }
}
</script>

<template>
  <div class="tools">
    <div class="row">
      <button class="tool" @click="showText(translated, targetLang, source)">
        <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5" />
        </svg>
        Show
      </button>
      <button v-if="canSpeak()" class="tool" @click="speak(translated, targetLang)">
        <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <path d="M11 5L6 9H3v6h3l5 4z" /><path d="M15.5 8.5a5 5 0 0 1 0 7M18.5 5.5a9 9 0 0 1 0 13" />
        </svg>
        Listen
      </button>
      <button v-if="canRomanize(targetLang)" class="tool" :class="{ on: showPronunciation }" @click="togglePronunciation">
        Aa Pronounce
      </button>
      <button class="tool" :class="{ on: Boolean(backText) }" :disabled="backLoading" @click="checkMeaning">
        {{ backLoading ? 'Checking…' : '⇄ Check meaning' }}
      </button>
      <button class="tool" :class="{ on: saved }" @click="phrasebook.toggle(entry)" :aria-pressed="saved">
        {{ saved ? '★ Saved' : '☆ Save' }}
      </button>
    </div>

    <p v-if="showPronunciation && pronunciation" class="extra">
      <span class="extra-label">Pronunciation{{ targetLang === 'ko' ? ' (approx.)' : '' }}</span>
      {{ pronunciation }}
    </p>
    <p v-if="backText" class="extra">
      <span class="extra-label">Back in {{ labelFor(sourceLang) }}</span>
      {{ backText }}
    </p>
    <p v-if="backError" class="extra error">{{ backError }}</p>
  </div>
</template>

<style scoped>
.tools {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.tool {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  background: var(--pill);
  border: 1px solid var(--border);
  color: var(--text-muted);
  font-size: 13px;
  font-weight: 500;
  padding: 7px 12px;
  border-radius: 999px;
  cursor: pointer;
}

.tool.on {
  color: var(--accent);
  border-color: var(--accent);
}

.tool:disabled {
  opacity: 0.6;
}

.extra {
  margin: 0;
  padding: 10px 12px;
  background: var(--surface-alt);
  border: 1px solid var(--border);
  border-radius: 12px;
  font-size: 15px;
  line-height: 1.5;
  white-space: pre-wrap;
}

.extra-label {
  display: block;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--text-muted);
  margin-bottom: 4px;
}

.error {
  color: var(--danger);
}
</style>

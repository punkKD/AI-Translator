import { ref, computed } from 'vue'
import { useDeviceId } from './useDeviceId'

/**
 * Holds all translate state + the API call.
 * Extracted from App.vue so any view or component can use the same logic
 * without duplicating the fetch handling.
 */
export function useTranslate() {
  const deviceId = useDeviceId()
  const sourceLang = ref('auto')
  const targetLang = ref('en')
  const sourceText = ref('')
  // Conversation/document setting -- "General" lets the AI decide the tone,
  // or a preset/custom value like "Restaurant" nudges the register.
  const context = ref('General')
  // 'auto' follows the source's register; 'formal' / 'casual' force one.
  const formality = ref('auto')

  const detectedLang = ref('')
  // Ranked alternatives from the same detection call, most likely first --
  // includes the top pick (duplicated with detectedLang above) so the UI
  // can render the whole list uniformly without special-casing entry 0.
  const detectedLangCandidates = ref([])
  const translatedText = ref('')
  const translatorNotes = ref('')
  // Where this result came from, and the history record behind it (what
  // the Correct/Edit controls update).
  const recordId = ref(null)
  const fromMemory = ref(false)
  const fromGlossary = ref(false)
  const verified = ref(false)
  const fromVerifiedMemory = ref(false)
  // Glossary rules that shaped the result ([{term, translation, scope}])
  // and how many similar past translations the AI was shown.
  const glossaryTerms = ref([])
  const examplesUsed = ref(0)
  // The language the current result was translated FROM, never 'auto'.
  const resultSourceLang = computed(() =>
    sourceLang.value !== 'auto' ? sourceLang.value : detectedLang.value || '',
  )

  const isLoading = ref(false)
  const errorMessage = ref('')

  function swapLanguages() {
    if (sourceLang.value === 'auto') return
    ;[sourceLang.value, targetLang.value] = [targetLang.value, sourceLang.value]
    ;[sourceText.value, translatedText.value] = [translatedText.value, sourceText.value]
    clearResultMeta() // the swapped-in text is no longer that record's translation
  }

  function reset() {
    sourceText.value = ''
    detectedLang.value = ''
    detectedLangCandidates.value = []
    translatedText.value = ''
    translatorNotes.value = ''
    errorMessage.value = ''
    clearResultMeta()
  }

  function clearResultMeta() {
    recordId.value = null
    fromMemory.value = false
    fromGlossary.value = false
    verified.value = false
    fromVerifiedMemory.value = false
    glossaryTerms.value = []
    examplesUsed.value = 0
  }

  /** Apply a record returned by PATCH /translate/history/text/{id}. */
  function applyRecordUpdate(record) {
    translatedText.value = record.translated_text ?? translatedText.value
    verified.value = Boolean(record.verified)
  }

  async function translate({ audioId = null, preview = false } = {}) {
    errorMessage.value = ''

    if (!sourceText.value.trim()) {
      errorMessage.value = 'Type something to translate.'
      return null
    }

    isLoading.value = true
    translatedText.value = ''
    translatorNotes.value = ''
    clearResultMeta()

    try {
      const res = await fetch('/translate/text', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          source_text: sourceText.value,
          source_lang: sourceLang.value,
          target_lang: targetLang.value,
          context: context.value,
          formality: formality.value,
          audio_id: audioId,
          device_id: deviceId,
          preview,
        }),
      })

      if (!res.ok) {
        const body = await res.json().catch(() => ({}))
        throw new Error(body.detail || 'Translation failed.')
      }

      const data = await res.json()
      detectedLang.value = data.detected_lang ?? ''
      detectedLangCandidates.value = data.detected_lang_candidates ?? []
      translatedText.value = data.translated_text ?? ''
      translatorNotes.value = data.translator_notes ?? ''
      recordId.value = data.record_id ?? null
      fromMemory.value = Boolean(data.from_memory)
      fromGlossary.value = Boolean(data.from_glossary)
      verified.value = Boolean(data.verified)
      fromVerifiedMemory.value = Boolean(data.from_verified_memory)
      glossaryTerms.value = data.glossary_terms ?? []
      examplesUsed.value = data.examples_used ?? 0

      return {
        sourceText: sourceText.value,
        translatedText: translatedText.value,
      }
    } catch (err) {
      errorMessage.value = err.message || 'Something went wrong. Try again.'
      return null
    } finally {
      isLoading.value = false
    }
  }

  return {
    sourceLang,
    targetLang,
    sourceText,
    context,
    formality,
    glossaryTerms,
    examplesUsed,
    resultSourceLang,
    detectedLang,
    detectedLangCandidates,
    translatedText,
    translatorNotes,
    recordId,
    fromMemory,
    fromGlossary,
    verified,
    fromVerifiedMemory,
    applyRecordUpdate,
    isLoading,
    errorMessage,
    translate,
    swapLanguages,
    reset,
  }
}

import { ref, computed } from 'vue'
import { useDeviceId } from './useDeviceId'
import { remember, recall } from '../lib/recentStore'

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
  // Answered from the phone's own copy (no connection): the time it was
  // originally translated, else null.
  const fromDevice = ref(null)
  // Couldn't reach the server and nothing was saved for this text: the
  // Text screen retries by itself once the connection is back.
  const waitingForConnection = ref(false)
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
    fromDevice.value = null
    waitingForConnection.value = false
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
      remember({
        source: sourceText.value,
        translated: translatedText.value,
        notes: translatorNotes.value,
        sourceLang: detectedLang.value || sourceLang.value,
        requestedSourceLang: sourceLang.value,
        targetLang: targetLang.value,
        context: context.value,
        formality: formality.value,
      })

      return {
        sourceText: sourceText.value,
        translatedText: translatedText.value,
      }
    } catch (err) {
      if (err.offline) {
        const saved = recall({
          source: sourceText.value,
          requestedSourceLang: sourceLang.value,
          targetLang: targetLang.value,
          context: context.value,
          formality: formality.value,
        })
        if (saved) {
          showSaved(saved)
          return { sourceText: sourceText.value, translatedText: translatedText.value }
        }
        waitingForConnection.value = err.kind !== 'timeout'
      }
      errorMessage.value = err.message || 'Something went wrong. Try again.'
      return null
    } finally {
      isLoading.value = false
    }
  }

  /** Show a translation from the phone's own copy (recentStore). */
  function showSaved(saved) {
    clearResultMeta()
    errorMessage.value = ''
    sourceText.value = saved.source
    targetLang.value = saved.targetLang
    translatedText.value = saved.translated
    translatorNotes.value = saved.notes || ''
    detectedLang.value = saved.sourceLang || ''
    detectedLangCandidates.value = []
    fromDevice.value = saved.at || Date.now()
  }

  return {
    sourceLang,
    targetLang,
    sourceText,
    context,
    formality,
    glossaryTerms,
    examplesUsed,
    fromDevice,
    waitingForConnection,
    showSaved,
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

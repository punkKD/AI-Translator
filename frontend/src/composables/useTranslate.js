import { ref } from 'vue'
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

  const detectedLang = ref('')
  // Ranked alternatives from the same detection call, most likely first --
  // includes the top pick (duplicated with detectedLang above) so the UI
  // can render the whole list uniformly without special-casing entry 0.
  const detectedLangCandidates = ref([])
  const translatedText = ref('')
  const translatorNotes = ref('')

  const isLoading = ref(false)
  const errorMessage = ref('')

  function swapLanguages() {
    if (sourceLang.value === 'auto') return
    ;[sourceLang.value, targetLang.value] = [targetLang.value, sourceLang.value]
    ;[sourceText.value, translatedText.value] = [translatedText.value, sourceText.value]
  }

  function reset() {
    sourceText.value = ''
    detectedLang.value = ''
    detectedLangCandidates.value = []
    translatedText.value = ''
    translatorNotes.value = ''
    errorMessage.value = ''
  }

  async function translate({ audioId = null } = {}) {
    errorMessage.value = ''

    if (!sourceText.value.trim()) {
      errorMessage.value = 'Type something to translate.'
      return null
    }

    isLoading.value = true
    translatedText.value = ''
    translatorNotes.value = ''

    try {
      const res = await fetch('/translate/text', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          source_text: sourceText.value,
          source_lang: sourceLang.value,
          target_lang: targetLang.value,
          context: context.value,
          audio_id: audioId,
          device_id: deviceId,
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
    detectedLang,
    detectedLangCandidates,
    translatedText,
    translatorNotes,
    isLoading,
    errorMessage,
    translate,
    swapLanguages,
    reset,
  }
}

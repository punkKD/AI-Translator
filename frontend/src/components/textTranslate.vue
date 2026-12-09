<script setup>
import { ref } from 'vue'
import { apiError } from '../lib/apiError'

const LANGUAGES = [
  { code: 'auto', label: 'Detect' },
{ code: 'en', label: 'English' },
{ code: 'fr', label: 'French' },
{ code: 'es', label: 'Spanish' },
{ code: 'it', label: 'Italian' },
{ code: 'de', label: 'German' },
{ code: 'pt', label: 'Portuguese' },
{ code: 'ja', label: 'Japanese' },
{ code: 'ko', label: 'Korean' },
{ code: 'zh', label: 'Chinese' },
{ code: 'ar', label: 'Arabic' },
{ code: 'ru', label: 'Russian' },
{ code: 'pl', label: 'Polish' },
{ code: 'tr', label: 'Turkish' },
{ code: 'vi', label: 'Vietnamese' },
{ code: 'nl', label: 'Dutch' },
{ code: 'cs', label: 'Czech' },
{ code: 'id', label: 'Indonesian' },
{ code: 'uk', label: 'Ukrainian' },
{ code: 'ro', label: 'Romanian' },
{ code: 'el', label: 'Greek' },
{ code: 'hi', label: 'Hindi' },
{ code: 'he', label: 'Hebrew' },
{ code: 'fa', label: 'Persian' },
]

const sourceLang = ref('auto')
const targetLang = ref('en')
const sourceText = ref('')
const outputLanguage = ref('')
const outputTranslatedText = ref('')
const outputTranslatorNotes= ref('')
const isLoading = ref(false)
const errorMessage = ref('')

function swapLanguages() {
  if (sourceLang.value === 'auto') return
  ;[sourceLang.value, targetLang.value] = [targetLang.value, sourceLang.value]
  ;[sourceText.value, outputTranslatedText.value] = [outputTranslatedText.value, sourceText.value]
}

async function translate() {
  errorMessage.value = ''

  if (!sourceText.value.trim()) {
    errorMessage.value = 'Type something to translate.'
    return
  }

  isLoading.value = true
  outputTranslatedText.value = ''

  try {
    const res = await fetch('/translate/text', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        source_text: sourceText.value,
        source_lang: sourceLang.value,
        target_lang: targetLang.value,
      }),
    })

    if (!res.ok) {
      throw await apiError(res, 'Translation failed. Please try again.')
    }

    const data = await res.json()
    outputLanguage.value = data.detected_lang
    outputTranslatedText.value = data.translated_text
    outputTranslatorNotes.value = data.translator_notes
    console.log('Translation successful:', data)
  } catch (err) {
    errorMessage.value = err.message || 'Something went wrong. Try again.'
  } finally {
    isLoading.value = false
  }
}

function copyOutput() {
  if (!outputTranslatedText.value) return
  navigator.clipboard?.writeText(outputTranslatedText.value)
}
</script>
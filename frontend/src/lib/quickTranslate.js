import { useDeviceId } from '../composables/useDeviceId'
import { remember, recall } from './recentStore'

/**
 * Fast, notes-free translation (DeepL first, short Cohere prompt as
 * fallback). preview: true keeps it out of History and translation memory
 * -- used for word lookups and the back-translation check.
 */
export async function quickTranslate(text, sourceLang, targetLang, { context = 'General', formality = 'auto', preview = true, audioId = null } = {}) {
  // Word lookups and meaning checks are kept on the phone, so a word
  // looked up once can be looked up again offline.
  const query = { source: text, requestedSourceLang: sourceLang || 'auto', targetLang, context, formality }
  let res
  try {
    res = await fetch('/translate/text', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        source_text: text,
        source_lang: sourceLang || 'auto',
        target_lang: targetLang,
        context,
        formality,
        mode: 'fast',
        preview,
        audio_id: audioId,
        device_id: useDeviceId(),
      }),
    })
  } catch (err) {
    const saved = err.offline && preview ? recall(query, 'word') : null
    if (saved) return { translated_text: saved.translated, detected_lang: saved.sourceLang, from_device: true }
    throw err
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    throw new Error(body.detail || 'Translation failed.')
  }
  const data = await res.json()
  if (preview && data.translated_text) {
    remember({ ...query, translated: data.translated_text, sourceLang: data.detected_lang || sourceLang }, 'word')
  }
  return data
}

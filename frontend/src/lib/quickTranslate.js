import { useDeviceId } from '../composables/useDeviceId'

/**
 * Fast, notes-free translation (DeepL first, short Cohere prompt as
 * fallback). preview: true keeps it out of History and translation memory
 * -- used for word lookups and the back-translation check.
 */
export async function quickTranslate(text, sourceLang, targetLang, { context = 'General', formality = 'auto', preview = true, audioId = null } = {}) {
  const res = await fetch('/translate/text', {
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
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    throw new Error(body.detail || 'Translation failed.')
  }
  return res.json()
}

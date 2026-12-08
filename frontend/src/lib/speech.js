// Read text aloud with the device's own text-to-speech voices. Works
// offline and costs nothing -- quality depends on the phone's installed
// voices (Android: Settings > Text-to-speech to add more).

const BCP47 = { en: 'en-US', zh: 'zh-CN', ko: 'ko-KR', ja: 'ja-JP', pt: 'pt-PT' }

export function canSpeak() {
  return typeof window !== 'undefined' && 'speechSynthesis' in window
}

export function speak(text, lang, { rate = 1 } = {}) {
  if (!canSpeak() || !text) return
  window.speechSynthesis.cancel() // never queue behind an older phrase
  const utterance = new SpeechSynthesisUtterance(text)
  utterance.lang = BCP47[lang] || lang
  utterance.rate = rate
  const voice = window.speechSynthesis
    .getVoices()
    .find((v) => v.lang?.toLowerCase().startsWith((lang || '').toLowerCase()))
  if (voice) utterance.voice = voice
  window.speechSynthesis.speak(utterance)
}

export function stopSpeaking() {
  if (canSpeak()) window.speechSynthesis.cancel()
}

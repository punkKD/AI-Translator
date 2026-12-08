import { remember, recall } from './recentStore'

/** The language explanations are shown in (shared with Check my sentence). */
export function homeLang() {
  return localStorage.getItem('kd-explain-lang') || 'en'
}

/**
 * Look up a tapped word: dictionary form + meaning in this sentence
 * (POST /translate/word). Every answer is kept on the phone -- it's the
 * "looked up" list in Saved > Words, and the offline fallback.
 */
export async function lookupWord({ word, lang = 'auto', explainLang = homeLang(), sentence = '' }) {
  const query = { source: word, requestedSourceLang: lang || 'auto', targetLang: explainLang, context: 'lookup', formality: 'auto' }
  let res
  try {
    res = await fetch('/translate/word', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ word, sentence, lang: lang || 'auto', explain_lang: explainLang }),
    })
  } catch (err) {
    const saved = err.offline ? recall(query, 'word') : null
    if (saved) return { ...fromSaved(saved), fromDevice: true }
    throw err
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    throw new Error(body.detail || 'Lookup failed.')
  }
  const data = await res.json()
  remember({
    ...query,
    translated: data.meaning,
    sourceLang: data.lang,
    lemma: data.lemma,
    pos: data.pos,
    note: data.note,
    otherMeanings: data.other_meanings,
    sentence,
  }, 'word')
  return {
    word,
    lang: data.lang,
    lemma: data.lemma,
    pos: data.pos,
    meaning: data.meaning,
    note: data.note,
    otherMeanings: data.other_meanings || [],
    basic: data.basic,
  }
}

function fromSaved(s) {
  return {
    word: s.source,
    lang: s.sourceLang,
    lemma: s.lemma || s.source,
    pos: s.pos || '',
    meaning: s.translated,
    note: s.note || '',
    otherMeanings: s.otherMeanings || [],
  }
}

export { fromSaved as lookupFromSaved }

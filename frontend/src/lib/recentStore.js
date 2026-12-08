import { ref } from 'vue'

/**
 * Translations kept on this phone so they still answer offline.
 *
 * Every successful translation is remembered here (newest first, capped),
 * separately from the server's History: History lives on the NAS and
 * needs the connection; this is the phone's own copy of what it has
 * already been told. Word lookups (tapping a word) are kept too, in a
 * separate, larger list, since that's what you look up again.
 *
 * Exact repeats only -- the same text, languages, setting and formality.
 * No guessing at "similar" sentences on the phone.
 */

// text: full translations. word: tapped words (the "looked up" list in
// Saved > Words). quick: other quick translations (meaning checks).
const KEYS = { text: 'kd-recent-translations', word: 'kd-word-lookups', quick: 'kd-recent-quick' }
const LIMITS = { text: 300, word: 600, quick: 300 }

function load(kind) {
  try {
    return JSON.parse(localStorage.getItem(KEYS[kind]) || '[]')
  } catch {
    return []
  }
}

const lists = { text: ref(load('text')), word: ref(load('word')), quick: ref(load('quick')) }
// The first version kept quick lookups under this key; it's superseded.
localStorage.removeItem('kd-recent-lookups')

function persist(kind) {
  try {
    localStorage.setItem(KEYS[kind], JSON.stringify(lists[kind].value))
  } catch {
    // Storage full: drop the older half and try once more.
    lists[kind].value = lists[kind].value.slice(0, Math.floor(LIMITS[kind] / 2))
    try {
      localStorage.setItem(KEYS[kind], JSON.stringify(lists[kind].value))
    } catch {
      // give up quietly -- this is a convenience copy
    }
  }
}

const norm = (s) => (s || '').trim().replace(/\s+/g, ' ')

function keyOf(e) {
  return [norm(e.source).toLowerCase(), e.requestedSourceLang || 'auto', e.targetLang, e.context || 'General', e.formality || 'auto'].join('|')
}

/**
 * entry: { source, translated, notes?, sourceLang (resolved),
 *          requestedSourceLang, targetLang, context, formality }
 */
export function remember(entry, kind = 'text') {
  if (!norm(entry.source) || !norm(entry.translated)) return
  const item = { ...entry, source: entry.source.trim(), at: Date.now() }
  const key = keyOf(item)
  const rest = lists[kind].value.filter((e) => keyOf(e) !== key)
  lists[kind].value = [item, ...rest].slice(0, LIMITS[kind])
  persist(kind)
}

/** The saved answer for exactly this request, or null. */
export function recall(query, kind = 'text') {
  const key = keyOf(query)
  const exact = lists[kind].value.find((e) => keyOf(e) === key)
  if (exact) return exact
  // "Detect" may have been used either time: match the text and target
  // alone when the source language wasn't pinned on one side.
  const text = norm(query.source).toLowerCase()
  return lists[kind].value.find((e) =>
    norm(e.source).toLowerCase() === text
    && e.targetLang === query.targetLang
    && (e.context || 'General') === (query.context || 'General')
    && (e.formality || 'auto') === (query.formality || 'auto')
    && (query.requestedSourceLang === 'auto' || e.requestedSourceLang === 'auto' || e.sourceLang === query.requestedSourceLang),
  ) || null
}

/** Newest first, optionally filtered by text on either side. */
export function search(filter = '', kind = 'text', limit = 30) {
  const q = norm(filter).toLowerCase()
  const all = lists[kind].value
  return (q ? all.filter((e) => e.source.toLowerCase().includes(q) || e.translated.toLowerCase().includes(q)) : all).slice(0, limit)
}

export function forget(entry, kind = 'text') {
  const key = keyOf(entry)
  lists[kind].value = lists[kind].value.filter((e) => keyOf(e) !== key)
  persist(kind)
}

export function useRecent(kind = 'text') {
  return lists[kind]
}

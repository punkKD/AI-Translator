import { ref } from 'vue'

/**
 * Words you chose to keep (★ in the word sheet), for review in
 * Saved > Words. On this phone only, like the phrasebook. Keyed by the
 * dictionary form, so 먹었어요 and 먹어요 are one word: 먹다.
 */
const KEY = 'kd-words'

function load() {
  try {
    return JSON.parse(localStorage.getItem(KEY) || '[]')
  } catch {
    return []
  }
}

const words = ref(load())

function persist() {
  localStorage.setItem(KEY, JSON.stringify(words.value))
}

window.addEventListener('storage', (e) => {
  if (e.key === KEY) words.value = load()
})

const keyOf = (w) => `${w.lang}|${(w.lemma || w.word).trim().toLowerCase()}`

export function useWordList() {
  function find(w) {
    return words.value.find((x) => keyOf(x) === keyOf(w))
  }

  /** w: { word, lemma, lang, meaning, meaningLang, pos, note, sentence } */
  function keep(row) {
    const { kept: _shown, ...w } = row // `kept` is a display flag, not data
    const existing = find(w)
    if (existing) {
      Object.assign(existing, { meaning: w.meaning, sentence: w.sentence || existing.sentence })
      persist()
      return existing
    }
    const item = { ...w, id: crypto.randomUUID?.() || String(Date.now()), savedAt: new Date().toISOString() }
    words.value = [item, ...words.value]
    persist()
    return item
  }

  function remove(id) {
    words.value = words.value.filter((w) => w.id !== id)
    persist()
  }

  function toggle(w) {
    const existing = find(w)
    if (existing) remove(existing.id)
    else keep(w)
  }

  return { words, isKept: (w) => Boolean(find(w)), keep, remove, toggle }
}

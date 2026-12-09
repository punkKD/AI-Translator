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

// For account sync (useAccount.js): the list itself, and replacing it.
export const wordsStore = {
  list: words,
  keyOf: (x) => keyOf(x),
  set(items) {
    words.value = items
    persist()
  },
}

function persist() {
  localStorage.setItem(KEY, JSON.stringify(words.value))
}

window.addEventListener('storage', (e) => {
  if (e.key === KEY) words.value = load()
})

// Flashcard spacing: after each "Got it" a word moves up a step and comes
// back that many days later; "Again" sends it back to the start.
const STEP_DAYS = [0, 1, 3, 7, 16, 35]
const DAY = 24 * 60 * 60 * 1000

export const isDue = (w, now = Date.now()) => !w.due || w.due <= now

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

  /** A flashcard answer: gotIt moves the word up a step, else back to 0. */
  function review(id, gotIt) {
    const w = words.value.find((x) => x.id === id)
    if (!w) return
    const step = gotIt ? Math.min((w.step || 0) + 1, STEP_DAYS.length - 1) : 0
    Object.assign(w, {
      step,
      due: gotIt ? Date.now() + STEP_DAYS[step] * DAY : Date.now(),
      reviews: (w.reviews || 0) + 1,
      lastReview: Date.now(),
    })
    words.value = [...words.value]
    persist()
  }

  return { words, isKept: (w) => Boolean(find(w)), keep, remove, toggle, review }
}

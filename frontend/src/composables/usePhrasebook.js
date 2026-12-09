import { ref } from 'vue'

// Saved phrases live on this device only (localStorage), so they're
// available offline -- the app shell is cached by the service worker, and
// read-aloud uses the phone's own voices.
const KEY = 'kd-phrasebook'

function load() {
  try {
    return JSON.parse(localStorage.getItem(KEY) || '[]')
  } catch {
    return []
  }
}

const phrases = ref(load())

// For account sync (useAccount.js): the list itself, and replacing it.
export const phrasesStore = {
  list: phrases,
  keyOf: (x) => keyOf(x),
  set(items) {
    phrases.value = items
    persist()
  },
}

function persist() {
  localStorage.setItem(KEY, JSON.stringify(phrases.value))
}

window.addEventListener('storage', (e) => {
  if (e.key === KEY) phrases.value = load()
})

function keyOf(p) {
  return `${p.sourceLang}|${p.targetLang}|${p.source.trim()}`
}

export function usePhrasebook() {
  function find(entry) {
    return phrases.value.find((p) => keyOf(p) === keyOf(entry))
  }

  function isSaved(entry) {
    return Boolean(entry.source && find(entry))
  }

  function save(entry) {
    const existing = find(entry)
    if (existing) {
      existing.translated = entry.translated // a newer/corrected translation wins
      persist()
      return existing
    }
    const item = { id: crypto.randomUUID?.() || String(Date.now()), savedAt: new Date().toISOString(), ...entry }
    phrases.value = [item, ...phrases.value]
    persist()
    return item
  }

  function remove(id) {
    phrases.value = phrases.value.filter((p) => p.id !== id)
    persist()
  }

  function toggle(entry) {
    const existing = find(entry)
    if (existing) remove(existing.id)
    else save(entry)
  }

  return { phrases, isSaved, save, remove, toggle }
}

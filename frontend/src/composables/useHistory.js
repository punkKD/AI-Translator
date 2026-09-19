import { ref } from 'vue'

const STORAGE_KEY = 'kd-translate-history'
const MAX_ENTRIES = 20

// Module-level ref so history is shared across every component that imports this.
const history = ref(load())

function load() {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_KEY) || '[]')
  } catch {
    return []
  }
}

function persist() {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(history.value))
  } catch {
    // Storage can be unavailable (private mode, quota) — history just won't persist.
  }
}

export function useHistory() {
  function addEntry(sourceText, translatedText) {
    if (!sourceText?.trim() || !translatedText?.trim()) return

    // Drop any existing identical source so the newest use floats to the top.
    history.value = [
      { sourceText, translatedText, at: Date.now() },
      ...history.value.filter((e) => e.sourceText !== sourceText),
    ].slice(0, MAX_ENTRIES)

    persist()
  }

  function clearHistory() {
    history.value = []
    persist()
  }

  return { history, addEntry, clearHistory }
}

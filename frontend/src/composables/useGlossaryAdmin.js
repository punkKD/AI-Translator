import { ref } from 'vue'

// The glossary PIN is kept for this browser session only, unless the user
// ticks "Remember on this phone" (then localStorage). Anyone holding the
// phone unlocked could then open the private glossary -- hence opt-in.
const SESSION_KEY = 'kd-glossary-pin'

function storedPin() {
  return sessionStorage.getItem(SESSION_KEY) || localStorage.getItem(SESSION_KEY) || ''
}

const pin = ref(storedPin())
const entries = ref([])
const isLoading = ref(false)
const errorMessage = ref('')

// A prefilled entry for the Glossary screen's form, set from elsewhere in
// the app (tapping a word in a translation -> "Add to glossary").
export const glossaryDraft = ref(null)

async function call(path, { method = 'GET', body, usePin = pin.value } = {}) {
  const res = await fetch(`/translate/glossary${path}`, {
    method,
    headers: { 'Content-Type': 'application/json', 'X-Admin-Pin': usePin },
    body: body ? JSON.stringify(body) : undefined,
  })
  const data = await res.json().catch(() => ({}))
  if (res.status === 401 && usePin === pin.value) lock() // stale or changed PIN
  if (!res.ok) {
    const detail = Array.isArray(data.detail) ? data.detail.map((d) => d.msg).join(', ') : data.detail
    throw new Error(detail || 'Something went wrong.')
  }
  return data
}

function lock() {
  pin.value = ''
  entries.value = []
  sessionStorage.removeItem(SESSION_KEY)
  localStorage.removeItem(SESSION_KEY)
}

export function useGlossaryAdmin() {
  async function unlock(candidate, remember) {
    await call('/unlock', { method: 'POST', usePin: candidate })
    pin.value = candidate
    ;(remember ? localStorage : sessionStorage).setItem(SESSION_KEY, candidate)
  }

  async function load() {
    isLoading.value = true
    errorMessage.value = ''
    try {
      entries.value = (await call('')).entries
    } catch (err) {
      errorMessage.value = err.message
    } finally {
      isLoading.value = false
    }
  }

  async function save(entry, id = null) {
    const saved = id
      ? await call(`/${id}`, { method: 'PUT', body: entry })
      : await call('', { method: 'POST', body: entry })
    entries.value = [...entries.value.filter((e) => e.id !== saved.id), saved].sort((a, b) =>
      a.term.localeCompare(b.term),
    )
    return saved
  }

  async function remove(id) {
    await call(`/${id}`, { method: 'DELETE' })
    entries.value = entries.value.filter((e) => e.id !== id)
  }

  return { pin, entries, isLoading, errorMessage, unlock, lock, load, save, remove }
}

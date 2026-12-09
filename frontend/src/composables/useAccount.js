import { computed, ref, watch } from 'vue'
import { useDeviceId } from './useDeviceId'
import { wordsStore } from './useWordList'
import { phrasesStore } from './usePhrasebook'

/**
 * The logged-in account, if any. Logging in is optional: without it the
 * app works as before and history belongs to this phone. With it, history,
 * saved words and saved phrases belong to the account and follow the
 * person to any phone they log in on.
 *
 * The login itself is an HttpOnly cookie the server sets, so nothing
 * secret is kept in localStorage; every request carries it automatically.
 */
const user = ref(null)
const setupNeeded = ref(false)
const loaded = ref(false)

const deviceId = useDeviceId()

async function api(path, { method = 'GET', body } = {}) {
  const res = await fetch(`/translate/auth${path}`, {
    method,
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    const detail = Array.isArray(data.detail) ? data.detail.map((d) => d.msg).join(', ') : data.detail
    const err = new Error(detail || "Couldn't reach the server. Try again.")
    err.status = res.status
    throw err
  }
  return data
}

// ------------------------------------------------ saved words and phrases --

const STORES = { words: wordsStore, phrases: phrasesStore }
// A change that couldn't be sent (offline) -- sent first next time.
const dirtyKey = (kind) => `kd-sync-dirty-${kind}`
const timers = {}
// What the server has, as last seen -- a change equal to it isn't sent back.
const synced = {}
const snapshot = (kind) => JSON.stringify(STORES[kind].list.value)

function setLocal(kind, items) {
  STORES[kind].set(items)
  synced[kind] = snapshot(kind)
}

async function push(kind) {
  try {
    const sent = snapshot(kind)
    await api(`/data/${kind}`, { method: 'PUT', body: { items: STORES[kind].list.value } })
    synced[kind] = sent
    localStorage.removeItem(dirtyKey(kind))
  } catch {
    localStorage.setItem(dirtyKey(kind), '1')
  }
}

/** merge: at login, keep what this phone had and add the account's. */
async function pull(kind, { merge = false } = {}) {
  const store = STORES[kind]
  const local = store.list.value
  if (!merge && localStorage.getItem(dirtyKey(kind))) return push(kind) // offline edits win
  let remote
  try {
    remote = await api(`/data/${kind}`)
  } catch {
    return
  }
  if (!merge) {
    if (remote.stored) setLocal(kind, remote.items)
    else if (local.length) await push(kind)
    return
  }
  const keys = new Set(remote.items.map(store.keyOf))
  const combined = [...remote.items, ...local.filter((x) => !keys.has(store.keyOf(x)))]
  setLocal(kind, combined)
  if (combined.length !== remote.items.length || !remote.stored) await push(kind)
}

for (const [kind, store] of Object.entries(STORES)) {
  watch(
    store.list,
    () => {
      if (!user.value || snapshot(kind) === synced[kind]) return
      clearTimeout(timers[kind])
      timers[kind] = setTimeout(() => push(kind), 800)
    },
    { deep: true },
  )
}

function syncAll(merge) {
  return Promise.all(Object.keys(STORES).map((kind) => pull(kind, { merge })))
}

// ------------------------------------------------------------- session --

async function refresh() {
  try {
    const data = await api('/me')
    user.value = data.user
    setupNeeded.value = data.setup_needed
    if (data.user) syncAll(false)
  } catch {
    // Offline: keep whatever we knew.
  } finally {
    loaded.value = true
  }
}

async function signedIn(data) {
  user.value = data.user
  setupNeeded.value = false
  await syncAll(true)
  return data
}

function clearLocalSaved() {
  for (const kind of Object.keys(STORES)) {
    localStorage.removeItem(dirtyKey(kind))
    setLocal(kind, [])
  }
}

refresh()

export function useAccount() {
  return {
    user,
    setupNeeded,
    loaded,
    isAdmin: computed(() => user.value?.role === 'admin'),
    canEditGlossary: computed(() => ['editor', 'admin'].includes(user.value?.role)),
    refresh,

    logIn: (username, password) => api('/login', { method: 'POST', body: { username, password, device_id: deviceId } }).then(signedIn),
    signUp: (code, username, password) =>
      api('/signup', { method: 'POST', body: { code, username, password, device_id: deviceId } }).then(signedIn),
    setUp: (pin, username, password) =>
      api('/setup', { method: 'POST', body: { pin, username, password, device_id: deviceId } }).then(signedIn),

    async logOut() {
      await Promise.all(Object.keys(STORES).map((kind) => (timers[kind] ? push(kind) : null)))
      await api('/logout', { method: 'POST' }).catch(() => {})
      user.value = null
      // The account's words and phrases stay in the account, not on this phone.
      clearLocalSaved()
    },

    changePassword: (current, next) => api('/password', { method: 'POST', body: { current, new: next } }),

    async deleteAccount(password) {
      const result = await api('/delete-account', { method: 'POST', body: { password } })
      user.value = null
      clearLocalSaved()
      return result
    },

    // Admin
    listUsers: () => api('/users').then((d) => d.users),
    updateUser: (id, changes) => api(`/users/${id}`, { method: 'PATCH', body: changes }),
    resetPassword: (id) => api(`/users/${id}/reset-password`, { method: 'POST' }).then((d) => d.password),
    createInvite: (role, label) => api('/invites', { method: 'POST', body: { role, label } }),
    listInvites: () => api('/invites').then((d) => d.invites),
    revokeInvite: (id) => api(`/invites/${id}`, { method: 'DELETE' }),
  }
}

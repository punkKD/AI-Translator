import { ref, computed } from 'vue'

/**
 * Can the app reach its server right now?
 *
 *   online       -- requests are getting through
 *   offline      -- the phone has no network at all
 *   unreachable  -- there is a network, but the translator server (the NAS,
 *                   over Wi-Fi or Tailscale) isn't answering
 *
 * Every request to the server goes through the fetch wrapper installed
 * below, so the status comes from real traffic: a failed request flips it,
 * and while it's not online a light health check runs every few seconds
 * until the server answers again.
 *
 * The wrapper also turns the browser's bare "Failed to fetch" into a
 * plain-language error (with err.offline = true so callers can fall back
 * to what's saved on the phone), and gives quick text requests a time
 * limit so a weak signal can't leave a spinner running forever.
 */

const status = ref(typeof navigator !== 'undefined' && navigator.onLine === false ? 'offline' : 'online')
const lastChecked = ref(0)
const listeners = new Set()

const API = /^\/(translate|dishes|detect-regions|currency-rate)(\/|\?|$)/
const HEALTH = '/translate/health'
// Short requests only: image scans and documents can legitimately take a
// minute or more, so they get no time limit here.
const TIME_LIMITS = [
  [/^\/translate\/text$/, 40000],
  [/^\/translate\/check$/, 60000],
  [/^\/currency-rate/, 10000],
]
const POLL_MS = 8000

let nativeFetch = null
let pollTimer = null

function setStatus(next) {
  if (status.value === next) return
  const was = status.value
  status.value = next
  if (next === 'online') stopPolling()
  else startPolling()
  for (const fn of listeners) fn(next, was)
}

function pathOf(input) {
  try {
    const url = new URL(typeof input === 'string' ? input : input.url, location.origin)
    return url.origin === location.origin ? url.pathname : null
  } catch {
    return null
  }
}

export class ConnectionError extends Error {
  constructor(message, kind) {
    super(message)
    this.offline = true
    this.kind = kind
  }
}

function connectionError(timedOut) {
  if (navigator.onLine === false) {
    return new ConnectionError("You're offline. Saved phrases and recent translations still work.", 'offline')
  }
  if (timedOut) {
    return new ConnectionError('The server took too long to answer. The signal may be weak; try again.', 'timeout')
  }
  return new ConnectionError("Can't reach your translator server. Check Wi-Fi or mobile data, and that Tailscale is on.", 'unreachable')
}

export function installConnectionMonitor() {
  if (nativeFetch) return
  nativeFetch = window.fetch.bind(window)

  window.fetch = async (input, init = {}) => {
    const path = pathOf(input)
    if (!path || !API.test(path)) return nativeFetch(input, init)

    let signal = init.signal
    const limit = TIME_LIMITS.find(([re]) => re.test(path))?.[1]
    if (!signal && limit && typeof AbortSignal.timeout === 'function') {
      signal = AbortSignal.timeout(limit)
    }

    try {
      const res = await nativeFetch(input, { ...init, signal })
      // 502-504 come from the proxy (Caddy / Tailscale) when the app
      // container behind it is down: the server, not the request, failed.
      // (The glossary's own 503 means "editing switched off", not down.)
      if ([502, 503, 504].includes(res.status) && !path.startsWith('/translate/glossary')) {
        setStatus('unreachable')
      } else {
        setStatus('online')
      }
      return res
    } catch (err) {
      if (err?.name === 'AbortError') throw err // the caller cancelled it
      const timedOut = err?.name === 'TimeoutError' // our time limit
      if (!timedOut) setStatus(navigator.onLine === false ? 'offline' : 'unreachable')
      throw connectionError(timedOut)
    }
  }

  window.addEventListener('offline', () => setStatus('offline'))
  window.addEventListener('online', () => checkNow())
  // Coming back to the app (unlocking the phone) is a good moment to re-check.
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible' && status.value !== 'online') checkNow()
  })
}

/** One health check; resolves to true when the server answered. */
export async function checkNow() {
  lastChecked.value = Date.now()
  if (navigator.onLine === false) {
    setStatus('offline')
    return false
  }
  try {
    const res = await nativeFetch(`${HEALTH}?t=${Date.now()}`, {
      cache: 'no-store',
      signal: typeof AbortSignal.timeout === 'function' ? AbortSignal.timeout(5000) : undefined,
    })
    setStatus(res.ok ? 'online' : 'unreachable')
    return res.ok
  } catch {
    setStatus(navigator.onLine === false ? 'offline' : 'unreachable')
    return false
  }
}

function startPolling() {
  if (pollTimer) return
  pollTimer = setInterval(() => {
    if (document.visibilityState === 'visible') checkNow()
  }, POLL_MS)
}

function stopPolling() {
  clearInterval(pollTimer)
  pollTimer = null
}

/** Run fn(next, previous) whenever the status changes; returns an unsubscribe. */
export function onConnectionChange(fn) {
  listeners.add(fn)
  return () => listeners.delete(fn)
}

export function useConnection() {
  return {
    status,
    isOnline: computed(() => status.value === 'online'),
    lastChecked,
    checkNow,
  }
}

const STORAGE_KEY = 'kd-translate-device-id'

/**
 * A persistent identifier for THIS browser/device, generated once and
 * kept in localStorage. Sent with every translate/history request so the
 * backend can scope History pages to "what this device did" rather than
 * showing every device's history mixed together.
 *
 * This is deliberately NOT an account system -- no login, no server-side
 * identity, nothing to authenticate. It's a device fingerprint, not a
 * security boundary: clearing browser data or using a different browser
 * resets it (starting a "new" device with empty history), and there's
 * nothing stopping someone from reading this value out of localStorage and
 * reusing it elsewhere if they specifically wanted to impersonate a
 * device. That's an acceptable tradeoff for "keep my history separate
 * from other people casually using the same app" -- if you ever need a
 * real security boundary (untrusted parties who might deliberately try to
 * access each other's data), this needs replacing with actual user
 * accounts and server-side authentication instead.
 */
function loadOrCreateDeviceId() {
  try {
    const existing = localStorage.getItem(STORAGE_KEY)
    if (existing) return existing

    const fresh = crypto.randomUUID()
    localStorage.setItem(STORAGE_KEY, fresh)
    return fresh
  } catch {
    // localStorage unavailable (private browsing, quota, etc). Fall back to
    // a per-session id that won't persist across reloads -- degrades to
    // "this tab's history doesn't mix with others right now" rather than
    // failing outright.
    return crypto.randomUUID()
  }
}

// Module-level singleton: generated once per page load, shared by every
// component/composable that imports this, rather than each call site
// potentially generating its own id.
const deviceId = loadOrCreateDeviceId()

export function useDeviceId() {
  return deviceId
}

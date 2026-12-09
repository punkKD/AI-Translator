/**
 * The error to show for a failed (non-2xx) response from the server.
 *
 * The server sends a short, plain message in `detail`. This also covers
 * the cases where it doesn't: a proxy's HTML error page when the server is
 * down or restarting, a form-validation list (FastAPI's 422), or a long
 * technical message from an older server version.
 */
const TECHNICAL = /headers:|status_code|traceback|exception|errno|\{.*:.*\}/i

export async function apiError(res, fallback = 'Something went wrong. Please try again.') {
  const body = await res.json().catch(() => ({}))
  const detail = typeof body.detail === 'string' ? body.detail.trim() : ''
  if (detail && detail.length <= 300 && !TECHNICAL.test(detail)) return new Error(detail)

  if ([502, 503, 504].includes(res.status)) {
    return new Error("Your translator server isn't answering right now. It may be restarting; try again in a minute.")
  }
  if (res.status === 413) return new Error("That's too large to send.")
  if (res.status === 429) return new Error('Too many requests at once. Wait a moment and try again.')
  if (res.status === 422) return new Error("Something in that request wasn't valid. Reload the app and try again.")
  return new Error(fallback)
}

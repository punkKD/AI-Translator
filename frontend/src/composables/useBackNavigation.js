import { watch, onBeforeUnmount } from 'vue'

/**
 * Makes the phone/browser Back button (and Android's back gesture, and
 * iOS swipe-back in the installed PWA) step back through the app instead
 * of leaving it.
 *
 * The app has no router -- screens, detail pages and bottom sheets are all
 * plain reactive state. Each of those registers a "layer" here. Opening a
 * layer pushes one browser-history entry carrying its depth; pressing Back
 * fires popstate, and every layer deeper than the entry being returned to
 * is closed (top first) via its close() callback.
 *
 * Closing a layer from inside the app (an on-screen back arrow, tapping a
 * sheet's backdrop) removes it -- and anything opened on top of it -- and
 * rewinds history by the same number of entries, so the browser's history
 * never drifts out of step with what's on screen.
 */

const stack = [] // layers, bottom -> top: { close }

let installed = false

function install() {
  if (installed || typeof window === 'undefined') return
  installed = true
  history.replaceState({ ...(history.state || {}), kdDepth: 0 }, '')

  window.addEventListener('popstate', (event) => {
    const depth = event.state?.kdDepth ?? 0
    // Back: close every layer above the entry we landed on, top first.
    while (stack.length > depth) {
      const layer = stack.pop()
      if (!layer.dead) layer.close()
    }
    popDeadLayers()
    // Landed on an entry that doesn't match what's open (dead layers just
    // skipped, or Forward into a layer that no longer exists) -- move to
    // the entry that matches the current screen.
    if (depth !== stack.length) history.go(stack.length - depth)
  })
}

function popDeadLayers() {
  while (stack.length && stack[stack.length - 1].dead) stack.pop()
}

/** Opens a layer; close() runs when the user presses Back. Returns a handle for dismissLayer(). */
export function pushLayer(close) {
  install()
  const layer = { close }
  stack.push(layer)
  history.pushState({ ...(history.state || {}), kdDepth: stack.length }, '')
  return layer
}

/**
 * The app closed this layer itself. If it's on top, drop its history
 * entry. If something newer is open above it (e.g. History -> "reuse"
 * opened the text screen while a record's detail was showing), it's only
 * marked dead -- removing it would shift the depth of every layer above --
 * and is skipped silently once Back reaches it.
 */
export function dismissLayer(layer) {
  const index = stack.indexOf(layer)
  if (index === -1) return // already closed by Back
  if (index < stack.length - 1) {
    layer.dead = true
    return
  }
  const before = stack.length
  stack.pop()
  popDeadLayers()
  history.go(stack.length - before)
}

/**
 * For on-screen back arrows: behaves exactly like the device Back button
 * when there's an app layer to close; otherwise runs fallback() (so the
 * arrow never navigates out of the app).
 */
export function goBack(fallback) {
  if (stack.length) history.back()
  else fallback?.()
}

/**
 * Ties a layer to a piece of state. isOpen is a getter; close() must make
 * it return false again. Example:
 *   useBackLayer(() => showCart.value, () => { showCart.value = false })
 */
export function useBackLayer(isOpen, close) {
  let layer = null

  watch(
    () => Boolean(isOpen()),
    (open) => {
      if (open && !layer) {
        layer = pushLayer(() => {
          layer = null
          close()
        })
      } else if (!open && layer) {
        const closing = layer
        layer = null
        dismissLayer(closing)
      }
    },
    { immediate: true },
  )

  onBeforeUnmount(() => {
    if (layer) {
      const closing = layer
      layer = null
      dismissLayer(closing)
    }
  })
}

import { ref, watch } from 'vue'

/**
 * Travel mode: the app as a tourist needs it. The tools for building and
 * checking the glossary (the setting selector, Verify, glossary links)
 * are hidden, and translation always uses the General setting -- so a
 * hidden custom setting can't quietly change what you get.
 *
 * On this phone only; switched on the Home screen.
 */
const KEY = 'kd-travel'
const travel = ref(localStorage.getItem(KEY) === '1')

watch(travel, (on) => {
  try {
    localStorage.setItem(KEY, on ? '1' : '0')
  } catch {
    // storage unavailable: still applies for this visit
  }
})

window.addEventListener('storage', (e) => {
  if (e.key === KEY) travel.value = e.newValue === '1'
})

export function useTravelMode() {
  return { travel, toggle: () => (travel.value = !travel.value) }
}

/** Keep a setting ref on General while travel mode is on. */
export function pinGeneral(contextRef) {
  watch(
    [travel, contextRef],
    () => {
      if (travel.value && contextRef.value !== 'General') contextRef.value = 'General'
    },
    { immediate: true },
  )
}

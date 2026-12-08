import { ref } from 'vue'

// Show mode: one translation, full screen, large -- to hold the phone up
// to someone (a shop counter, a taxi driver). Opened from anywhere via
// showText(); rendered once, by ShowOverlay in App.vue.
export const shown = ref(null) // { text, lang, original } | null

export function showText(text, lang, original = '') {
  if (text) shown.value = { text, lang, original }
}

export function closeShow() {
  shown.value = null
}

import { ref, watch } from 'vue'

const STORAGE_KEY = 'kd-translate-theme'

function systemPrefersLight() {
  return window.matchMedia?.('(prefers-color-scheme: light)').matches ?? false
}

function initialTheme() {
  const stored = localStorage.getItem(STORAGE_KEY)
  if (stored === 'light' || stored === 'dark') return stored
  // No explicit choice yet -- honor the device's system setting, defaulting
  // to dark (this app's primary designed identity) if that can't be read.
  return systemPrefersLight() ? 'light' : 'dark'
}

// Module-level so every component sharing this composable reads/writes the
// same theme state, rather than each call creating its own local ref.
const theme = ref(initialTheme())

function apply(value) {
  document.documentElement.setAttribute('data-theme', value)

  // Keep the browser chrome (Android status bar / task switcher color) in
  // sync with the active theme, not just the page content.
  const meta = document.querySelector('meta[name="theme-color"]')
  if (meta) meta.setAttribute('content', value === 'light' ? '#f6faf7' : '#0e1713')
}

// Apply immediately (not just inside a component's onMounted) so the
// correct theme is set before the app's first paint -- avoids a visible
// flash of dark-then-light or light-then-dark on load.
apply(theme.value)

watch(theme, (value) => {
  apply(value)
  try {
    localStorage.setItem(STORAGE_KEY, value)
  } catch {
    // Storage unavailable (private browsing, quota) -- theme still applies
    // for this session, it just won't persist to the next visit.
  }
})

export function useTheme() {
  function toggle() {
    theme.value = theme.value === 'dark' ? 'light' : 'dark'
  }

  function setTheme(value) {
    if (value === 'dark' || value === 'light') theme.value = value
  }

  return { theme, toggle, setTheme }
}

import { ref, onMounted } from 'vue'

/**
 * Wraps the `beforeinstallprompt` event so a real button in the UI can
 * trigger the native "Install app" dialog, instead of relying on the
 * browser's own banner (which Chrome on Android sometimes delays for
 * minutes, and which Safari/iOS never shows automatically at all).
 */
export function useInstallPrompt() {
  const canInstall = ref(false)
  const isInstalled = ref(false)
  // iOS never fires beforeinstallprompt -- Safari requires the manual
  // Share > Add to Home Screen flow, so the UI needs to show instructions
  // instead of a button there.
  const isIOS = ref(false)

  let deferredPrompt = null

  function checkStandalone() {
    isInstalled.value =
      window.matchMedia?.('(display-mode: standalone)').matches ||
      window.navigator.standalone === true // iOS Safari's own flag
  }

  onMounted(() => {
    checkStandalone()

    isIOS.value = /iphone|ipad|ipod/i.test(navigator.userAgent) && !window.MSStream

    window.addEventListener('beforeinstallprompt', (event) => {
      event.preventDefault()
      deferredPrompt = event
      canInstall.value = true
    })

    window.addEventListener('appinstalled', () => {
      isInstalled.value = true
      canInstall.value = false
      deferredPrompt = null
    })
  })

  async function promptInstall() {
    if (!deferredPrompt) return null

    deferredPrompt.prompt()
    const { outcome } = await deferredPrompt.userChoice // 'accepted' | 'dismissed'

    deferredPrompt = null
    canInstall.value = false
    return outcome
  }

  return { canInstall, isInstalled, isIOS, promptInstall }
}

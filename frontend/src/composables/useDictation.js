import { ref, onUnmounted } from 'vue'
import { createAudioSocket } from './audioSocket'
import { useDeviceId } from './useDeviceId'

/**
 * Drives the mic button inside TextTranslateView. Unlike RealtimeView, this
 * does NOT navigate away -- speech is transcribed straight into the existing
 * text box, and the existing /translate/text pipeline (full nuanced prompt +
 * translator's notes) handles translation, so nothing about how translation
 * works changes: this only automates typing + pressing Translate.
 *
 * Audio linking: the server now records dictation audio too (previously it
 * didn't record anything in dictation mode). When the mic is stopped, the
 * server finalizes that WAV and sends back {"type":"audio_saved","audio_id"}
 * once it's ready. stop() waits briefly for that id (or a safe timeout) and
 * attaches it to the FINAL translate() call only -- not the periodic 10s
 * preview calls made while still recording -- so the resulting Text History
 * entry gets a playable recording linked to it, matching how a normal
 * realtime session gets one.
 *
 * `t` is the shared useTranslate() instance from the parent view.
 */
export function useDictation(t) {
  const deviceId = useDeviceId()
  const isRecording = ref(false)
  const isConnecting = ref(false)
  // True while a transcript chunk has arrived but the mic is still warming
  // up / the socket is still starting -- drives the input box's spinner.
  const isTranscribing = ref(false)
  const errorMessage = ref('')

  let socketHandle = null
  let periodicTimer = null
  let baseText = '' // sourceText content that existed before recording started

  let lastAudioId = null
  // Resolved once the server's "audio_saved" message arrives; stop() awaits
  // this (with a timeout fallback) so it knows the id before translating.
  let pendingAudioResolve = null

  function handleMessage(event) {
    let msg
    try {
      msg = JSON.parse(event.data)
    } catch {
      return
    }

    switch (msg.type) {
      case 'ready':
        isConnecting.value = false
        break

      case 'speech_start':
        isTranscribing.value = true
        break

      case 'transcript': {
        // The server sends interim transcripts (final: false) every 10s
        // during a long utterance, then a final one for the same turn. Only
        // final text is committed to baseText; an interim one is shown
        // after it and replaced by the next update, so a long sentence
        // isn't appended twice.
        const joinTo = (base, text) => (base && !base.endsWith(' ') ? `${base} ${text}` : `${base}${text}`)
        if (msg.final === false) {
          t.sourceText.value = joinTo(baseText, msg.text)
        } else {
          baseText = joinTo(baseText, msg.text)
          t.sourceText.value = baseText
          isTranscribing.value = false
        }
        break
      }

      case 'audio_saved':
        lastAudioId = msg.audio_id
        pendingAudioResolve?.(msg.audio_id)
        pendingAudioResolve = null
        break

      case 'error':
        errorMessage.value = msg.message || 'Something went wrong.'
        break
    }
  }

  function handleError(message) {
    errorMessage.value = message
    isConnecting.value = false
  }

  function handleClose() {
    isRecording.value = false
    isConnecting.value = false
    isTranscribing.value = false
    stopPeriodicTranslate()
  }

  function startPeriodicTranslate() {
    stopPeriodicTranslate()
    // Every 10s while still recording: re-translate the full text so far,
    // replacing the previous translation. Matches the realtime behaviour.
    // No audio id attached here -- this is a preview, the recording isn't
    // finished yet.
    periodicTimer = setInterval(() => {
      if (t.sourceText.value.trim() && !t.isLoading.value) {
        // preview: not saved to history or translation memory -- only the
        // final translate() in stop() is.
        t.translate({ preview: true })
      }
    }, 10_000)
  }

  function stopPeriodicTranslate() {
    clearInterval(periodicTimer)
    periodicTimer = null
  }

  /** Resolves with the audio id once "audio_saved" arrives, or null if it
   * doesn't show up within timeoutMs (e.g. the clip was too short to keep --
   * the server silently skips sending audio_saved in that case, which is a
   * valid outcome, not an error). */
  function waitForAudioId(timeoutMs = 900) {
    return new Promise((resolve) => {
      const timer = setTimeout(() => {
        pendingAudioResolve = null
        resolve(null)
      }, timeoutMs)

      pendingAudioResolve = (id) => {
        clearTimeout(timer)
        resolve(id)
      }
    })
  }

  async function start() {
    errorMessage.value = ''
    isConnecting.value = true
    baseText = t.sourceText.value
    lastAudioId = null

    socketHandle = createAudioSocket({
      onMessage: handleMessage,
      onError: handleError,
      onClose: handleClose,
    })

    const ok = await socketHandle.start({
      source_lang: t.sourceLang.value,
      target_lang: t.targetLang.value,
      mode: 'dictation',
      device_id: deviceId,
    })

    if (ok) {
      isRecording.value = true
      startPeriodicTranslate()
    } else {
      isConnecting.value = false
    }
  }

  async function stop() {
    isRecording.value = false
    stopPeriodicTranslate()

    // Ask the server to stop, then wait briefly for it to tell us the
    // finished clip's id (createAudioSocket's own stop() sends the "stop"
    // message and closes the socket itself ~900ms later, giving the server
    // room to reply first).
    const audioPromise = waitForAudioId()
    socketHandle?.stop()
    const audioId = await audioPromise

    // Catch any trailing text that arrived after the last 10s tick, and
    // attach the recording to this one final translation.
    if (t.sourceText.value.trim()) {
      await t.translate({ audioId })
    }

    lastAudioId = null
  }

  function toggle() {
    if (isRecording.value) {
      stop()
    } else {
      start()
    }
  }

  onUnmounted(() => {
    socketHandle?.stop()
    stopPeriodicTranslate()
  })

  return { isRecording, isConnecting, isTranscribing, errorMessage, start, stop, toggle }
}

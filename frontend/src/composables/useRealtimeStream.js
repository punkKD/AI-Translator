import { ref, computed, onUnmounted } from 'vue'
import { createAudioSocket } from './audioSocket'
import { useDeviceId } from './useDeviceId'

/**
 * Manages the realtime interpretation session: mic capture, the WebSocket,
 * and the list of conversation turns.
 *
 * A turn's `translated` text is REPLACED in place as interim (final=false)
 * updates arrive every ~10s during a long utterance, then settles once
 * `final=true` arrives (silence closed the utterance). `pending` reflects
 * whether the CURRENT version shown has finished translating, not whether
 * the turn as a whole is done -- `finalized` tracks that separately, so the
 * UI can show "still speaking..." on a turn that already has a translation.
 */
export function useRealtimeStream() {
  const deviceId = useDeviceId()
  const isConnecting = ref(false)
  const isListening = ref(false)
  const isSpeaking = ref(false) // VAD says the user is mid-utterance
  const turns = ref([]) // { id, source, translated, detectedLang, langCandidates, pending, finalized }
  const errorMessage = ref('')

  let socketHandle = null
  let currentConfig = { source_lang: 'auto', target_lang: 'en', context: 'General' }

  const isActive = computed(() => isListening.value || isConnecting.value)

  function upsertTurn(id, patch) {
    const existing = turns.value.find((t) => t.id === id)
    // A slow interim (10s-mark) result can arrive after the final one for
    // the same turn; never let it overwrite the finished translation.
    if (existing?.finalized && patch.finalized === false) return
    if (existing) {
      Object.assign(existing, patch)
      turns.value = [...turns.value]
    } else {
      turns.value = [
        ...turns.value,
        { id, source: '', translated: '', langCandidates: [], pending: true, finalized: false, ...patch },
      ]
    }
  }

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
        isSpeaking.value = true
        // A fresh turn card appears the instant speech starts, showing its
        // own "still speaking" state rather than waiting for the first
        // transcript to arrive several seconds later.
        upsertTurn(msg.id, { pending: true, finalized: false })
        break

      case 'speech_end':
        isSpeaking.value = false
        break

      case 'transcript':
        upsertTurn(msg.id, {
          source: msg.text,
          detectedLang: msg.detected_lang,
          langCandidates: msg.lang_candidates ?? [],
          pending: true,
          finalized: msg.final,
        })
        break

      case 'translation':
        // Replaces the previous translation for this id whether this is an
        // interim (10s mark, still talking) or final (silence) result.
        upsertTurn(msg.id, {
          translated: msg.text,
          pending: false,
          finalized: msg.final,
        })
        break

      case 'error':
        errorMessage.value = msg.message || 'Something went wrong.'
        break
    }
  }

  function sendConfig(sourceLang, targetLang, context = 'General') {
    currentConfig = { source_lang: sourceLang, target_lang: targetLang, context, mode: 'interpret', device_id: deviceId }
    socketHandle?.send({ type: 'config', ...currentConfig })
  }

  // record: keep the audio in History (off unless switched on -- it's
  // other people's voices). The transcript is kept either way.
  async function start(sourceLang, targetLang, context = 'General', { record = false } = {}) {
    errorMessage.value = ''
    isConnecting.value = true
    currentConfig = { source_lang: sourceLang, target_lang: targetLang, context, mode: 'interpret', device_id: deviceId, record }

    socketHandle = createAudioSocket({
      onMessage: handleMessage,
      onError: (message) => {
        errorMessage.value = message
      },
      onClose: (manualStop) => {
        if (!manualStop && isListening.value) {
          errorMessage.value = 'Connection closed. Tap the mic to reconnect.'
        }
        isListening.value = false
        isConnecting.value = false
        isSpeaking.value = false
      },
    })

    const ok = await socketHandle.start(currentConfig)
    isListening.value = ok
    isConnecting.value = false
  }

  function stop() {
    socketHandle?.stop()
    isListening.value = false
    isSpeaking.value = false
  }

  function clearTurns() {
    turns.value = []
  }

  onUnmounted(stop)

  return {
    isConnecting,
    isListening,
    isSpeaking,
    isActive,
    turns,
    errorMessage,
    start,
    stop,
    sendConfig,
    clearTurns,
  }
}

import { ref, onUnmounted } from 'vue'
import { createAudioSocket } from './audioSocket'
import { useDeviceId } from './useDeviceId'
import { quickTranslate } from '../lib/quickTranslate'
import { speak, stopSpeaking } from '../lib/speech'

/**
 * Two-person, face-to-face conversation on one phone.
 *
 * Each person has their own half of the screen and their own mic button.
 * Tap to talk, tap again when done: the speech is transcribed on the
 * server (dictation mode, so the audio is kept for History), translated
 * with the fast path (DeepL first), shown on both halves and optionally
 * read aloud for the other person.
 *
 * Only one side listens at a time -- tapping the other side's mic stops
 * the current one first.
 */
export function useConversation({ context }) {
  const deviceId = useDeviceId()
  const langs = ref({ me: 'en', them: 'ko' })
  const turns = ref([]) // { id, side, original, translated, pending, error }
  const activeSide = ref(null) // 'me' | 'them' | null
  const isConnecting = ref(false)
  const interim = ref('')
  const errorMessage = ref('')
  const speakAloud = ref(true)

  let socket = null
  let transcript = ''
  let audioResolve = null

  const other = (side) => (side === 'me' ? 'them' : 'me')

  function handleMessage(event) {
    let msg
    try {
      msg = JSON.parse(event.data)
    } catch {
      return
    }
    if (msg.type === 'ready') isConnecting.value = false
    else if (msg.type === 'transcript') {
      if (msg.final === false) interim.value = msg.text
      else {
        transcript = transcript ? `${transcript} ${msg.text}` : msg.text
        interim.value = ''
      }
    } else if (msg.type === 'audio_saved') {
      audioResolve?.(msg.audio_id)
      audioResolve = null
    } else if (msg.type === 'error') errorMessage.value = msg.message || 'Something went wrong.'
  }

  async function start(side) {
    if (activeSide.value) await stop()
    errorMessage.value = ''
    transcript = ''
    interim.value = ''
    stopSpeaking() // don't transcribe the phone reading the last turn aloud
    isConnecting.value = true
    activeSide.value = side
    socket = createAudioSocket({
      onMessage: handleMessage,
      onError: (message) => {
        errorMessage.value = message
        isConnecting.value = false
      },
      onClose: () => {
        isConnecting.value = false
      },
    })
    const ok = await socket.start({
      source_lang: langs.value[side],
      target_lang: langs.value[other(side)],
      mode: 'dictation',
      device_id: deviceId,
    })
    if (!ok) {
      activeSide.value = null
      isConnecting.value = false
    }
  }

  function waitForAudioId(timeoutMs = 1200) {
    return new Promise((resolve) => {
      const timer = setTimeout(() => {
        audioResolve = null
        resolve(null)
      }, timeoutMs)
      audioResolve = (id) => {
        clearTimeout(timer)
        resolve(id)
      }
    })
  }

  async function stop() {
    const side = activeSide.value
    if (!side) return
    activeSide.value = null
    const audioPromise = waitForAudioId()
    socket?.stop()
    socket = null
    const audioId = await audioPromise
    // The last words can arrive with the stop -- include any interim tail.
    const text = [transcript, interim.value].filter(Boolean).join(' ').trim()
    interim.value = ''
    transcript = ''
    if (text) await translateTurn(side, text, audioId)
  }

  async function translateTurn(side, text, audioId = null) {
    const turn = { id: Date.now() + Math.random(), side, original: text, translated: '', pending: true, error: '' }
    turns.value = [...turns.value, turn]
    const target = langs.value[other(side)]
    try {
      const data = await quickTranslate(text, langs.value[side], target, {
        context: context.value,
        preview: false, // saved to History, with the recording attached
        audioId,
      })
      updateTurn(turn.id, { translated: data.translated_text, pending: false })
      if (speakAloud.value) speak(data.translated_text, target)
    } catch (err) {
      updateTurn(turn.id, { pending: false, error: err.message })
    }
  }

  function updateTurn(id, patch) {
    turns.value = turns.value.map((t) => (t.id === id ? { ...t, ...patch } : t))
  }

  function toggle(side) {
    if (activeSide.value === side) stop()
    else start(side)
  }

  function swap() {
    langs.value = { me: langs.value.them, them: langs.value.me }
  }

  function clear() {
    turns.value = []
  }

  onUnmounted(() => {
    socket?.stop()
    stopSpeaking()
  })

  return { langs, turns, activeSide, isConnecting, interim, errorMessage, speakAloud, toggle, stop, swap, clear, translateTurn }
}

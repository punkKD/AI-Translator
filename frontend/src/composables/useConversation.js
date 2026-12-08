import { ref, onUnmounted } from 'vue'
import { createAudioSocket } from './audioSocket'
import { useDeviceId } from './useDeviceId'
import { quickTranslate } from '../lib/quickTranslate'
import { speak, stopSpeaking } from '../lib/speech'
import { useVoiceRecording } from './useVoiceRecording'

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
 *
 * Listening help: every turn keeps its History record, so what the other
 * person said can be replayed in their own voice -- at normal speed or
 * slowed down -- with the phone's voice as the fallback.
 */
// readAloud(side): whether the translation of `side`'s turn is read out
// (with listening help on, you read their words yourself).
export function useConversation({ context, readAloud = () => true }) {
  const deviceId = useDeviceId()
  const { recordVoices } = useVoiceRecording()
  let recording = false // whether the current turn's audio is being kept
  const langs = ref({ me: 'en', them: 'ko' })
  // { id, side, lang, original, translated, recordId, pending, error }
  const turns = ref([])
  const activeSide = ref(null) // 'me' | 'them' | null
  const isConnecting = ref(false)
  const interim = ref('')
  const errorMessage = ref('')
  const speakAloud = ref(true)
  const playing = ref(null) // { id, slow } while a turn is being replayed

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
    stopPlayback() // don't transcribe the phone reading the last turn aloud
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
    recording = recordVoices.value
    const ok = await socket.start({
      source_lang: langs.value[side],
      target_lang: langs.value[other(side)],
      mode: 'dictation',
      device_id: deviceId,
      record: recording, // off unless switched on (other people's voices)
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
    const audioPromise = recording ? waitForAudioId() : Promise.resolve(null)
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
    const turn = { id: Date.now() + Math.random(), side, lang: langs.value[side], original: text, translated: '', recordId: null, hasAudio: Boolean(audioId), pending: true, error: '' }
    turns.value = [...turns.value, turn]
    const target = langs.value[other(side)]
    try {
      const data = await quickTranslate(text, langs.value[side], target, {
        context: context.value,
        preview: false, // saved to History, with the recording attached
        audioId,
      })
      updateTurn(turn.id, { translated: data.translated_text, recordId: data.record_id || null, pending: false })
      if (speakAloud.value && readAloud(side)) speak(data.translated_text, target)
    } catch (err) {
      updateTurn(turn.id, { pending: false, error: err.message })
    }
  }

  function updateTurn(id, patch) {
    turns.value = turns.value.map((t) => (t.id === id ? { ...t, ...patch } : t))
  }

  // ---- Replay -------------------------------------------------------------
  let player = null
  let replays = 0

  function stopPlayback() {
    if (player) {
      player.onended = player.onerror = null
      player.pause()
      player = null
    }
    stopSpeaking()
    playing.value = null
  }

  /** Replay what was said: their recording if there is one, else the
   * phone's voice. slow: 0.7x (the recording keeps its pitch). */
  function replay(turn, { slow = false } = {}) {
    const wasSame = playing.value?.id === turn.id && playing.value?.slow === slow
    stopPlayback()
    if (wasSame) return // second tap stops it
    const token = ++replays
    playing.value = { id: turn.id, slow, token }
    const current = () => playing.value?.token === token
    let fellBack = false
    const viaPhone = () => {
      if (!current() || fellBack) return // stopped / replaced, or already falling back
      fellBack = true
      player = null
      speak(turn.original, turn.lang, { rate: slow ? 0.65 : 1 })
      // The phone's voice has no reliable "ended" event everywhere: clear
      // the indicator after a rough reading time.
      const ms = Math.min(20000, 1200 + turn.original.length * (slow ? 160 : 100))
      setTimeout(() => {
        if (current()) playing.value = null
      }, ms)
    }
    if (!turn.recordId || !turn.hasAudio) return viaPhone() // no recording kept
    player = new Audio(`/translate/history/text/${turn.recordId}/audio?device_id=${encodeURIComponent(deviceId)}`)
    player.playbackRate = slow ? 0.7 : 1
    player.preservesPitch = true
    player.onended = () => {
      player = null
      if (current()) playing.value = null
    }
    player.onerror = viaPhone // no recording kept (too short) -> phone voice
    player.play().catch(viaPhone)
  }

  function toggle(side) {
    if (activeSide.value === side) stop()
    else start(side)
  }

  function swap() {
    langs.value = { me: langs.value.them, them: langs.value.me }
  }

  function clear() {
    stopPlayback()
    turns.value = []
  }

  onUnmounted(() => {
    socket?.stop()
    stopPlayback()
  })

  return {
    langs, turns, activeSide, isConnecting, interim, errorMessage, speakAloud, playing,
    toggle, stop, swap, clear, translateTurn, replay, stopPlayback,
  }
}

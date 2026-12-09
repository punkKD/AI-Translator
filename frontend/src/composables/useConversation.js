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
  const langs = ref({ me: 'en', them: 'ko' })
  // { id, side, lang, original, translated, recordId, pending, error }
  const turns = ref([])
  const activeSide = ref(null) // 'me' | 'them' | null
  const isConnecting = ref(false)
  const interim = ref('')
  // The side whose last words are still being transcribed after the tap.
  const finishing = ref(null)
  const errorMessage = ref('')
  const speakAloud = ref(true)
  const playing = ref(null) // { id, slow } while a turn is being replayed

  // The mic session in progress. Each tap gets its own, so one side's last
  // words can still be finishing while the other side already talks.
  let session = null

  const other = (side) => (side === 'me' ? 'them' : 'me')

  function handlerFor(state) {
    return (event) => {
      let msg
      try {
        msg = JSON.parse(event.data)
      } catch {
        return
      }
      const live = session === state
      if (msg.type === 'ready') {
        if (live) isConnecting.value = false
      } else if (msg.type === 'transcript') {
        if (msg.final === false) {
          state.interim = msg.text
          if (live) interim.value = msg.text
        } else {
          state.transcript = state.transcript ? `${state.transcript} ${msg.text}` : msg.text
          state.interim = ''
          if (live) interim.value = ''
        }
      } else if (msg.type === 'audio_saved') {
        state.audioId = msg.audio_id
      } else if (msg.type === 'error') errorMessage.value = msg.message || 'Something went wrong.'
    }
  }

  async function start(side) {
    if (activeSide.value) stop() // its last words finish in the background
    errorMessage.value = ''
    interim.value = ''
    stopPlayback() // don't transcribe the phone reading the last turn aloud
    isConnecting.value = true
    activeSide.value = side
    const state = { side, transcript: '', interim: '', audioId: null, recording: recordVoices.value, socket: null }
    session = state
    state.socket = createAudioSocket({
      onMessage: handlerFor(state),
      onError: (message) => {
        errorMessage.value = message
        isConnecting.value = false
      },
      onClose: () => {
        if (session === state) isConnecting.value = false
      },
    })
    const ok = await state.socket.start({
      source_lang: langs.value[side],
      target_lang: langs.value[other(side)],
      mode: 'dictation',
      device_id: deviceId,
      record: state.recording, // off unless switched on (other people's voices)
    })
    if (!ok && session === state) {
      session = null
      activeSide.value = null
      isConnecting.value = false
    }
  }

  async function stop() {
    const state = session
    if (!state || activeSide.value !== state.side) return
    session = null
    activeSide.value = null
    interim.value = ''
    finishing.value = state.side
    // Waits until the server has transcribed everything said, the last
    // words included (and saved the recording, if on).
    await state.socket.stop()
    if (finishing.value === state.side) finishing.value = null
    // Any interim tail is only left if the server didn't finish in time.
    const text = [state.transcript, state.interim].filter(Boolean).join(' ').trim()
    if (text) await translateTurn(state.side, text, state.recording ? state.audioId : null)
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
    session?.socket.stop()
    stopPlayback()
  })

  return {
    langs, turns, activeSide, isConnecting, interim, finishing, errorMessage, speakAloud, playing,
    toggle, stop, swap, clear, translateTurn, replay, stopPlayback,
  }
}

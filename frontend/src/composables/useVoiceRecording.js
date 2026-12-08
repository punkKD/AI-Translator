import { ref, watch } from 'vue'

/**
 * Whether Talk and Real-time keep the audio of what's said (in History).
 *
 * Off by default: those screens pick up other people's voices, and they
 * haven't agreed to be recorded. Transcripts and translations are still
 * kept either way; only the audio depends on this. (Text's mic records
 * just your own voice and isn't affected.)
 *
 * Turning it on asks once to confirm the other person agrees.
 */
const KEY = 'kd-record-voices'
const recordVoices = ref(localStorage.getItem(KEY) === '1')

watch(recordVoices, (on) => {
  try {
    localStorage.setItem(KEY, on ? '1' : '0')
  } catch {
    // storage unavailable: applies for this visit only
  }
})

function toggleRecording() {
  if (recordVoices.value) {
    recordVoices.value = false
    return
  }
  const ok = window.confirm(
    'Save voice recordings?\n\n'
    + 'The audio of everyone who speaks will be saved in History. '
    + 'Only turn this on if the people you are talking to agree to be recorded.',
  )
  if (ok) recordVoices.value = true
}

export function useVoiceRecording() {
  return { recordVoices, toggleRecording }
}

<script setup>
import TappableText from '../components/TappableText.vue'
import { ref, watch, onUnmounted, nextTick } from 'vue'
import LanguageBar from '../components/LanguageBar.vue'
import SettingSelect from '../components/SettingSelect.vue'
import { useVoiceRecording } from '../composables/useVoiceRecording'
import CautionNote from '../components/CautionNote.vue'
import { useTravelMode } from '../composables/useTravelMode'
import { useRealtimeStream } from '../composables/useRealtimeStream'
import { labelFor } from '../constants/languages'

const props = defineProps({
  t: { type: Object, required: true },
})

const emit = defineEmits(['back', 'open-history'])
const { travel } = useTravelMode()
const { recordVoices, toggleRecording } = useVoiceRecording()

const rt = useRealtimeStream()
const speakAloud = ref(false)
const scrollEl = ref(null)

// The strongest alternate language Whisper considered for this turn, if
// it's a close enough call to be worth showing (under 3% is just noise).
// Only the single best alternate, not the full top-3 -- the turn card is
// compact, unlike the text view's dedicated detected-language line.
function altLang(turn) {
  const candidates = turn.langCandidates || []
  const runnerUp = candidates[1]
  return runnerUp && runnerUp.confidence >= 0.03 ? runnerUp : null
}

// Push language/context changes to the server mid-session.
watch(
  () => [props.t.sourceLang.value, props.t.targetLang.value, props.t.context.value],
  ([source, target, context]) => rt.sendConfig(source, target, context),
)

// Keep the newest turn in view, and optionally read it out loud.
watch(
  () => rt.turns.value.map((turn) => turn.translated).join('|'),
  async () => {
    await nextTick()
    scrollEl.value?.scrollTo({ top: scrollEl.value.scrollHeight, behavior: 'smooth' })

    if (!speakAloud.value) return
    const latest = rt.turns.value[rt.turns.value.length - 1]
    if (latest && !latest.pending && latest.translated) {
      speak(latest.translated, props.t.targetLang.value)
    }
  },
)

function speak(text, lang) {
  if (!window.speechSynthesis) return
  const utterance = new SpeechSynthesisUtterance(text)
  utterance.lang = lang
  window.speechSynthesis.speak(utterance)
}

function toggle() {
  if (rt.isListening.value) {
    rt.stop()
  } else {
    rt.start(props.t.sourceLang.value, props.t.targetLang.value, props.t.context.value, { record: recordVoices.value })
  }
}

onUnmounted(() => {
  rt.stop()
  window.speechSynthesis?.cancel()
})
</script>

<template>
  <div class="view">
    <header class="view-header">
      <button class="icon-btn" @click="emit('back')" aria-label="Back">
        <svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <path d="M19 12H5M12 19l-7-7 7-7" />
        </svg>
      </button>
      <h2 class="view-title">Real-time interpretation</h2>
      <button class="icon-btn" @click="emit('open-history')" aria-label="View history">
        <svg viewBox="0 0 24 24" width="21" height="21" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
          <path d="M3 12a9 9 0 1 0 3-6.7M3 4v5h5" />
          <path d="M12 8v4l3 2" />
        </svg>
      </button>
      <button
        class="icon-btn"
        :class="{ on: speakAloud }"
        @click="speakAloud = !speakAloud"
        :aria-pressed="speakAloud"
        aria-label="Read translations aloud"
      >
        <svg viewBox="0 0 24 24" width="21" height="21" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round">
          <path d="M11 5 6 9H3v6h3l5 4V5z" />
          <path v-if="speakAloud" d="M16 8.5a5 5 0 0 1 0 7M19 6a8 8 0 0 1 0 12" />
          <path v-else d="M17 9.5l4 5M21 9.5l-4 5" />
        </svg>
      </button>
    </header>

    <div class="controls">
      <LanguageBar
        :source-lang="t.sourceLang.value"
        :target-lang="t.targetLang.value"
        auto-warning="Auto-detect can struggle with speech, especially short phrases, background noise, or quiet audio, and may default to English if it isn't confident. For more reliable results, choose your spoken language directly."
        @update:source-lang="t.sourceLang.value = $event"
        @update:target-lang="t.targetLang.value = $event"
        @swap="t.swapLanguages"
      />

      <SettingSelect v-if="!travel" v-model="t.context.value" />

      <button
        class="rec-toggle"
        :class="{ on: recordVoices }"
        :aria-pressed="recordVoices"
        :disabled="rt.isListening.value"
        @click="toggleRecording"
      >
        <span class="rec-dot" aria-hidden="true"></span>
        {{ recordVoices ? 'Saving the audio' : 'Audio not saved' }}
        <span class="rec-sub">{{ rt.isListening.value ? '· set before you start' : '· transcript is kept' }}</span>
      </button>
    </div>

    <CautionNote v-if="t.context.value === 'Medical'" class="med-caution" text="Medical setting: machine translation can be wrong. For a diagnosis, medicines or consent, use a professional interpreter." />

    <div class="stage" ref="scrollEl">
      <div v-if="!rt.turns.value.length" class="empty">
        <div class="empty-icon" aria-hidden="true">
          <svg viewBox="0 0 120 100" width="112" height="94" fill="currentColor">
            <path d="M46 8c-16 0-28 12-28 27 0 9 4 15 4 22 0 5-3 7-3 12 0 8 7 14 17 14h8v9l16-9h2c16 0 28-12 28-27V35C90 20 78 8 62 8z" opacity="0.25" />
            <circle cx="98" cy="30" r="16" opacity="0.35" />
            <path d="M94 24v12M100 21v18M106 25v10" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" fill="none" opacity="0.7" />
          </svg>
        </div>
        <p class="empty-text">Tap the mic at the bottom to start</p>
        <p class="empty-sub">Speech is transcribed and translated as you talk.</p>
      </div>

      <div v-else class="transcript">
        <article v-for="turn in rt.turns.value" :key="turn.id" class="turn" :class="{ ongoing: !turn.finalized }">
          <p class="turn-source">
            <TappableText v-if="turn.finalized" :text="turn.source" :lang="turn.detectedLang || 'auto'" :context="t.context.value" inline />
            <template v-else>{{ turn.source }}</template>
            <span v-if="turn.detectedLang" class="turn-lang">
              {{ labelFor(turn.detectedLang) }}
              <template v-if="turn.langCandidates?.[0]">{{ Math.round(turn.langCandidates[0].confidence * 100) }}%</template>
            </span>
            <span v-if="altLang(turn)" class="turn-lang-alt">
              also {{ labelFor(altLang(turn).lang) }} {{ Math.round(altLang(turn).confidence * 100) }}%
            </span>
          </p>
          <p class="turn-translated" :class="{ pending: turn.pending }">
            <span v-if="turn.pending" class="dots"><i></i><i></i><i></i></span>
            <template v-else>{{ turn.translated }}</template>
          </p>
          <!-- Shown while this turn is still being spoken -- the translation
               above will be replaced again if they keep talking past 10s. -->
          <p v-if="!turn.finalized && !turn.pending" class="turn-live-tag">
            <span class="live-dot" aria-hidden="true"></span> still speaking…
          </p>
        </article>
      </div>
    </div>

    <p v-if="rt.errorMessage.value" class="error" role="alert">{{ rt.errorMessage.value }}</p>

    <footer class="footer">
      <div class="status-row">
        <span class="status" :class="{ live: rt.isListening.value }">
          {{
            rt.isConnecting.value
              ? 'Connecting…'
              : rt.isListening.value
                ? rt.isSpeaking.value
                  ? 'Listening…'
                  : 'Ready — start speaking'
                : 'Tap to speak'
          }}
        </span>
        <button v-if="rt.turns.value.length" class="clear-btn" @click="rt.clearTurns">
          Clear
        </button>
      </div>

      <button
        class="mic-large"
        :class="{ live: rt.isListening.value, speaking: rt.isSpeaking.value }"
        @click="toggle"
        :disabled="rt.isConnecting.value"
        :aria-label="rt.isListening.value ? 'Stop' : 'Start listening'"
      >
        <svg viewBox="0 0 24 24" width="28" height="28" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">
          <path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3z" />
          <path d="M5 11a7 7 0 0 0 14 0" />
          <path d="M12 18v4" />
        </svg>
      </button>
    </footer>
  </div>
</template>

<style scoped>
.view {
  display: flex;
  flex-direction: column;
  height: 100dvh;
}

.view-header {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px 0 16px;
}

.view-title {
  flex: 1;
  font-family: var(--font-display);
  font-size: 18px;
  font-weight: 600;
  margin: 0;
}

.icon-btn {
  background: none;
  border: none;
  color: var(--text-muted);
  cursor: pointer;
  padding: 4px;
  display: grid;
  place-items: center;
  border-radius: 999px;
}

.icon-btn.on {
  color: var(--live);
}

.controls {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.stage {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 20px 0;
}

.empty {
  height: 100%;
  display: grid;
  place-content: center;
  justify-items: center;
  gap: 14px;
  text-align: center;
}

.empty-icon {
  color: var(--live);
  opacity: 0.55;
}

.empty-text {
  color: var(--text);
  font-size: 16px;
  font-weight: 600;
  margin: 0;
}

.empty-sub {
  color: var(--text-muted);
  font-size: 13.5px;
  margin: 0;
  max-width: 24ch;
  line-height: 1.5;
}

.transcript {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.turn {
  background: var(--surface-alt);
  border: 1px solid var(--border);
  border-radius: 16px;
  padding: 14px 16px;
  transition: border-color 0.2s ease;
}

.turn.ongoing {
  border-color: var(--live);
}

.turn-live-tag {
  display: flex;
  align-items: center;
  gap: 6px;
  margin: 8px 0 0;
  font-size: 12px;
  color: var(--live);
}

.live-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--live);
  animation: pulse 1.1s ease-in-out infinite;
}

.turn-source {
  font-size: 14.5px;
  color: var(--text-muted);
  margin: 0 0 8px;
  line-height: 1.45;
}

.turn-lang {
  display: inline-block;
  margin-left: 8px;
  font-size: 10.5px;
  font-weight: 600;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: var(--text-muted);
  background: var(--pill);
  padding: 2px 7px;
  border-radius: 999px;
  vertical-align: 2px;
}

.turn-lang-alt {
  display: inline-block;
  margin-left: 6px;
  font-size: 10px;
  font-style: italic;
  color: var(--text-placeholder);
  vertical-align: 2px;
}

.turn-translated {
  font-size: 18px;
  font-weight: 500;
  line-height: 1.5;
  margin: 0;
}

.dots {
  display: inline-flex;
  gap: 5px;
  align-items: center;
}

.dots i {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--live);
  animation: pulse 1.1s ease-in-out infinite;
}
.dots i:nth-child(2) { animation-delay: 0.15s; }
.dots i:nth-child(3) { animation-delay: 0.3s; }

@keyframes pulse {
  0%, 80%, 100% { opacity: 0.25; transform: scale(0.85); }
  40% { opacity: 1; transform: scale(1); }
}

.error {
  color: var(--danger);
  font-size: 13.5px;
  margin: 0 4px 8px;
  line-height: 1.5;
}

.footer {
  display: grid;
  justify-items: center;
  gap: 14px;
  padding: 12px 0 28px;
}

.status-row {
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  border-top: 1px solid var(--border);
  padding-top: 14px;
}

.status {
  font-size: 13.5px;
  font-weight: 500;
  color: var(--text-muted);
}

.status.live {
  color: var(--live);
}

.clear-btn {
  background: none;
  border: none;
  color: var(--text-muted);
  font-size: 13.5px;
  font-family: var(--font-body);
  cursor: pointer;
  padding: 0;
}

.mic-large {
  width: 70px;
  height: 70px;
  border-radius: 999px;
  border: none;
  background: var(--pill);
  color: var(--text);
  display: grid;
  place-items: center;
  cursor: pointer;
  transition: background 0.18s ease, color 0.18s ease;
}

.mic-large.live {
  background: var(--live);
  color: #0b1218;
}

.mic-large.speaking {
  animation: ripple 1.4s ease-out infinite;
}

.mic-large:disabled {
  opacity: 0.6;
  cursor: wait;
}

@keyframes ripple {
  0% { box-shadow: 0 0 0 0 rgba(var(--live-glow), 0.45); }
  70% { box-shadow: 0 0 0 20px rgba(var(--live-glow), 0); }
  100% { box-shadow: 0 0 0 0 rgba(var(--live-glow), 0); }
}
.rec-toggle {
  align-self: flex-start;
  display: inline-flex;
  align-items: center;
  gap: 7px;
  background: none;
  border: 1px solid var(--border);
  border-radius: 999px;
  padding: 6px 12px;
  color: var(--text-muted);
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}

.rec-toggle:disabled {
  opacity: 0.6;
  cursor: default;
}

.rec-toggle.on {
  color: var(--text);
  border-color: var(--danger);
}

.rec-dot {
  width: 9px;
  height: 9px;
  border-radius: 50%;
  border: 1.5px solid currentColor;
}

.rec-toggle.on .rec-dot {
  background: var(--danger);
  border-color: var(--danger);
}

.rec-sub {
  font-weight: 400;
  color: var(--text-placeholder);
}
.med-caution {
  margin-top: 12px;
}
</style>

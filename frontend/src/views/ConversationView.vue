<script setup>
import { computed, onMounted, ref, toRef, watch } from 'vue'
import { TARGET_LANGUAGES, labelFor } from '../constants/languages'
import { useConversation } from '../composables/useConversation'
import { speak } from '../lib/speech'
import TappableText from '../components/TappableText.vue'
import { useVoiceRecording } from '../composables/useVoiceRecording'

const props = defineProps({
  t: { type: Object, required: true },
})
const emit = defineEmits(['back'])
const { recordVoices, toggleRecording } = useVoiceRecording()

// Listening help, on YOUR half: what they said in their own words
// (tappable, replayable, slowed down), with the translation underneath --
// or hidden until you tap it, to test your ear first.
//   translation: translation only (as before)
//   both:        their words + the translation
//   ear:         their words; translation on tap
const SHOW_OPTIONS = [
  { value: 'both', label: 'Their words + translation' },
  { value: 'ear', label: 'Their words, translation on tap' },
  { value: 'translation', label: 'Translation only' },
]
const show = ref(localStorage.getItem('kd-talk-show') || 'both')
watch(show, (v) => localStorage.setItem('kd-talk-show', v))
const helping = computed(() => show.value !== 'translation')

const convo = useConversation({
  context: toRef(() => props.t.context.value),
  // Your words are always read out to them. Theirs are read to you only
  // in "Translation only" -- otherwise you're reading/listening yourself.
  readAloud: (side) => side === 'me' || show.value === 'translation',
})

onMounted(() => {
  // Start from the languages picked elsewhere in the app.
  const source = props.t.sourceLang.value
  convo.langs.value = {
    me: source && source !== 'auto' ? source : 'en',
    them: props.t.targetLang.value || 'ko',
  }
  if (convo.langs.value.me === convo.langs.value.them) convo.langs.value.them = convo.langs.value.me === 'en' ? 'ko' : 'en'
})

const revealed = ref(new Set())
function reveal(id) {
  revealed.value = new Set(revealed.value).add(id)
}
const translationShown = (id) => show.value === 'both' || revealed.value.has(id)
const isPlaying = (id, slow) => convo.playing.value?.id === id && convo.playing.value?.slow === slow

// Each half shows every turn in ITS person's language: what they said, or
// the translation of what the other person said. Newest first, since the
// newest line sits next to the mic button.
function linesFor(side) {
  return computed(() =>
    [...convo.turns.value].reverse().map((turn) => ({
      id: turn.id,
      turn,
      mine: turn.side === side,
      text: turn.side === side ? turn.original : turn.translated,
      pending: turn.side !== side && turn.pending,
      error: turn.side !== side ? turn.error : '',
    })),
  )
}
const meLines = linesFor('me')
const themLines = linesFor('them')

function micLabel(side) {
  if (convo.activeSide.value === side) return convo.isConnecting.value ? 'Starting…' : 'Tap when done'
  if (convo.finishing.value === side) return 'Finishing…'
  return `Speak ${labelFor(convo.langs.value[side])}`
}
</script>

<template>
  <div class="convo">
    <!-- Their half, rotated so it reads the right way up across the table. -->
    <section class="half them" :class="{ live: convo.activeSide.value === 'them' }">
      <div class="half-bar">
        <select v-model="convo.langs.value.them" class="lang" aria-label="Their language">
          <option v-for="l in TARGET_LANGUAGES" :key="l.code" :value="l.code">{{ l.label }}</option>
        </select>
        <span v-if="recordVoices" class="rec-badge"><span class="rec-dot"></span>Recording</span>
      </div>
      <div class="lines">
        <p v-if="convo.activeSide.value === 'them' && convo.interim.value" class="line mine interim">{{ convo.interim.value }}</p>
        <p
          v-for="line in themLines"
          :key="line.id"
          class="line"
          :class="{ mine: line.mine }"
          @click="!line.mine && line.text && speak(line.text, convo.langs.value.them)"
        >
          <span v-if="line.pending" class="dots">…</span>
          <span v-else-if="line.error" class="err">{{ line.error }}</span>
          <template v-else>{{ line.text }}</template>
        </p>
      </div>
      <button class="mic" :class="{ on: convo.activeSide.value === 'them' }" @click="convo.toggle('them')">
        <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">
          <path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3z" /><path d="M5 11a7 7 0 0 0 14 0" /><path d="M12 18v4" />
        </svg>
        {{ micLabel('them') }}
      </button>
    </section>

    <div class="middle">
      <button class="mid-btn" @click="convo.stop(); emit('back')" aria-label="Back">
        <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <path d="M19 12H5M12 19l-7-7 7-7" />
        </svg>
      </button>
      <button class="mid-btn" @click="convo.swap" aria-label="Swap languages">⇅</button>
      <button
        class="mid-btn"
        :class="{ on: convo.speakAloud.value }"
        :aria-pressed="convo.speakAloud.value"
        @click="convo.speakAloud.value = !convo.speakAloud.value"
      >
        {{ convo.speakAloud.value ? '🔊' : '🔇' }}
      </button>
      <button
        class="mid-btn rec"
        :class="{ on: recordVoices }"
        :aria-pressed="recordVoices"
        :aria-label="recordVoices ? 'Stop saving voice recordings' : 'Save voice recordings'"
        :title="recordVoices ? 'Saving voice recordings' : 'Voice recordings not saved'"
        @click="toggleRecording"
      ><span class="rec-dot"></span></button>
      <button class="mid-btn" :disabled="!convo.turns.value.length" @click="convo.clear" aria-label="Clear conversation">✕</button>
    </div>

    <section class="half me" :class="{ live: convo.activeSide.value === 'me' }">
      <div class="half-bar">
        <select v-model="convo.langs.value.me" class="lang" aria-label="Your language">
          <option v-for="l in TARGET_LANGUAGES" :key="l.code" :value="l.code">{{ l.label }}</option>
        </select>
        <select v-model="show" class="lang show" aria-label="What you see when they speak">
          <option v-for="o in SHOW_OPTIONS" :key="o.value" :value="o.value">{{ o.label }}</option>
        </select>
        <span v-if="recordVoices" class="rec-badge" title="Voice recordings are being saved"><span class="rec-dot"></span></span>
      </div>
      <div class="lines">
        <p v-if="convo.activeSide.value === 'me' && convo.interim.value" class="line mine interim">{{ convo.interim.value }}</p>
        <!-- Their words as they speak, live -->
        <p v-if="helping && convo.activeSide.value === 'them' && convo.interim.value" class="line heard interim">
          {{ convo.interim.value }}
        </p>
        <template v-for="line in meLines" :key="line.id">
          <div v-if="helping && !line.mine" class="line heard">
            <p class="said" :lang="line.turn.lang">
              <TappableText
                :text="line.turn.original"
                :lang="line.turn.lang"
                :explain-lang="convo.langs.value.me"
                inline
              />
            </p>
            <p v-if="line.pending" class="under"><span class="dots">…</span></p>
            <p v-else-if="line.error" class="under err">{{ line.error }}</p>
            <p v-else-if="translationShown(line.id)" class="under" @click="speak(line.text, convo.langs.value.me)">{{ line.text }}</p>
            <button v-else class="under reveal" @click="reveal(line.id)">Tap to see the translation</button>
            <div class="replay">
              <button class="chip" :class="{ on: isPlaying(line.id, false) }" @click="convo.replay(line.turn)">
                {{ isPlaying(line.id, false) ? '■ Stop' : '▶ Again' }}
              </button>
              <button class="chip" :class="{ on: isPlaying(line.id, true) }" @click="convo.replay(line.turn, { slow: true })">
                {{ isPlaying(line.id, true) ? '■ Stop' : '🐢 Slower' }}
              </button>
            </div>
          </div>
          <p
            v-else
            class="line"
            :class="{ mine: line.mine }"
            @click="!line.mine && line.text && speak(line.text, convo.langs.value.me)"
          >
            <span v-if="line.pending" class="dots">…</span>
            <span v-else-if="line.error" class="err">{{ line.error }}</span>
            <template v-else>{{ line.text }}</template>
          </p>
        </template>
      </div>
      <p v-if="convo.errorMessage.value" class="err" role="alert">{{ convo.errorMessage.value }}</p>
      <button class="mic" :class="{ on: convo.activeSide.value === 'me' }" @click="convo.toggle('me')">
        <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">
          <path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3z" /><path d="M5 11a7 7 0 0 0 14 0" /><path d="M12 18v4" />
        </svg>
        {{ micLabel('me') }}
      </button>
    </section>
  </div>
</template>

<style scoped>
.convo {
  display: flex;
  flex-direction: column;
  height: 100dvh;
  padding: 10px 0;
  gap: 8px;
}

.half {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 20px;
  transition: border-color 0.2s;
}

.half.them {
  transform: rotate(180deg);
}

.half.live {
  border-color: var(--live);
  box-shadow: 0 0 0 3px rgba(var(--live-glow), 0.18);
}

.half-bar {
  display: flex;
  gap: 8px;
  min-width: 0;
}

.lang.show {
  flex: 1;
  min-width: 0;
  text-overflow: ellipsis;
  color: var(--text-muted);
}

.lang {
  background: var(--pill);
  color: var(--text);
  border: 1px solid var(--border);
  border-radius: 999px;
  padding: 6px 12px;
  font-size: 14px;
}

.lines {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  display: flex;
  flex-direction: column-reverse; /* newest next to the mic */
  gap: 8px;
}

.line {
  margin: 0;
  padding: 10px 14px;
  border-radius: 16px;
  font-size: 19px;
  line-height: 1.45;
  background: var(--surface-alt);
  align-self: flex-start;
  max-width: 90%;
  cursor: pointer;
}

.line.mine {
  align-self: flex-end;
  font-size: 15px;
  color: var(--text-muted);
  background: var(--pill);
  cursor: default;
}

.line.heard {
  display: flex;
  flex-direction: column;
  gap: 6px;
  cursor: default;
  border-left: 3px solid var(--accent);
}

.said {
  margin: 0;
  font-size: 20px;
  line-height: 1.45;
}

.under {
  margin: 0;
  font-size: 15px;
  line-height: 1.4;
  color: var(--text-muted);
  cursor: pointer;
}

.under.reveal {
  align-self: flex-start;
  background: none;
  border: 1px dashed var(--border);
  border-radius: 10px;
  padding: 6px 10px;
  font-family: inherit;
}

.replay {
  display: flex;
  gap: 6px;
  margin-top: 2px;
}

.chip {
  background: var(--pill);
  border: 1px solid var(--border);
  color: var(--text);
  border-radius: 999px;
  padding: 5px 11px;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}

.chip.on {
  border-color: var(--accent);
  color: var(--accent);
}

.line.interim {
  opacity: 0.7;
  font-style: italic;
}

.dots {
  letter-spacing: 2px;
  color: var(--text-muted);
}

.err {
  color: var(--danger);
  font-size: 14px;
  margin: 0;
}

.mic {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  width: 100%;
  padding: 14px;
  border: none;
  border-radius: 14px;
  background: var(--accent);
  color: var(--accent-text);
  font-size: 16px;
  font-weight: 600;
  font-family: var(--font-display);
  cursor: pointer;
}

.mic.on {
  background: var(--live);
  color: #fff;
}

.middle {
  display: flex;
  justify-content: center;
  gap: 14px;
}

.mid-btn {
  width: 40px;
  height: 40px;
  display: grid;
  place-items: center;
  border-radius: 50%;
  background: var(--pill);
  border: 1px solid var(--border);
  color: var(--text);
  font-size: 16px;
  cursor: pointer;
}

.mid-btn:disabled {
  opacity: 0.4;
}
.rec-dot {
  display: inline-block;
  width: 10px;
  height: 10px;
  border-radius: 50%;
  border: 1.5px solid currentColor;
}

.mid-btn.rec.on {
  border-color: var(--danger);
}

.mid-btn.rec.on .rec-dot,
.rec-badge .rec-dot {
  background: var(--danger);
  border-color: var(--danger);
}

.rec-badge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 0 10px;
  border-radius: 999px;
  border: 1px solid var(--danger);
  color: var(--danger);
  font-size: 13px;
  font-weight: 600;
  flex-shrink: 0;
}
</style>

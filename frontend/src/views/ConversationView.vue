<script setup>
import { computed, onMounted, toRef } from 'vue'
import { TARGET_LANGUAGES, labelFor } from '../constants/languages'
import { useConversation } from '../composables/useConversation'
import { speak } from '../lib/speech'

const props = defineProps({
  t: { type: Object, required: true },
})
const emit = defineEmits(['back'])

const convo = useConversation({ context: toRef(() => props.t.context.value) })

onMounted(() => {
  // Start from the languages picked elsewhere in the app.
  const source = props.t.sourceLang.value
  convo.langs.value = {
    me: source && source !== 'auto' ? source : 'en',
    them: props.t.targetLang.value || 'ko',
  }
  if (convo.langs.value.me === convo.langs.value.them) convo.langs.value.them = convo.langs.value.me === 'en' ? 'ko' : 'en'
})

// Each half shows every turn in ITS person's language: what they said, or
// the translation of what the other person said. Newest first, since the
// newest line sits next to the mic button.
function linesFor(side) {
  return computed(() =>
    [...convo.turns.value].reverse().map((turn) => ({
      id: turn.id,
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
      <button class="mid-btn" :disabled="!convo.turns.value.length" @click="convo.clear" aria-label="Clear conversation">✕</button>
    </div>

    <section class="half me" :class="{ live: convo.activeSide.value === 'me' }">
      <div class="half-bar">
        <select v-model="convo.langs.value.me" class="lang" aria-label="Your language">
          <option v-for="l in TARGET_LANGUAGES" :key="l.code" :value="l.code">{{ l.label }}</option>
        </select>
      </div>
      <div class="lines">
        <p v-if="convo.activeSide.value === 'me' && convo.interim.value" class="line mine interim">{{ convo.interim.value }}</p>
        <p
          v-for="line in meLines"
          :key="line.id"
          class="line"
          :class="{ mine: line.mine }"
          @click="!line.mine && line.text && speak(line.text, convo.langs.value.me)"
        >
          <span v-if="line.pending" class="dots">…</span>
          <span v-else-if="line.error" class="err">{{ line.error }}</span>
          <template v-else>{{ line.text }}</template>
        </p>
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
</style>

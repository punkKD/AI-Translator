<script setup>
import { computed, ref, watch, onBeforeUnmount } from 'vue'
import { shown, closeShow } from '../composables/useShow'
import { useBackLayer } from '../composables/useBackNavigation'
import { canSpeak, speak, stopSpeaking } from '../lib/speech'

// Tap the text to turn it upside down for the person across from you; the
// controls and your original stay the right way up for you.
const flipped = ref(false)
let wakeLock = null

useBackLayer(() => shown.value, closeShow)

// Large as the text allows: short phrases fill the screen, long ones
// shrink to stay readable without scrolling where possible.
const fontSize = computed(() => {
  const text = shown.value?.text || ''
  const byLength = Math.floor(560 / Math.sqrt(text.length + 7))
  // The longest word must still fit on one line, or it gets broken
  // mid-word: ~0.62em per Latin letter, ~1em per Korean/CJK character.
  // Korean words don't break (keep-all), and "dish × 2" is joined with
  // non-breaking spaces on purpose, so measure in em, not characters.
  const width = Math.min(window.innerWidth, 480) - 56
  const ems = (w) => [...w].reduce((n, ch) => n + (/[ᄀ-ᇿ⺀-鿿가-힯＀-￯]/.test(ch) ? 1 : 0.62), 0)
  const longestWord = Math.max(1, ...text.split(/[ \t\n]+/).map(ems))
  const byWord = Math.floor(width / longestWord)
  return `${Math.max(24, Math.min(88, byLength, byWord))}px`
})

watch(
  () => Boolean(shown.value),
  async (open) => {
    flipped.value = false
    if (open) {
      // Keep the screen on while it's being shown to someone.
      try {
        wakeLock = await navigator.wakeLock?.request('screen')
      } catch {
        wakeLock = null
      }
    } else {
      stopSpeaking()
      wakeLock?.release().catch(() => {})
      wakeLock = null
    }
  },
)

onBeforeUnmount(() => wakeLock?.release().catch(() => {}))
</script>

<template>
  <Transition name="show">
    <div v-if="shown" class="show" role="dialog" aria-label="Show translation">
      <button
        class="stage"
        :class="{ flipped }"
        @click="flipped = !flipped"
        :aria-label="flipped ? 'Turn back' : 'Turn upside down for the other person'"
      >
        <span class="big" :style="{ fontSize }">{{ shown.text }}</span>
      </button>

      <div class="owner">
        <p v-if="shown.original" class="original">{{ shown.original }}</p>
        <p class="tip">Tap the text to turn it {{ flipped ? 'back' : 'around' }}</p>
        <div class="controls">
          <button v-if="canSpeak()" class="ctl" @click="speak(shown.text, shown.lang)">Listen</button>
          <button class="ctl" @click="flipped = !flipped">⟲ Turn</button>
          <button class="ctl close" @click="closeShow" aria-label="Close">✕</button>
        </div>
      </div>
    </div>
  </Transition>
</template>

<style scoped>
.show {
  position: fixed;
  inset: 0;
  z-index: 50;
  background: var(--bg);
  display: flex;
  flex-direction: column;
  padding: env(safe-area-inset-top) 20px calc(16px + env(safe-area-inset-bottom));
}

.stage {
  flex: 1;
  min-height: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  background: none;
  border: none;
  padding: 24px 4px;
  color: var(--text);
  cursor: pointer;
  overflow-y: auto;
  transition: transform 0.35s ease;
}

.stage.flipped {
  transform: rotate(180deg);
}

.big {
  font-family: var(--font-display);
  font-weight: 600;
  line-height: 1.2;
  text-align: center;
  white-space: pre-wrap;
  word-break: keep-all;
  overflow-wrap: anywhere;
}

.owner {
  border-top: 1px solid var(--border);
  padding-top: 12px;
}

.original {
  margin: 0 0 6px;
  color: var(--text-muted);
  font-size: 14px;
  line-height: 1.45;
  max-height: 4.4em;
  overflow: hidden;
}

.tip {
  margin: 0 0 10px;
  font-size: 12px;
  color: var(--text-placeholder);
}

.controls {
  display: flex;
  gap: 10px;
}

.ctl {
  flex: 1;
  background: var(--pill);
  border: 1px solid var(--border);
  color: var(--text);
  border-radius: 14px;
  padding: 13px;
  font-size: 15px;
  cursor: pointer;
}

.ctl.close {
  flex: 0 0 56px;
}

.show-enter-active,
.show-leave-active {
  transition: opacity 0.18s ease;
}

.show-enter-from,
.show-leave-to {
  opacity: 0;
}
</style>

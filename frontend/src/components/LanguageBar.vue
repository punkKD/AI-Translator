<script setup>
import { ref, watch, onMounted, onUnmounted } from 'vue'
import { LANGUAGES, TARGET_LANGUAGES } from '../constants/languages'

const props = defineProps({
  sourceLang: { type: String, required: true },
  targetLang: { type: String, required: true },
  // Warning shown when sourceLang === 'auto'. Pass a message tailored to the
  // screen (speech vs typed text); omit to skip the warning entirely.
  autoWarning: { type: String, default: '' },
})

const emit = defineEmits(['update:sourceLang', 'update:targetLang', 'swap'])

const showTooltip = ref(false)
const barEl = ref(null)
let autoDismissTimer = null
let hoverCloseTimer = null

// Shown automatically the instant "Detect" is picked, and via a manual
// trigger below. Auto-dismisses after a few seconds either way, so it
// doesn't linger indefinitely if the person just leaves it open.
function openTooltip() {
  if (!props.autoWarning) return
  clearTimeout(hoverCloseTimer)
  showTooltip.value = true

  clearTimeout(autoDismissTimer)
  autoDismissTimer = setTimeout(() => {
    showTooltip.value = false
  }, 6000)
}

function closeTooltip() {
  showTooltip.value = false
  clearTimeout(autoDismissTimer)
  clearTimeout(hoverCloseTimer)
}

// --- Hover (mouse/trackpad) ---
function handleMouseEnter() {
  openTooltip()
}

function handleMouseLeave() {
  // A short delay rather than closing instantly avoids a flicker if the
  // cursor briefly crosses a gap on its way toward the tooltip itself.
  clearTimeout(hoverCloseTimer)
  hoverCloseTimer = setTimeout(() => {
    showTooltip.value = false
    clearTimeout(autoDismissTimer)
  }, 150)
}

// The tooltip bubble's own @mouseenter needs to cancel a pending
// handleMouseLeave close (so moving the cursor from the icon onto the
// tooltip itself doesn't let it disappear). This has to be a real method,
// not an inline `clearTimeout(...)` call in the template -- Vue's template
// compiler resolves unrecognized identifiers against the component
// instance (_ctx.clearTimeout), and raw globals like clearTimeout/
// setTimeout aren't on its built-in allowlist of usable globals, so
// calling it directly in a template expression throws
// "_ctx.clearTimeout is not a function" at runtime.
function cancelHoverClose() {
  clearTimeout(hoverCloseTimer)
}

// --- Tap (touch) fallback ---
// Touchscreens have no real hover state, so without this, phone users
// (the primary audience here) would have no way to reopen the tooltip
// once its auto-dismiss timer clears it.
function handleTap() {
  if (showTooltip.value) {
    closeTooltip()
  } else {
    openTooltip()
  }
}

// Surface the warning automatically the moment "Detect" is chosen.
watch(
  () => props.sourceLang,
  (lang) => {
    if (lang === 'auto') {
      openTooltip()
    } else {
      closeTooltip()
    }
  },
)

function handleOutsideClick(event) {
  if (barEl.value && !barEl.value.contains(event.target)) {
    closeTooltip()
  }
}

onMounted(() => {
  document.addEventListener('click', handleOutsideClick)
  if (props.sourceLang === 'auto') openTooltip()
})

onUnmounted(() => {
  document.removeEventListener('click', handleOutsideClick)
  clearTimeout(autoDismissTimer)
  clearTimeout(hoverCloseTimer)
})
</script>

<template>
  <div class="lang-bar-wrap" ref="barEl">
    <div class="lang-bar">
      <div class="pill">
        <select
          :value="sourceLang"
          @change="emit('update:sourceLang', $event.target.value)"
          aria-label="Source language"
        >
          <option v-for="lang in LANGUAGES" :key="lang.code" :value="lang.code">
            {{ lang.label }}
          </option>
        </select>
        <span class="caret" aria-hidden="true">▾</span>
      </div>

      <button
        v-if="autoWarning && sourceLang === 'auto'"
        class="warn-btn"
        @mouseenter="handleMouseEnter"
        @mouseleave="handleMouseLeave"
        @click.stop="handleTap"
        :aria-expanded="showTooltip"
        aria-label="About auto-detect accuracy"
      >
        <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <circle cx="12" cy="12" r="9" />
          <path d="M12 16v-5M12 8h.01" />
        </svg>
      </button>

      <button
        class="swap-btn"
        @click="emit('swap')"
        :disabled="sourceLang === 'auto'"
        aria-label="Swap languages"
      >
        ⇌
      </button>

      <div class="pill">
        <select
          :value="targetLang"
          @change="emit('update:targetLang', $event.target.value)"
          aria-label="Target language"
        >
          <option v-for="lang in TARGET_LANGUAGES" :key="lang.code" :value="lang.code">
            {{ lang.label }}
          </option>
        </select>
        <span class="caret" aria-hidden="true">▾</span>
      </div>
    </div>

    <Transition name="tooltip-fade">
      <div
        v-if="showTooltip && autoWarning"
        class="tooltip"
        role="tooltip"
        @mouseenter="cancelHoverClose"
        @mouseleave="handleMouseLeave"
      >
        <span class="tooltip-arrow" aria-hidden="true"></span>
        {{ autoWarning }}
      </div>
    </Transition>
  </div>
</template>

<style scoped>
.lang-bar-wrap {
  position: relative;
}

.lang-bar {
  display: flex;
  align-items: center;
  gap: 8px;
}

.pill {
  flex: 1;
  position: relative;
  display: flex;
  align-items: center;
  background: var(--surface);
  border-radius: 999px;
  padding: 0 14px;
  height: 44px;
  min-width: 0;
}

.pill select {
  appearance: none;
  background: var(--surface);
  border: none;
  width: 100%;
  padding-right: 18px;
  font-family: var(--font-body);
  font-size: 15px;
  font-weight: 500;
  color: var(--text);
  text-overflow: ellipsis;
}

.pill select:focus {
  outline: none;
}

.pill:focus-within {
  box-shadow: 0 0 0 2px var(--accent);
}

.caret {
  position: absolute;
  right: 14px;
  font-size: 10px;
  color: var(--text-muted);
  pointer-events: none;
}

.warn-btn {
  flex-shrink: 0;
  width: 26px;
  height: 26px;
  border: none;
  background: none;
  color: var(--accent);
  display: grid;
  place-items: center;
  cursor: pointer;
  padding: 0;
}

.swap-btn {
  flex-shrink: 0;
  width: 32px;
  height: 32px;
  border: none;
  background: transparent;
  color: var(--text-muted);
  font-size: 18px;
  cursor: pointer;
  border-radius: 999px;
}

.swap-btn:disabled {
  opacity: 0.3;
  cursor: not-allowed;
}

.tooltip {
  position: absolute;
  top: calc(100% + 10px);
  left: 0;
  right: 0;
  background: var(--surface-alt, var(--surface));
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 11px 14px;
  font-size: 13px;
  line-height: 1.5;
  color: var(--text-muted);
  z-index: 20;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.28);
}

.tooltip-arrow {
  position: absolute;
  top: -6px;
  left: 20px;
  width: 11px;
  height: 11px;
  background: inherit;
  border-left: 1px solid var(--border);
  border-top: 1px solid var(--border);
  transform: rotate(45deg);
}

.tooltip-fade-enter-active,
.tooltip-fade-leave-active {
  transition: opacity 0.15s ease, transform 0.15s ease;
}

.tooltip-fade-enter-from,
.tooltip-fade-leave-to {
  opacity: 0;
  transform: translateY(-4px);
}
</style>

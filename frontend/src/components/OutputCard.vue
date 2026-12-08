<script setup>
import { ref } from 'vue'
import TappableText from './TappableText.vue'

const props = defineProps({
  label: { type: String, default: '' },
  text: { type: String, default: '' },
  placeholder: { type: String, default: 'Translation appears here' },
  isLoading: { type: Boolean, default: false },
  // Smaller, muted styling — used for the translator's notes card.
  muted: { type: Boolean, default: false },
  // Bigger type for the translation when it leads the screen.
  large: { type: Boolean, default: false },
  // Set `lang` to make words tappable (meaning shown in lookupLang);
  // `terms` are glossary rules to underline.
  lang: { type: String, default: '' },
  lookupLang: { type: String, default: '' },
  terms: { type: Array, default: () => [] },
  context: { type: String, default: 'General' },
})

const copied = ref(false)

async function copy() {
  if (!props.text) return
  try {
    await navigator.clipboard.writeText(props.text)
    copied.value = true
    setTimeout(() => (copied.value = false), 1400)
  } catch {
    // Clipboard API unavailable (non-HTTPS origin, older browser) — fail quietly.
  }
}
</script>

<template>
  <section class="output-card" :class="{ muted, large }">
    <header v-if="label" class="card-label">{{ label }}</header>

    <div v-if="isLoading" class="loading" role="status" aria-label="Translating">
      <span class="dot"></span>
      <span class="dot"></span>
      <span class="dot"></span>
    </div>

    <TappableText
      v-else-if="text && lang"
      :text="text"
      :lang="lang"
      :lookup-lang="lookupLang"
      :terms="terms"
      :context="context"
    />
    <p v-else-if="text" class="output-text">{{ text }}</p>
    <p v-else class="placeholder">{{ placeholder }}</p>

    <button v-if="text && !isLoading" class="copy-btn" @click="copy" aria-label="Copy text">
      {{ copied ? 'Copied' : 'Copy' }}
    </button>
  </section>
</template>

<style scoped>
.output-card {
  position: relative;
  background: var(--surface-alt);
  border: 1px solid var(--border);
  border-radius: 18px;
  padding: 16px 18px;
  min-height: 96px;
}

.card-label {
  font-family: var(--font-display);
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--text-muted);
  margin-bottom: 8px;
}

.output-text {
  font-size: 18px;
  line-height: 1.55;
  margin: 0;
  padding-right: 52px;
  white-space: pre-wrap;
}

.large {
  border-color: var(--accent);
  box-shadow: 0 0 0 4px var(--accent-glow);
  padding: 18px 20px 20px;
  min-height: 120px;
}

.large :deep(.output-text) {
  font-size: 23px;
  line-height: 1.45;
  font-weight: 500;
}

.large .card-label {
  color: var(--accent);
}

.muted .output-text {
  font-size: 14.5px;
  line-height: 1.6;
  color: var(--text-muted);
}

.placeholder {
  color: var(--text-placeholder);
  font-size: 16px;
  margin: 0;
}

.copy-btn {
  position: absolute;
  top: 14px;
  right: 14px;
  background: var(--surface);
  border: 1px solid var(--border);
  color: var(--text-muted);
  font-size: 12px;
  font-weight: 500;
  padding: 5px 11px;
  border-radius: 999px;
  cursor: pointer;
}

.loading {
  display: flex;
  gap: 6px;
  align-items: center;
  height: 26px;
}

.dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--accent);
  animation: pulse 1.1s ease-in-out infinite;
}
.dot:nth-child(2) { animation-delay: 0.15s; }
.dot:nth-child(3) { animation-delay: 0.3s; }

@keyframes pulse {
  0%, 80%, 100% { opacity: 0.25; transform: scale(0.85); }
  40% { opacity: 1; transform: scale(1); }
}
</style>

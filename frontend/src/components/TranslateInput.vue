<script setup>
defineProps({
  modelValue: { type: String, default: '' },
  placeholder: { type: String, default: 'Enter text to translate' },
  rows: { type: Number, default: 5 },
  // Mic is actively capturing audio in this view (not navigating away).
  isRecording: { type: Boolean, default: false },
  // Socket/mic still connecting -- distinct from isRecording so the icon
  // can show a connecting state before the first frame is captured.
  isConnecting: { type: Boolean, default: false },
  // A transcript chunk is being processed -- shows the same dot-loader
  // OutputCard uses, so the UI language for "working on it" stays consistent.
  isTranscribing: { type: Boolean, default: false },
})

const emit = defineEmits(['update:modelValue', 'mic'])
</script>

<template>
  <div class="input-card" :class="{ recording: isRecording }">
    <textarea
      :value="modelValue"
      @input="emit('update:modelValue', $event.target.value)"
      :placeholder="placeholder"
      :rows="rows"
      class="text-area"
    ></textarea>

    <div v-if="isTranscribing" class="loading" role="status" aria-label="Transcribing">
      <span class="dot"></span>
      <span class="dot"></span>
      <span class="dot"></span>
    </div>

    <button
      class="mic-btn"
      :class="{ live: isRecording }"
      @click="emit('mic')"
      :disabled="isConnecting"
      :aria-label="isRecording ? 'Stop dictation' : 'Start dictation'"
      :aria-pressed="isRecording"
    >
      <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">
        <path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3z" />
        <path d="M5 11a7 7 0 0 0 14 0" />
        <path d="M12 18v4" />
      </svg>
    </button>
  </div>
</template>

<style scoped>
.input-card {
  position: relative;
  background: var(--surface);
  border: 1.5px solid var(--accent);
  border-radius: 18px;
  padding: 18px;
  box-shadow: 0 0 0 4px var(--accent-glow);
  transition: border-color 0.2s ease, box-shadow 0.2s ease;
}

.input-card.recording {
  border-color: var(--live);
  box-shadow: 0 0 0 4px rgba(var(--live-glow), 0.14);
}

.text-area {
  width: 100%;
  background: transparent;
  border: none;
  resize: none;
  color: var(--text);
  font-size: 19px;
  font-family: var(--font-body);
  line-height: 1.5;
  padding-right: 44px;
}

.text-area::placeholder {
  color: var(--text-placeholder);
  font-weight: 500;
}

.text-area:focus {
  outline: none;
}

.mic-btn {
  position: absolute;
  bottom: 14px;
  right: 14px;
  width: 40px;
  height: 40px;
  border-radius: 999px;
  border: none;
  background: var(--surface);
  color: var(--text);
  display: grid;
  place-items: center;
  cursor: pointer;
  transition: background 0.15s ease, color 0.15s ease;
}

.mic-btn:active {
  background: var(--pill-active);
}

.mic-btn.live {
  background: var(--live);
  color: #0b1218;
  animation: pulse-ring 1.6s ease-out infinite;
}

.mic-btn:disabled {
  opacity: 0.6;
  cursor: wait;
}

@keyframes pulse-ring {
  0% { box-shadow: 0 0 0 0 rgba(var(--live-glow), 0.4); }
  70% { box-shadow: 0 0 0 12px rgba(var(--live-glow), 0); }
  100% { box-shadow: 0 0 0 0 rgba(var(--live-glow), 0); }
}

/* Same dot-loader language as OutputCard, so "processing" looks consistent
   whether it's the input transcribing or the output translating. */
.loading {
  position: absolute;
  bottom: 20px;
  left: 18px;
  display: flex;
  gap: 6px;
  align-items: center;
}

.dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--live);
  animation: pulse-dot 1.1s ease-in-out infinite;
}
.dot:nth-child(2) { animation-delay: 0.15s; }
.dot:nth-child(3) { animation-delay: 0.3s; }

@keyframes pulse-dot {
  0%, 80%, 100% { opacity: 0.25; transform: scale(0.85); }
  40% { opacity: 1; transform: scale(1); }
}
</style>

<script setup>
import { computed, ref } from 'vue'
import { useConnection } from '../composables/useConnection'

// A slim strip at the top whenever the server can't be reached, saying
// what still works -- instead of every screen failing in its own way.
const { status, checkNow } = useConnection()
const checking = ref(false)

const message = computed(() =>
  status.value === 'offline'
    ? { title: "You're offline", body: 'Saved phrases, recent translations and looked-up words still work.' }
    : { title: "Can't reach your translator", body: 'Check Wi-Fi or mobile data, and that Tailscale is on. Recent translations still work.' },
)

async function retry() {
  checking.value = true
  await checkNow()
  checking.value = false
}
</script>

<template>
  <Transition name="drop">
    <div v-if="status !== 'online'" class="banner" :class="status" role="status" aria-live="polite">
      <span class="dot" aria-hidden="true"></span>
      <div class="text">
        <p class="title">{{ message.title }}</p>
        <p class="body">{{ message.body }}</p>
      </div>
      <button class="retry" :disabled="checking" @click="retry">{{ checking ? 'Checking…' : 'Retry' }}</button>
    </div>
  </Transition>
</template>

<style scoped>
.banner {
  position: sticky;
  top: 0;
  z-index: 15;
  display: flex;
  align-items: center;
  gap: 10px;
  margin: 0 -20px 6px;
  padding: calc(8px + env(safe-area-inset-top)) 20px 8px;
  background: #2a2414;
  border-bottom: 1px solid #5c4a1c;
  color: #f3e3b5;
}

.banner.offline {
  background: #262a29;
  border-bottom-color: var(--border);
  color: var(--text);
}

.dot {
  flex-shrink: 0;
  width: 9px;
  height: 9px;
  border-radius: 999px;
  background: #e0b341;
  box-shadow: 0 0 0 4px rgba(224, 179, 65, 0.18);
}

.offline .dot {
  background: var(--text-muted);
  box-shadow: none;
}

.text {
  flex: 1;
  min-width: 0;
}

.title {
  margin: 0;
  font-size: 13.5px;
  font-weight: 700;
}

.body {
  margin: 1px 0 0;
  font-size: 12px;
  opacity: 0.85;
  line-height: 1.35;
}

.retry {
  flex-shrink: 0;
  background: rgba(255, 255, 255, 0.08);
  border: 1px solid rgba(255, 255, 255, 0.16);
  color: inherit;
  border-radius: 999px;
  padding: 6px 12px;
  font-size: 12.5px;
  font-weight: 600;
  cursor: pointer;
}

.drop-enter-active,
.drop-leave-active {
  transition: opacity 0.2s ease, transform 0.2s ease;
}

.drop-enter-from,
.drop-leave-to {
  opacity: 0;
  transform: translateY(-8px);
}
</style>

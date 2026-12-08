<script setup>
// Bottom navigation for the main screens, reachable one-handed.
defineProps({ current: { type: String, required: true } })
const emit = defineEmits(['select'])

const TABS = [
  { view: 'home', label: 'Home' },
  { view: 'text', label: 'Text' },
  { view: 'image', label: 'Camera' },
  { view: 'conversation', label: 'Talk' },
  { view: 'phrasebook', label: 'Saved' },
]
</script>

<template>
  <nav class="tabbar" aria-label="Main">
    <button
      v-for="tab in TABS"
      :key="tab.view"
      class="tab"
      :class="{ on: current === tab.view }"
      :aria-current="current === tab.view ? 'page' : undefined"
      @click="emit('select', tab.view)"
    >
      <span class="icon" aria-hidden="true">
        <svg v-if="tab.view === 'home'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
          <path d="M3 10.5L12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z" />
        </svg>
        <svg v-else-if="tab.view === 'text'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
          <path d="M4 7V5h9v2M8.5 5v12M6 17h5" />
          <path d="M14 19l3.5-8 3.5 8M15.4 16.2h4.2" />
        </svg>
        <svg v-else-if="tab.view === 'image'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
          <path d="M4 8a2 2 0 0 1 2-2h2l1.5-2h5L16 6h2a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2z" />
          <circle cx="12" cy="13" r="3.5" />
        </svg>
        <svg v-else-if="tab.view === 'conversation'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
          <path d="M3 6a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2H8l-5 3z" />
          <path d="M18 9h1a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-1l-3 2v-2" />
        </svg>
        <svg v-else viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
          <path d="M6 3h12v18l-6-4-6 4z" />
        </svg>
      </span>
      <span class="label">{{ tab.label }}</span>
    </button>
  </nav>
</template>

<style scoped>
.tabbar {
  position: fixed;
  left: 0;
  right: 0;
  bottom: 0;
  z-index: 10;
  display: flex;
  justify-content: center;
  gap: 2px;
  padding: 6px 8px calc(6px + env(safe-area-inset-bottom));
  background: var(--surface);
  border-top: 1px solid var(--border);
}

.tab {
  flex: 1;
  max-width: 96px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 3px;
  background: none;
  border: none;
  color: var(--text-muted);
  padding: 4px 0;
  cursor: pointer;
  -webkit-tap-highlight-color: transparent;
}

.icon {
  display: grid;
  place-items: center;
  width: 56px;
  height: 30px;
  border-radius: 999px;
  transition: background 0.15s;
}

.icon svg {
  width: 22px;
  height: 22px;
}

.label {
  font-size: 11.5px;
  font-weight: 500;
}

.tab.on {
  color: var(--accent);
}

.tab.on .icon {
  background: var(--accent-glow);
}
</style>

<script setup>
defineProps({
  title: { type: String, required: true },
  description: { type: String, default: '' },
  tint: { type: String, default: 'blue' },
  wide: { type: Boolean, default: false },
  disabled: { type: Boolean, default: false },
})

defineEmits(['select'])
</script>

<template>
  <button
    class="feature-card"
    :class="[`tint-${tint}`, { wide, disabled }]"
    @click="!disabled && $emit('select')"
    :aria-disabled="disabled"
  >
    <span class="icon" aria-hidden="true">
      <slot name="icon" />
    </span>
    <span class="body">
      <span class="title">{{ title }}</span>
      <span v-if="description" class="description">{{ description }}</span>
      <span v-if="disabled" class="badge">Coming soon</span>
    </span>
  </button>
</template>

<style scoped>
.feature-card {
  display: flex;
  align-items: center;
  gap: 13px;
  text-align: left;
  width: 100%;
  min-width: 0;
  border: 1px solid var(--border);
  border-radius: 18px;
  padding: 17px;
  cursor: pointer;
  background: var(--tint-bg);
  font-family: var(--font-body);
  transition: transform 0.12s ease, border-color 0.12s ease;
}

.feature-card:active {
  transform: scale(0.98);
}

.feature-card:not(.disabled):hover {
  border-color: var(--tint-icon);
}

.feature-card.wide {
  align-items: flex-start;
}

.feature-card.disabled {
  cursor: default;
  opacity: 0.6;
}

.icon {
  flex-shrink: 0;
  width: 40px;
  height: 40px;
  border-radius: 999px;
  background: var(--tint-icon);
  color: #0d1319;
  display: grid;
  place-items: center;
}

.body {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.title {
  font-family: var(--font-display);
  font-size: 12.5px;
  font-weight: 600;
  color: var(--text);
  line-height: 1.25;
}

@media (max-width: 480px) {
  .title {
    font-size: 11px; /* or whatever fits your card's actual width */
  }
}

.description {
  font-size: 13px;
  line-height: 1.45;
  color: var(--text-muted);
}

.badge {
  align-self: flex-start;
  margin-top: 3px;
  font-size: 10px;
  font-weight: 600;
  letter-spacing: 0.05em;
  text-transform: uppercase;
  color: var(--text-muted);
  background: rgba(255, 255, 255, 0.06);
  padding: 2px 7px;
  border-radius: 999px;
}
</style>

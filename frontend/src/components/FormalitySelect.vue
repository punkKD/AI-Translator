<script setup>
// Register of the translation: follow the source, or force formal /
// casual (e.g. Korean 존댓말 vs 반말, French vous vs tu).
defineProps({ modelValue: { type: String, default: 'auto' } })
const emit = defineEmits(['update:modelValue'])

const OPTIONS = [
  { value: 'auto', label: 'Auto' },
  { value: 'formal', label: 'Formal' },
  { value: 'casual', label: 'Casual' },
]
</script>

<template>
  <div class="formality" role="radiogroup" aria-label="Formality">
    <button
      v-for="opt in OPTIONS"
      :key="opt.value"
      class="seg"
      :class="{ on: modelValue === opt.value }"
      role="radio"
      :aria-checked="modelValue === opt.value"
      @click="emit('update:modelValue', opt.value)"
    >
      {{ opt.label }}
    </button>
  </div>
</template>

<style scoped>
.formality {
  display: flex;
  gap: 4px;
  padding: 4px;
  background: var(--pill);
  border-radius: 999px;
  align-self: flex-start;
}

.seg {
  background: none;
  border: none;
  color: var(--text-muted);
  font-size: 13px;
  font-weight: 500;
  padding: 6px 14px;
  border-radius: 999px;
  cursor: pointer;
}

.seg.on {
  background: var(--pill-active);
  color: var(--text);
}
</style>

<script setup>
// A short "this is an AI guess" warning, where a wrong answer could hurt:
// allergy tags on a menu, medical conversations.
defineProps({ text: { type: String, required: true } })
</script>

<template>
  <p class="caution" role="note">
    <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <path d="M12 3 2 20h20L12 3z" /><path d="M12 10v4M12 17.5v.01" />
    </svg>
    <span>{{ text }}</span>
  </p>
</template>

<style scoped>
.caution {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  margin: 0;
  padding: 9px 12px;
  border-radius: 12px;
  border: 1px solid rgba(224, 179, 65, 0.45);
  background: rgba(224, 179, 65, 0.08);
  color: var(--text);
  font-size: 13px;
  line-height: 1.45;
}

.caution svg {
  flex-shrink: 0;
  margin-top: 1px;
  color: #e0b341;
}
</style>

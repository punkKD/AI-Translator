<script setup>
import { ref, computed, watch } from 'vue'
import { TRANSLATION_SETTINGS } from '../constants/settings'

const props = defineProps({
  // The resolved context string sent to the API -- either a preset value
  // like "Restaurant" or whatever the user typed as a custom setting.
  modelValue: { type: String, default: 'General' },
})

const emit = defineEmits(['update:modelValue'])

// Is the current value one of the presets, or something custom the user typed?
const isKnownPreset = (val) => TRANSLATION_SETTINGS.some((s) => s.value === val)

const selectValue = ref(isKnownPreset(props.modelValue) ? props.modelValue : '__custom__')
const customText = ref(isKnownPreset(props.modelValue) ? '' : props.modelValue)

const showCustomInput = computed(() => selectValue.value === '__custom__')

function onSelectChange(value) {
  selectValue.value = value
  if (value === '__custom__') {
    // Don't emit yet -- wait for the user to actually type something,
    // otherwise switching to "Custom…" would silently send an empty context.
    if (customText.value.trim()) emit('update:modelValue', customText.value.trim())
  } else {
    emit('update:modelValue', value)
  }
}

function onCustomInput(value) {
  customText.value = value
  if (value.trim()) emit('update:modelValue', value.trim())
}

// A custom setting can be typed by its other names (SETTING_NAMES on the
// server: local names in Korean, Chinese, romanised). The server resolves
// them on every request; this just confirms which setting a name means.
const matched = ref(null) // { typed, setting } once the server knows the name
let lookupTimer = null
watch(
  [customText, showCustomInput],
  ([text, shown]) => {
    clearTimeout(lookupTimer)
    const typed = (text || '').trim()
    if (!shown || !typed) {
      matched.value = null
      return
    }
    lookupTimer = setTimeout(async () => {
      try {
        const res = await fetch(`/translate/setting?name=${encodeURIComponent(typed)}`)
        const data = res.ok ? await res.json() : null
        if (customText.value.trim() !== typed) return // typed on meanwhile
        matched.value = data?.known ? { typed, setting: data.setting } : null
      } catch {
        // offline: no confirmation, the server still resolves it later
      }
    }, 350)
  },
  { immediate: true },
)

// Keep in sync if the parent resets context externally (e.g. a "reset" action).
watch(
  () => props.modelValue,
  (val) => {
    if (val === selectValue.value || (showCustomInput.value && val === customText.value)) return
    selectValue.value = isKnownPreset(val) ? val : '__custom__'
    if (!isKnownPreset(val)) customText.value = val
  },
)
</script>

<template>
  <div class="setting-select">
    <div class="pill">
      <select
        :value="selectValue"
        @change="onSelectChange($event.target.value)"
        aria-label="Translation setting"
      >
        <option v-for="opt in TRANSLATION_SETTINGS" :key="opt.value" :value="opt.value">
          {{ opt.label }}
        </option>
      </select>
      <span class="caret" aria-hidden="true">▾</span>
    </div>

    <input
      v-if="showCustomInput"
      :value="customText"
      @input="onCustomInput($event.target.value)"
      type="text"
      class="custom-input"
      placeholder="Describe the setting, e.g. Job interview"
      maxlength="80"
    />
    <p v-if="matched" class="matched">
      ✓ {{ matched.typed.toLowerCase() === matched.setting.toLowerCase()
        ? `Your ${matched.setting} setting`
        : `Same as your ${matched.setting} setting` }}
    </p>
  </div>
</template>

<style scoped>
.setting-select {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.pill {
  position: relative;
  display: flex;
  align-items: center;
  background: var(--surface);
  border-radius: 999px;
  padding: 0 14px;
  height: 40px;
}

.pill select {
  appearance: none;
  background: var(--surface);
  border: none;
  width: 100%;
  padding-right: 18px;
  font-family: var(--font-body);
  font-size: 14px;
  font-weight: 500;
  color: var(--text);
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

.custom-input {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 10px 14px;
  font-family: var(--font-body);
  font-size: 14px;
  color: var(--text);
}

.matched {
  margin: -2px 0 0 4px;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--accent);
}

.custom-input::placeholder {
  color: var(--text-placeholder);
}

.custom-input:focus {
  outline: none;
  border-color: var(--accent);
}
</style>

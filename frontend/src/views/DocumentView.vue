<script setup>
import { ref, onUnmounted } from 'vue'
import LanguageBar from '../components/LanguageBar.vue'
import FormalitySelect from '../components/FormalitySelect.vue'
import { apiError } from '../lib/apiError'

const props = defineProps({
  t: { type: Object, required: true },
})
const emit = defineEmits(['back'])

const ACCEPT = '.docx,.pptx,.xlsx,.pdf,.txt,.html,.htm,.srt'
const MAX_BYTES = 20 * 1024 * 1024

const file = ref(null)
const isWorking = ref(false)
const errorMessage = ref('')
const result = ref(null) // { url, filename }

function pick(event) {
  const chosen = event.target.files?.[0]
  errorMessage.value = ''
  clearResult()
  if (!chosen) return
  if (chosen.size > MAX_BYTES) {
    errorMessage.value = 'Files up to 20 MB are supported.'
    file.value = null
    return
  }
  file.value = chosen
}

function clearResult() {
  if (result.value) URL.revokeObjectURL(result.value.url)
  result.value = null
}

function toBase64(blob) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result).split(',')[1] || '')
    reader.onerror = () => reject(new Error('Could not read the file.'))
    reader.readAsDataURL(blob)
  })
}

async function translate() {
  if (!file.value || isWorking.value) return
  isWorking.value = true
  errorMessage.value = ''
  clearResult()
  try {
    const res = await fetch('/translate/document', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        filename: file.value.name,
        file_base64: await toBase64(file.value),
        source_lang: props.t.sourceLang.value,
        target_lang: props.t.targetLang.value,
        formality: props.t.formality.value,
      }),
    })
    if (!res.ok) throw await apiError(res, 'Translation failed. Please try again.')
    const data = await res.json()
    const bytes = Uint8Array.from(atob(data.file_base64), (c) => c.charCodeAt(0))
    result.value = { url: URL.createObjectURL(new Blob([bytes])), filename: data.filename }
  } catch (err) {
    errorMessage.value = err.message || 'Something went wrong.'
  } finally {
    isWorking.value = false
  }
}

onUnmounted(clearResult)
</script>

<template>
  <div class="view">
    <header class="view-header">
      <button class="back-btn" @click="emit('back')" aria-label="Back">
        <svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <path d="M19 12H5M12 19l-7-7 7-7" />
        </svg>
      </button>
      <h2 class="view-title">Documents</h2>
    </header>

    <div class="body">
      <LanguageBar
        :source-lang="t.sourceLang.value"
        :target-lang="t.targetLang.value"
        @update:source-lang="t.sourceLang.value = $event"
        @update:target-lang="t.targetLang.value = $event"
        @swap="t.swapLanguages"
      />

      <FormalitySelect v-model="t.formality.value" />

      <label class="drop">
        <input type="file" :accept="ACCEPT" @change="pick" hidden />
        <span v-if="file" class="file-name">{{ file.name }}</span>
        <span v-else class="file-hint">Choose a file</span>
        <span class="file-types">Word, PowerPoint, Excel, PDF, text or HTML · up to 20 MB</span>
      </label>

      <p class="note">
        The layout is kept. Glossary terms aren't applied to documents. On DeepL's free plan
        each file uses at least 50,000 characters of the 500,000 monthly allowance (about 10 files a month).
      </p>

      <p v-if="errorMessage" class="error" role="alert">{{ errorMessage }}</p>

      <a v-if="result" class="download" :href="result.url" :download="result.filename">
        Download {{ result.filename }}
      </a>
    </div>

    <footer class="footer">
      <button class="translate-btn" :disabled="!file || isWorking" @click="translate">
        {{ isWorking ? 'Translating… (can take a minute)' : 'Translate document' }}
      </button>
    </footer>
  </div>
</template>

<style scoped>
.view {
  display: flex;
  flex-direction: column;
  min-height: 100dvh;
}

.view-header {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 14px 0 18px;
}

.back-btn {
  background: none;
  border: none;
  color: var(--text);
  cursor: pointer;
  padding: 0;
  display: grid;
  place-items: center;
}

.view-title {
  flex: 1;
  font-family: var(--font-display);
  font-size: 21px;
  font-weight: 600;
  margin: 0;
}

.body {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.drop {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  padding: 32px 16px;
  border: 1.5px dashed var(--border);
  border-radius: 18px;
  background: var(--surface-alt);
  cursor: pointer;
  text-align: center;
}

.file-name {
  font-weight: 600;
  word-break: break-all;
}

.file-hint {
  font-weight: 600;
  color: var(--accent);
}

.file-types,
.note {
  font-size: 13px;
  color: var(--text-muted);
}

.note {
  margin: 0;
  line-height: 1.5;
}

.error {
  color: var(--danger);
  font-size: 14px;
  margin: 0;
}

.download {
  display: block;
  text-align: center;
  padding: 14px;
  border-radius: 14px;
  border: 1px solid var(--accent);
  color: var(--accent);
  font-weight: 600;
  text-decoration: none;
  word-break: break-all;
}

.footer {
  position: sticky;
  bottom: 0;
  padding: 12px 0 24px;
  background: linear-gradient(to top, var(--bg) 62%, transparent);
}

.translate-btn {
  width: 100%;
  background: var(--accent);
  color: var(--accent-text);
  border: none;
  border-radius: 14px;
  padding: 16px;
  font-size: 17px;
  font-weight: 600;
  font-family: var(--font-display);
  cursor: pointer;
}

.translate-btn:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}
</style>

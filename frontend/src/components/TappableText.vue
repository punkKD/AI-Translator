<script setup>
import { computed, ref, watch } from 'vue'
import { quickTranslate } from '../lib/quickTranslate'
import { labelFor } from '../constants/languages'

/**
 * A translation you can tap: glossary terms are underlined (tap to see the
 * rule that produced them), any other word shows its meaning in
 * `lookupLang` (usually the language you translated from).
 */
const props = defineProps({
  text: { type: String, required: true },
  lang: { type: String, default: '' }, // language of `text`
  lookupLang: { type: String, default: '' }, // meanings are shown in this one
  terms: { type: Array, default: () => [] }, // [{term, translation, scope}]
  context: { type: String, default: 'General' },
})

const selected = ref(null) // { index, word, entry? }
const meaning = ref('')
const loading = ref(false)
const failed = ref('')
const cache = new Map()

watch(() => props.text, () => (selected.value = null))

function wordSegments(chunk) {
  if (typeof Intl !== 'undefined' && Intl.Segmenter) {
    const seg = new Intl.Segmenter(props.lang || undefined, { granularity: 'word' })
    return [...seg.segment(chunk)].map((s) => ({ text: s.segment, word: Boolean(s.isWordLike) }))
  }
  return chunk.split(/(\s+|[.,!?;:"'()]+)/).filter(Boolean).map((t) => ({ text: t, word: /\p{L}/u.test(t) }))
}

const segments = computed(() => {
  const text = props.text || ''
  // Glossary translations first (longest first so "the man of mission"
  // isn't split up by a shorter overlapping rule).
  const spans = []
  const lower = text.toLowerCase()
  const terms = [...props.terms].filter((t) => t.translation).sort((a, b) => b.translation.length - a.translation.length)
  for (const entry of terms) {
    const needle = entry.translation.toLowerCase()
    let from = 0
    while (needle && (from = lower.indexOf(needle, from)) !== -1) {
      const end = from + needle.length
      if (!spans.some((s) => from < s.end && end > s.start)) spans.push({ start: from, end, entry })
      from = end
    }
  }
  spans.sort((a, b) => a.start - b.start)

  const out = []
  let pos = 0
  for (const span of spans) {
    if (span.start > pos) out.push(...wordSegments(text.slice(pos, span.start)))
    out.push({ text: text.slice(span.start, span.end), word: true, entry: span.entry })
    pos = span.end
  }
  if (pos < text.length) out.push(...wordSegments(text.slice(pos)))
  return out
})

async function tap(seg, index) {
  if (!seg.word) return
  if (selected.value?.index === index) {
    selected.value = null
    return
  }
  selected.value = { index, word: seg.text.trim(), entry: seg.entry }
  failed.value = ''
  meaning.value = ''
  if (seg.entry || !props.lookupLang || props.lookupLang === props.lang) return

  const key = `${props.lang}|${props.lookupLang}|${seg.text.toLowerCase()}`
  if (cache.has(key)) {
    meaning.value = cache.get(key)
    return
  }
  loading.value = true
  try {
    const data = await quickTranslate(seg.text.trim(), props.lang, props.lookupLang, { context: props.context })
    meaning.value = data.translated_text
    cache.set(key, meaning.value)
  } catch (err) {
    failed.value = err.message
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="tappable">
    <p class="output-text">
      <template v-for="(seg, i) in segments" :key="i">
        <span
          v-if="seg.word"
          class="w"
          :class="{ term: seg.entry, active: selected?.index === i }"
          @click="tap(seg, i)"
        >{{ seg.text }}</span>
        <template v-else>{{ seg.text }}</template>
      </template>
    </p>

    <div v-if="selected" class="lookup" role="status">
      <template v-if="selected.entry">
        <span class="lookup-word">{{ selected.entry.term }} → {{ selected.entry.translation }}</span>
        <span class="lookup-meta">From your {{ selected.entry.scope === 'private' ? 'private' : 'public' }} glossary</span>
      </template>
      <template v-else>
        <span class="lookup-word">{{ selected.word }}</span>
        <span v-if="loading" class="lookup-meta">Looking up…</span>
        <span v-else-if="failed" class="lookup-meta">{{ failed }}</span>
        <span v-else-if="meaning" class="lookup-meaning">{{ labelFor(lookupLang) }}: {{ meaning }}</span>
      </template>
      <button class="lookup-close" @click="selected = null" aria-label="Close">✕</button>
    </div>
  </div>
</template>

<style scoped>
.output-text {
  font-size: 18px;
  line-height: 1.55;
  margin: 0;
  padding-right: 52px;
  white-space: pre-wrap;
}

.w {
  cursor: pointer;
  border-radius: 4px;
}

.w.term {
  text-decoration: underline;
  text-decoration-color: var(--accent);
  text-decoration-thickness: 2px;
  text-underline-offset: 4px;
}

.w.active {
  background: var(--accent-glow);
  outline: 1px solid var(--accent);
}

.lookup {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin-top: 12px;
  padding: 10px 36px 10px 12px;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 12px;
}

.lookup-word {
  font-weight: 600;
}

.lookup-meaning {
  color: var(--text);
}

.lookup-meta {
  font-size: 13px;
  color: var(--text-muted);
}

.lookup-close {
  position: absolute;
  top: 8px;
  right: 8px;
  background: none;
  border: none;
  color: var(--text-muted);
  cursor: pointer;
}
</style>

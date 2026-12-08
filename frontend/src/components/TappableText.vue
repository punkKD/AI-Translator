<script setup>
import { computed, ref, watch } from 'vue'
import { openWord, openedWord } from '../composables/useWordSheet'

/**
 * Text you can tap word by word: each word opens the word sheet (meaning
 * in this sentence, dictionary form, keep it). Glossary terms are
 * underlined; tapping one shows the rule that produced it.
 *
 * Used for translations, signs, menus and transcripts alike. `inline`
 * renders a plain <span> that takes the surrounding text's style.
 */
const props = defineProps({
  text: { type: String, required: true },
  lang: { type: String, default: '' }, // language of `text` ('auto' ok)
  // For a translation: the language it was translated FROM. Words in your
  // own language are then explained in that one, and can go to the glossary.
  lookupLang: { type: String, default: '' },
  terms: { type: Array, default: () => [] }, // [{term, translation, scope}]
  context: { type: String, default: 'General' },
  // Explain tapped words in this language (default: your home language).
  explainLang: { type: String, default: '' },
  inline: { type: Boolean, default: false },
})

const selected = ref(-1)
watch(() => props.text, () => (selected.value = -1))
watch(openedWord, (w) => {
  if (!w) selected.value = -1
})

function wordSegments(chunk) {
  if (typeof Intl !== 'undefined' && Intl.Segmenter) {
    const lang = props.lang && props.lang !== 'auto' ? props.lang : undefined
    const seg = new Intl.Segmenter(lang, { granularity: 'word' })
    return [...seg.segment(chunk)].map((s) => ({ text: s.segment, word: Boolean(s.isWordLike) && /\p{L}/u.test(s.segment) }))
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

function tap(seg, index, event) {
  if (!seg.word) return
  event.stopPropagation() // a tap on a word isn't a tap on its card/row
  selected.value = index
  openWord({
    word: seg.text.trim(),
    lang: props.lang || 'auto',
    sentence: props.text,
    sourceLang: props.lookupLang && props.lookupLang !== props.lang ? props.lookupLang : '',
    context: props.context,
    ...(props.explainLang ? { explainLang: props.explainLang } : {}),
    entry: seg.entry,
  })
}
</script>

<template>
  <component :is="inline ? 'span' : 'p'" :class="inline ? 'tappable-inline' : 'output-text'">
    <template v-for="(seg, i) in segments" :key="i">
      <span
        v-if="seg.word"
        class="w"
        :class="{ term: seg.entry, active: selected === i }"
        @click="tap(seg, i, $event)"
      >{{ seg.text }}</span>
      <template v-else>{{ seg.text }}</template>
    </template>
  </component>
</template>

<style scoped>
.output-text {
  font-size: 18px;
  line-height: 1.55;
  margin: 0;
  padding-right: 52px;
  white-space: pre-wrap;
}

.tappable-inline {
  white-space: pre-wrap;
}

.w {
  cursor: pointer;
  border-radius: 4px;
  -webkit-tap-highlight-color: transparent;
}

.w:hover {
  background: var(--accent-glow);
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
</style>

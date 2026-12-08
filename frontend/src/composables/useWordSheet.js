import { ref } from 'vue'

// The word sheet: one for the whole app (rendered by WordSheet in App.vue),
// opened by tapping a word anywhere -- a translation, a sign, a menu, a
// transcript.
//
// opened = {
//   word, lang,        -- the tapped word and its language ('auto' ok)
//   sentence,          -- the text it was tapped in (decides the meaning)
//   explainLang?,      -- language of the explanation (default: home language)
//   context?,          -- the setting, for "Add to glossary"
//   sourceLang?,       -- when tapping a translation: the language it came from
//   entry?,            -- a glossary rule that produced this word
// }
export const openedWord = ref(null)

export function openWord(details) {
  openedWord.value = { ...details, at: Date.now() }
}

export function closeWord() {
  openedWord.value = null
}

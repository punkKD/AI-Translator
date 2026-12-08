// Pronunciation guides shown under a translation.
//   Korean   -- Revised Romanization, syllable by syllable. Approximate:
//               sound changes between syllables (e.g. 감사합니다 sounds
//               like "gamsahamnida") aren't applied.
//   Chinese  -- pinyin with tone marks (pinyin-pro, loaded only when needed).
//   Japanese -- not supported (kanji readings need a dictionary).

const INITIALS = ['g', 'kk', 'n', 'd', 'tt', 'r', 'm', 'b', 'pp', 's', 'ss', '', 'j', 'jj', 'ch', 'k', 't', 'p', 'h']
const MEDIALS = ['a', 'ae', 'ya', 'yae', 'eo', 'e', 'yeo', 'ye', 'o', 'wa', 'wae', 'oe', 'yo', 'u', 'wo', 'we', 'wi', 'yu', 'eu', 'ui', 'i']
const FINALS = ['', 'k', 'k', 'k', 'n', 'n', 'n', 't', 'l', 'k', 'm', 'l', 'l', 'l', 'p', 'l', 'm', 'p', 'p', 't', 't', 'ng', 't', 't', 'k', 't', 'p', 't']

export function romanizeKorean(text) {
  let out = ''
  for (const ch of text) {
    const code = ch.charCodeAt(0) - 0xac00
    if (code >= 0 && code < 11172) {
      const initial = Math.floor(code / 588)
      const medial = Math.floor((code % 588) / 28)
      const final = code % 28
      out += INITIALS[initial] + MEDIALS[medial] + FINALS[final]
    } else {
      out += ch
    }
  }
  return out
}

let pinyinModule = null

export async function romanize(text, lang) {
  if (!text) return ''
  if (lang === 'ko') return romanizeKorean(text)
  if (lang === 'zh') {
    pinyinModule ??= await import('pinyin-pro')
    return pinyinModule.pinyin(text, { toneType: 'symbol', nonZh: 'consecutive' })
  }
  return ''
}

export function canRomanize(lang) {
  return lang === 'ko' || lang === 'zh'
}

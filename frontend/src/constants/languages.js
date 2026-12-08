export const LANGUAGES = [
  { code: 'auto', label: 'Detect' },
  { code: 'en', label: 'English' },
  { code: 'fr', label: 'French' },
  { code: 'es', label: 'Spanish' },
  { code: 'it', label: 'Italian' },
  { code: 'de', label: 'German' },
  { code: 'pt', label: 'Portuguese' },
  { code: 'ja', label: 'Japanese' },
  { code: 'ko', label: 'Korean' },
  { code: 'zh', label: 'Chinese' },
  { code: 'ar', label: 'Arabic' },
  { code: 'ru', label: 'Russian' },
  { code: 'pl', label: 'Polish' },
  { code: 'tr', label: 'Turkish' },
  { code: 'vi', label: 'Vietnamese' },
  { code: 'nl', label: 'Dutch' },
  { code: 'cs', label: 'Czech' },
  { code: 'id', label: 'Indonesian' },
  { code: 'uk', label: 'Ukrainian' },
  { code: 'ro', label: 'Romanian' },
  { code: 'el', label: 'Greek' },
  { code: 'hi', label: 'Hindi' },
  { code: 'he', label: 'Hebrew' },
  { code: 'fa', label: 'Persian' },
]

/** Languages valid as a translation target (everything except "Detect"). */
export const TARGET_LANGUAGES = LANGUAGES.filter((l) => l.code !== 'auto')

export function labelFor(code) {
  return LANGUAGES.find((l) => l.code === code)?.label ?? code
}

/** Short pill label, e.g. "EN" / "ZH" — used on the home screen chip. */
export function shortFor(code) {
  return code === 'auto' ? 'AUTO' : code.toUpperCase()
}

// Language code -> a representative country's flag emoji. Deliberately
// approximate for languages spoken across many countries (e.g. Arabic,
// Spanish, Portuguese) -- picks one common/populous representative rather
// than trying to detect which specific country a scan is actually from,
// since the backend only reports a language code, not a country.
const FLAGS = {
  en: '🇬🇧', fr: '🇫🇷', es: '🇪🇸', it: '🇮🇹', de: '🇩🇪', pt: '🇵🇹',
  ja: '🇯🇵', ko: '🇰🇷', zh: '🇨🇳', ar: '🇸🇦', ru: '🇷🇺', pl: '🇵🇱',
  tr: '🇹🇷', vi: '🇻🇳', nl: '🇳🇱', cs: '🇨🇿', id: '🇮🇩', uk: '🇺🇦',
  ro: '🇷🇴', el: '🇬🇷', hi: '🇮🇳', he: '🇮🇱', fa: '🇮🇷',
}

export function flagFor(code) {
  return FLAGS[code] || '🏳️'
}

const COUNTRIES = {
  en: 'United Kingdom', fr: 'France', es: 'Spain', it: 'Italy', de: 'Germany', pt: 'Portugal',
  ja: 'Japan', ko: 'Korea', zh: 'China', ar: 'Saudi Arabia', ru: 'Russia', pl: 'Poland',
  tr: 'Turkey', vi: 'Vietnam', nl: 'Netherlands', cs: 'Czechia', id: 'Indonesia', uk: 'Ukraine',
  ro: 'Romania', el: 'Greece', hi: 'India', he: 'Israel', fa: 'Iran',
}

export function countryFor(code) {
  return COUNTRIES[code] || labelFor(code)
}

// ISO 3166-1 alpha-2 codes for flagcdn.com -- a real flag IMAGE renders
// identically on every platform, unlike the flag emoji above: several
// platforms (Windows notably) don't ship proper flag glyphs in their
// default font and fall back to showing the raw two-letter code as plain
// text (e.g. literally "JP") instead of a flag. An actual image sidesteps
// that font/OS dependency entirely.
const COUNTRY_CODES = {
  en: 'gb', fr: 'fr', es: 'es', it: 'it', de: 'de', pt: 'pt',
  ja: 'jp', ko: 'kr', zh: 'cn', ar: 'sa', ru: 'ru', pl: 'pl',
  tr: 'tr', vi: 'vn', nl: 'nl', cs: 'cz', id: 'id', uk: 'ua',
  ro: 'ro', el: 'gr', hi: 'in', he: 'il', fa: 'ir',
}

export function flagImageUrl(code, width = 80) {
  const iso = COUNTRY_CODES[code]
  return iso ? `https://flagcdn.com/w${width}/${iso}.png` : null
}

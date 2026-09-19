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

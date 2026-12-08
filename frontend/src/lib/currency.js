// Home currency for menu price conversion: picked once from the phone's
// region (en-SG -> SGD), changeable from the menu results, remembered.

const KEY = 'kd-home-currency'

const BY_REGION = {
  SG: 'SGD', MY: 'MYR', ID: 'IDR', TH: 'THB', VN: 'VND', PH: 'PHP', KR: 'KRW', JP: 'JPY',
  CN: 'CNY', HK: 'HKD', TW: 'TWD', MO: 'MOP', IN: 'INR', AU: 'AUD', NZ: 'NZD', US: 'USD',
  CA: 'CAD', GB: 'GBP', IE: 'EUR', FR: 'EUR', DE: 'EUR', ES: 'EUR', IT: 'EUR', NL: 'EUR',
  BE: 'EUR', AT: 'EUR', PT: 'EUR', FI: 'EUR', GR: 'EUR', CH: 'CHF', SE: 'SEK', NO: 'NOK',
  DK: 'DKK', PL: 'PLN', CZ: 'CZK', HU: 'HUF', TR: 'TRY', IL: 'ILS', AE: 'AED', SA: 'SAR',
  ZA: 'ZAR', BR: 'BRL', MX: 'MXN',
}

// Offered in the picker; the first few are the likeliest for this app.
export const CURRENCIES = [
  'SGD', 'KRW', 'CNY', 'JPY', 'USD', 'EUR', 'GBP', 'AUD', 'MYR', 'HKD', 'TWD', 'THB', 'IDR',
  'PHP', 'INR', 'CAD', 'NZD', 'CHF',
]

export function deviceCurrency() {
  for (const tag of navigator.languages || [navigator.language]) {
    try {
      const region = new Intl.Locale(tag).maximize().region
      if (BY_REGION[region]) return BY_REGION[region]
    } catch {
      // malformed tag -- try the next
    }
  }
  return ''
}

export function loadHomeCurrency() {
  const saved = localStorage.getItem(KEY)
  return saved === null ? deviceCurrency() : saved // '' = conversion off
}

export function saveHomeCurrency(code) {
  localStorage.setItem(KEY, code || '')
}

/** "₩9,000" / "S$12.30" -- falls back to "KRW 9,000" for odd codes. */
export function formatMoney(amount, code) {
  if (amount == null || Number.isNaN(amount)) return ''
  try {
    return new Intl.NumberFormat(undefined, {
      style: 'currency',
      currency: code,
      currencyDisplay: 'narrowSymbol',
      maximumFractionDigits: amount >= 100 ? 0 : 2,
    }).format(amount)
  } catch {
    return `${code} ${amount.toLocaleString()}`
  }
}

const rates = new Map() // "KRW>SGD" -> Promise<number|null>

export function getRate(from, to) {
  if (!from || !to) return Promise.resolve(null)
  if (from === to) return Promise.resolve(1)
  const key = `${from}>${to}`
  if (!rates.has(key)) {
    const params = new URLSearchParams({ from_currency: from, to_currency: to })
    rates.set(
      key,
      fetch(`/currency-rate?${params}`)
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => d?.rate ?? null)
        .catch(() => null)
        .then((rate) => {
          if (rate == null) rates.delete(key) // let a later attempt retry
          return rate
        }),
    )
  }
  return rates.get(key)
}

import i18n from '../i18n'

/**
 * Formatting helpers for currency (Indian numbering system, 2 decimals)
 * and ISO dates without floating-point arithmetic on balances.
 */

const INR_FORMATTERS = {
  en: new Intl.NumberFormat('en-IN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }),
  kn: new Intl.NumberFormat('kn-IN-u-nu-latn', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }),
  hi: new Intl.NumberFormat('hi-IN-u-nu-latn', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }),
}

const GENERIC_FORMATTER = new Intl.NumberFormat('en-US', {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
})

function activeLangKey(): 'en' | 'kn' | 'hi' {
  const lang = (i18n.language || 'en').toLowerCase()
  if (lang.startsWith('kn')) return 'kn'
  if (lang.startsWith('hi')) return 'hi'
  return 'en'
}

export function formatMoney(
  value: number | string | null | undefined,
  currency: string | null | undefined = 'INR',
  options?: { includeCurrency?: boolean; sign?: 'auto' | 'plus' | 'none' },
): string {
  if (value === null || value === undefined || value === '') {
    return '—'
  }
  const num = typeof value === 'string' ? Number(value) : value
  if (!Number.isFinite(num)) {
    return '—'
  }
  const code = (currency || 'INR').toUpperCase()
  const formatter = code === 'INR' ? INR_FORMATTERS[activeLangKey()] : GENERIC_FORMATTER
  const formatted = formatter.format(Math.abs(num))
  const prefix =
    num < 0 ? '-' : options?.sign === 'plus' && num > 0 ? '+' : ''
  if (options?.includeCurrency === false) {
    return `${prefix}${formatted}`
  }
  return `${prefix}${code} ${formatted}`
}

export function formatNumberLocale(value: number, options?: Intl.NumberFormatOptions): string {
  const lang = activeLangKey()
  const locale = lang === 'en' ? 'en-IN' : `${lang}-IN-u-nu-latn`
  return new Intl.NumberFormat(locale, options).format(value)
}

export function formatLocalizedDate(dateStr: string | null | undefined): string {
  if (!dateStr) return '—'
  const parsed = new Date(dateStr)
  if (Number.isNaN(parsed.getTime())) return dateStr.slice(0, 10)
  const lang = activeLangKey()
  const locale = lang === 'en' ? 'en-IN' : `${lang}-IN-u-nu-latn`
  return new Intl.DateTimeFormat(locale, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  }).format(parsed)
}

/**
 * Exact integer-paise arithmetic helpers so mock balances never suffer
 * IEEE-754 floating-point drift.
 */
export function toCents(value: number | string): number {
  const str = typeof value === 'number' ? value.toFixed(2) : value.trim()
  const negative = str.startsWith('-')
  const unsigned = negative ? str.slice(1) : str
  const [wholePart = '0', fracPart = ''] = unsigned.split('.')
  const whole = Number.parseInt(wholePart || '0', 10)
  const frac = Number.parseInt((fracPart + '00').slice(0, 2), 10)
  const cents = whole * 100 + frac
  return negative ? -cents : cents
}

export function fromCents(cents: number): number {
  return Number((cents / 100).toFixed(2))
}

export function formatShortSha(sha?: string | null): string {
  if (!sha) return 'sha256:pending'
  if (sha.length <= 16) return `sha256:${sha}`
  return `sha256:${sha.slice(0, 4)}...${sha.slice(-4)}`
}

export function formatBytes(bytes?: number | null): string {
  if (!bytes || bytes <= 0) return '—'
  if (bytes < 1024) return `${bytes} B`
  const kb = Math.round(bytes / 1024)
  if (kb < 1024) return `${kb} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export function formatDateIso(dateStr: string | null | undefined): string {
  if (!dateStr) return '—'
  return dateStr.slice(0, 10)
}

export function formatTimestamp(ts: string | null | undefined): string {
  if (!ts) return '—'
  return ts.replace('T', ' ').slice(0, 16)
}

export function humanizeDocumentType(docType: string): string {
  switch (docType) {
    case 'purchase_order':
      return 'Purchase Order'
    case 'invoice':
      return 'Invoice'
    case 'grn':
      return 'GRN'
    case 'bank_statement':
      return 'Bank Statement'
    case 'delivery_note':
      return 'Delivery Note'
    case 'payment_receipt':
    case 'payment_advice':
      return 'Payment Advice'
    case 'credit_note':
      return 'Credit Note'
    case 'debit_note':
      return 'Debit Note'
    case 'contract':
      return 'Contract'
    case 'other':
    case 'unknown':
      return 'Unknown / Other'
    default:
      return docType.replace(/_/g, ' ')
  }
}

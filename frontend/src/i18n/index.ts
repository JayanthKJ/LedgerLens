import i18n from 'i18next'
import { initReactI18next } from 'react-i18next'
import en from './locales/en.json'
import kn from './locales/kn.json'
import hi from './locales/hi.json'

export type AppLanguage = 'en' | 'kn' | 'hi'

export const LANG_STORAGE_KEY = 'ledgerlens_lang_v1'

export const SUPPORTED_LANGUAGES: ReadonlyArray<{
  code: AppLanguage
  shortLabel: string
  nativeLabel: string
  englishLabel: string
}> = [
  { code: 'en', shortLabel: 'EN', nativeLabel: 'English', englishLabel: 'English' },
  { code: 'kn', shortLabel: 'ಕನ್ನಡ', nativeLabel: 'ಕನ್ನಡ', englishLabel: 'Kannada' },
  { code: 'hi', shortLabel: 'हिन्दी', nativeLabel: 'हिन्दी', englishLabel: 'Hindi' },
]

export function normalizeLanguage(raw: string | null | undefined): AppLanguage {
  if (!raw) return 'en'
  const lower = raw.toLowerCase().trim()
  if (lower.startsWith('kn')) return 'kn'
  if (lower.startsWith('hi')) return 'hi'
  return 'en'
}

export function getStoredLanguage(): AppLanguage {
  try {
    const stored = window.localStorage.getItem(LANG_STORAGE_KEY)
    if (stored === 'en' || stored === 'kn' || stored === 'hi') {
      return stored
    }
    return normalizeLanguage(window.navigator?.language)
  } catch {
    return 'en'
  }
}

export function applyDocumentLanguage(lang: AppLanguage) {
  if (typeof document !== 'undefined') {
    document.documentElement.lang = lang
  }
}

export function setAppLanguage(lang: AppLanguage) {
  const safeLang = normalizeLanguage(lang)
  try {
    window.localStorage.setItem(LANG_STORAGE_KEY, safeLang)
  } catch {
    // ignore storage errors
  }
  applyDocumentLanguage(safeLang)
  if (i18n.language !== safeLang) {
    void i18n.changeLanguage(safeLang)
  }
}

export function getActiveLocaleTag(): string {
  const lang = normalizeLanguage(i18n.language)
  return `${lang}-IN`
}

const initialLanguage = typeof window !== 'undefined' ? getStoredLanguage() : 'en'
applyDocumentLanguage(initialLanguage)

void i18n.use(initReactI18next).init({
  resources: {
    en: { translation: en },
    kn: { translation: kn },
    hi: { translation: hi },
  },
  lng: initialLanguage,
  fallbackLng: 'en',
  interpolation: {
    escapeValue: false,
  },
  returnNull: false,
})

i18n.on('languageChanged', (lng) => {
  applyDocumentLanguage(normalizeLanguage(lng))
})

export default i18n

import { useEffect, useRef, useState } from 'react'
import { Check, ChevronDown, Globe } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import {
  normalizeLanguage,
  setAppLanguage,
  SUPPORTED_LANGUAGES,
  type AppLanguage,
} from '../../i18n'
import { cn } from '../../lib/utils'

interface LanguageSelectorProps {
  className?: string
  compact?: boolean
  align?: 'left' | 'right'
}

export function LanguageSelector({
  className,
  compact = true,
  align = 'right',
}: LanguageSelectorProps) {
  const { i18n, t } = useTranslation()
  const [open, setOpen] = useState(false)
  const containerRef = useRef<HTMLDivElement>(null)
  const currentLang = normalizeLanguage(i18n.language)
  const activeEntry =
    SUPPORTED_LANGUAGES.find((item) => item.code === currentLang) ?? SUPPORTED_LANGUAGES[0]

  useEffect(() => {
    if (!open) return
    const handleOutside = (event: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setOpen(false)
      }
    }
    const handleEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setOpen(false)
      }
    }
    document.addEventListener('mousedown', handleOutside)
    document.addEventListener('keydown', handleEscape)
    return () => {
      document.removeEventListener('mousedown', handleOutside)
      document.removeEventListener('keydown', handleEscape)
    }
  }, [open])

  const handleSelect = (code: AppLanguage) => {
    setAppLanguage(code)
    setOpen(false)
  }

  return (
    <div ref={containerRef} className={cn('relative inline-flex', className)}>
      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={`${t('common.selectLanguage')}: ${activeEntry.nativeLabel}`}
        title={`${t('common.language')}: ${activeEntry.nativeLabel}`}
        className={cn(
          'inline-flex items-center justify-center gap-1.5 rounded-lg border border-border bg-surface/90 text-xs font-medium text-on-surface shadow-sm transition-colors hover:border-border-hover hover:bg-surface-elevated focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500/40',
          compact ? 'min-h-[40px] px-2.5 sm:min-h-[36px]' : 'min-h-[40px] px-3',
        )}
      >
        <Globe className="h-3.5 w-3.5 text-blue-600 dark:text-cyan-400 shrink-0" />
        <span className="truncate max-w-[72px]">{activeEntry.shortLabel}</span>
        <ChevronDown
          className={cn(
            'h-3 w-3 text-on-surface-muted transition-transform duration-150 shrink-0',
            open && 'rotate-180',
          )}
        />
      </button>

      {open && (
        <div
          role="listbox"
          aria-label={t('common.selectLanguage')}
          className={cn(
            'absolute top-full mt-1.5 z-50 w-44 rounded-xl border border-border bg-surface-elevated p-1 shadow-xl backdrop-blur-xl',
            align === 'right' ? 'right-0' : 'left-0',
          )}
        >
          {SUPPORTED_LANGUAGES.map((lang) => {
            const selected = lang.code === currentLang
            return (
              <button
                key={lang.code}
                type="button"
                role="option"
                aria-selected={selected}
                onClick={() => handleSelect(lang.code)}
                className={cn(
                  'flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left text-xs transition-colors min-h-[38px]',
                  selected
                    ? 'bg-blue-600/12 text-blue-700 font-semibold dark:bg-blue-500/15 dark:text-cyan-300'
                    : 'text-on-surface-muted hover:bg-white/[0.06] dark:hover:bg-white/[0.06] hover:text-on-surface',
                )}
              >
                <span className="flex items-center gap-2 min-w-0">
                  <span className="text-on-surface font-medium truncate">{lang.nativeLabel}</span>
                  {lang.nativeLabel !== lang.englishLabel && (
                    <span className="text-[11px] text-on-surface-subtle truncate">
                      {lang.englishLabel}
                    </span>
                  )}
                </span>
                {selected && (
                  <Check className="h-3.5 w-3.5 text-blue-600 dark:text-cyan-400 shrink-0" />
                )}
              </button>
            )
          })}
        </div>
      )}
    </div>
  )
}

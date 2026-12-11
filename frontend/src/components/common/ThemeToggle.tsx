import * as React from 'react'
import { Moon, Sun } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from '@/components/ui/tooltip'
import { useLedgerLens } from '@/hooks/useLedgerLens'
import { cn } from '@/lib/utils'

export function ThemeToggle({
  className,
  compact = true,
}: {
  className?: string
  compact?: boolean
}) {
  const { t } = useTranslation()
  const { settings, updateSettings } = useLedgerLens()

  const isDark = React.useMemo(() => {
    if (settings.themeMode === 'dark') return true
    if (settings.themeMode === 'light') return false
    if (typeof window !== 'undefined') {
      return window.matchMedia('(prefers-color-scheme: dark)').matches
    }
    return false
  }, [settings.themeMode])

  const toggle = () => {
    const nextMode = isDark ? 'light' : 'dark'
    updateSettings({ ...settings, themeMode: nextMode })
  }

  const label = isDark ? t('common.switchThemeLight') : t('common.switchThemeDark')

  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <button
          type="button"
          onClick={toggle}
          aria-label={label}
          className={cn(
            'inline-flex items-center justify-center rounded-lg border border-outline-variant bg-surface-container-low/80 text-on-surface-variant hover:text-primary hover:border-primary/45 transition-colors cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary',
            compact
              ? 'w-10 h-10 sm:w-9 sm:h-9 min-h-[36px] min-w-[36px]'
              : 'h-10 px-3',
            className,
          )}
        >
          {isDark ? (
            <Sun className="w-4 h-4 text-amber-400" aria-hidden="true" />
          ) : (
            <Moon className="w-4 h-4 text-primary" aria-hidden="true" />
          )}
        </button>
      </TooltipTrigger>
      <TooltipContent side="bottom">{label}</TooltipContent>
    </Tooltip>
  )
}

import type {
  DataMode,
  ThemeMode,
  WorkspaceSettings,
} from '@/types/ledgerlens'

const SETTINGS_KEY = 'ledgerlens_workspace_settings_v1'
const THEME_KEY = 'ledgerlens_theme_v1'
const ENV_MODE_KEY = 'ledgerlens_env_data_mode_v1'

export function getEnvDataMode(): DataMode {
  const raw = (import.meta.env.VITE_DATA_MODE as string | undefined) ?? 'mock'
  const normalized = raw.trim().toLowerCase()
  if (normalized !== 'mock' && normalized !== 'api') {
    throw new Error(
      `Unsupported VITE_DATA_MODE="${raw}". Expected "mock" or "api".`,
    )
  }
  return normalized
}

export function getDefaultSettings(): WorkspaceSettings {
  return {
    organisationName: 'ABC Manufacturing Pvt Ltd',
    syntheticTaxId: '27AABCA1234F1Z5',
    reviewerLabel: 'Ananya Rao (Finance Ops)',
    defaultCurrency: 'INR',
    dataMode: getEnvDataMode(),
    nullCurrencyGuard: true,
    duplicateChecksumGuard: true,
    exactReferenceAutoConfirm: true,
    enforceAllocationCeiling: true,
    themeMode: 'system',
  }
}

export function loadWorkspaceSettings(): WorkspaceSettings {
  const defaults = getDefaultSettings()
  const envMode = defaults.dataMode
  try {
    const prevEnvMode = localStorage.getItem(ENV_MODE_KEY)
    const envChanged = prevEnvMode !== envMode
    localStorage.setItem(ENV_MODE_KEY, envMode)

    const raw = localStorage.getItem(SETTINGS_KEY)
    if (!raw) return defaults
    const parsed = JSON.parse(raw) as Partial<WorkspaceSettings>
    const resolvedDataMode = envChanged
      ? envMode
      : parsed.dataMode === 'api' || parsed.dataMode === 'mock'
        ? parsed.dataMode
        : envMode
    const next: WorkspaceSettings = {
      ...defaults,
      ...parsed,
      defaultCurrency: 'INR',
      dataMode: resolvedDataMode,
      themeMode:
        parsed.themeMode === 'light' ||
        parsed.themeMode === 'dark' ||
        parsed.themeMode === 'system'
          ? parsed.themeMode
          : defaults.themeMode,
    }
    if (envChanged) {
      localStorage.setItem(SETTINGS_KEY, JSON.stringify(next))
    }
    return next
  } catch {
    return defaults
  }
}

export function saveWorkspaceSettings(next: WorkspaceSettings): void {
  try {
    localStorage.setItem(SETTINGS_KEY, JSON.stringify(next))
    localStorage.setItem(THEME_KEY, next.themeMode)
  } catch {
    // ignore storage errors
  }
  applyThemeMode(next.themeMode)
}

export function applyThemeMode(mode: ThemeMode): void {
  const resolvedDark =
    mode === 'dark' ||
    (mode === 'system' &&
      typeof window !== 'undefined' &&
      window.matchMedia('(prefers-color-scheme: dark)').matches)
  document.documentElement.classList.toggle('dark', resolvedDark)
  const meta = document.querySelector('meta[name="color-scheme"]')
  if (meta) {
    meta.setAttribute('content', resolvedDark ? 'dark' : 'light')
  }
}

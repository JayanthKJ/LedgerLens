import type { LedgerLensDataProvider } from './dataProvider'
import { apiProvider } from './apiProvider'
import { mockProvider } from './mockProvider'
import { getEnvDataMode, loadWorkspaceSettings } from './settingsStore'

export type { LedgerLensDataProvider } from './dataProvider'
export { apiProvider } from './apiProvider'
export { mockProvider } from './mockProvider'

/**
 * Validates VITE_DATA_MODE at startup and selects mockProvider or apiProvider,
 * allowing runtime switching from Workspace Settings.
 */
getEnvDataMode()

export function getActiveDataProvider(): LedgerLensDataProvider {
  const settings = loadWorkspaceSettings()
  return settings.dataMode === 'api' ? apiProvider : mockProvider
}

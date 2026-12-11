import * as React from 'react'

export type SceneThemeMode =
  | 'home'
  | 'login'
  | 'overview'
  | 'documents'
  | 'reconciliation'
  | 'verification'
  | 'discrepancies'
  | 'graph'
  | 'reports'
  | 'settings'

interface SceneThemeContextValue {
  sceneMode: SceneThemeMode
  setSceneMode: (mode: SceneThemeMode) => void
  scrollProgressRef: React.MutableRefObject<number>
}

const SceneThemeContext = React.createContext<SceneThemeContextValue | null>(null)

export function SceneThemeProvider({
  children,
}: {
  children: React.ReactNode
}) {
  const [sceneMode, setSceneMode] = React.useState<SceneThemeMode>('home')
  const scrollProgressRef = React.useRef<number>(0)

  const value = React.useMemo<SceneThemeContextValue>(
    () => ({
      sceneMode,
      setSceneMode,
      scrollProgressRef,
    }),
    [sceneMode],
  )

  return (
    <SceneThemeContext.Provider value={value}>
      {children}
    </SceneThemeContext.Provider>
  )
}

export function useSceneTheme(): SceneThemeContextValue {
  const ctx = React.useContext(SceneThemeContext)
  if (!ctx) {
    throw new Error('useSceneTheme must be used inside SceneThemeProvider')
  }
  return ctx
}

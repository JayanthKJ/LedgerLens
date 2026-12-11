import { create } from 'zustand'

export type DatePreset = 'all' | '7d' | '30d' | 'custom'
export type SmartStatusFilter = 'all' | 'confirmed' | 'pending_review' | 'needs_review'

const SIDEBAR_OPEN_KEY = 'ledgerlens_sidebar_open_v1'

function loadInitialSidebarOpen(): boolean {
  try {
    const saved = localStorage.getItem(SIDEBAR_OPEN_KEY)
    return saved === null ? true : saved === 'true'
  } catch {
    return true
  }
}

interface UiState {
  sidebarOpen: boolean
  setSidebarOpen: (open: boolean) => void
  commandOpen: boolean
  setCommandOpen: (open: boolean) => void
  datePreset: DatePreset
  dateFrom: string
  dateTo: string
  setDatePreset: (preset: DatePreset) => void
  setDateRange: (from: string, to: string) => void
  statusFilter: SmartStatusFilter
  setStatusFilter: (status: SmartStatusFilter) => void
  resetFilters: () => void
}

export const useUiStore = create<UiState>((set) => ({
  sidebarOpen: loadInitialSidebarOpen(),
  setSidebarOpen: (open) => {
    try {
      localStorage.setItem(SIDEBAR_OPEN_KEY, String(open))
    } catch {
      // ignore storage failure
    }
    set({ sidebarOpen: open })
  },
  commandOpen: false,
  setCommandOpen: (open) => set({ commandOpen: open }),
  datePreset: 'all',
  dateFrom: '',
  dateTo: '',
  setDatePreset: (preset) => {
    if (preset === 'all') {
      set({ datePreset: 'all', dateFrom: '', dateTo: '' })
      return
    }
    if (preset === '7d' || preset === '30d') {
      const days = preset === '7d' ? 7 : 30
      const end = new Date()
      const start = new Date(end)
      start.setDate(end.getDate() - days)
      set({
        datePreset: preset,
        dateFrom: start.toISOString().slice(0, 10),
        dateTo: end.toISOString().slice(0, 10),
      })
      return
    }
    set({ datePreset: 'custom' })
  },
  setDateRange: (from, to) =>
    set({
      datePreset: from || to ? 'custom' : 'all',
      dateFrom: from,
      dateTo: to,
    }),
  statusFilter: 'all',
  setStatusFilter: (statusFilter) => set({ statusFilter }),
  resetFilters: () =>
    set({
      datePreset: 'all',
      dateFrom: '',
      dateTo: '',
      statusFilter: 'all',
    }),
}))

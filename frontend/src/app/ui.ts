import { create } from 'zustand'

/** Which invoices a person wants to chase. */
export type StartScope = { type: 'invoice'; numbers: string[] } | { type: 'customer'; slug: string } | { type: 'group'; id: string }

interface UiState {
  sidebarOpen: boolean
  sidebarHidden: boolean
  searchOpen: boolean
  startScope: StartScope | null
  questions: { id: number; text: string }[]
  setSidebarOpen: (open: boolean) => void
  setSidebarHidden: (hidden: boolean) => void
  setSearchOpen: (open: boolean) => void
  openStart: (scope?: StartScope) => void
  closeStart: () => void
  ask: (text: string) => void
  clearQuestions: () => void
}

export const useUi = create<UiState>()((set, get) => ({
  sidebarOpen: false,
  sidebarHidden: false,
  searchOpen: false,
  startScope: null,
  questions: [],
  setSidebarOpen: (sidebarOpen) => set({ sidebarOpen }),
  setSidebarHidden: (sidebarHidden) => set({ sidebarHidden }),
  setSearchOpen: (searchOpen) => set({ searchOpen }),
  openStart: (startScope = { type: 'group', id: 'ready' }) => set({ startScope, sidebarOpen: false }),
  closeStart: () => set({ startScope: null }),
  ask: (text) => set({ questions: [...get().questions, { id: Date.now(), text }] }),
  clearQuestions: () => set({ questions: [] }),
}))

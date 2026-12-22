import { create } from 'zustand'

export interface NoticeState {
  notice: { id: number; text: string; tone: 'done' | 'problem' } | null
  show: (text: string, tone?: 'done' | 'problem') => void
  dismiss: () => void
}

export const useNotices = create<NoticeState>()((set, get) => ({
  notice: null,
  show: (text, tone = 'done') => set({ notice: { id: (get().notice?.id ?? 0) + 1, text, tone } }),
  dismiss: () => set({ notice: null }),
}))

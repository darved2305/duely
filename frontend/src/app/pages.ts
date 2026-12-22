import { ArrowsLeftRight, Brain, ChatsCircle, EnvelopeSimple, GearSix, type Icon, PaperPlaneTilt, Pulse, Receipt, SunHorizon, Tray, UsersThree } from '@phosphor-icons/react'

export interface Page {
  path: string
  label: string
  icon: Icon
}

export const pages = {
  today: { path: '/', label: 'Today', icon: SunHorizon },
  attention: { path: '/attention', label: 'Needs attention', icon: Tray },
  invoices: { path: '/invoices', label: 'All invoices', icon: Receipt },
  replies: { path: '/replies', label: 'Replies', icon: EnvelopeSimple },
  payments: { path: '/payments', label: 'Payments', icon: ArrowsLeftRight },
  followUps: { path: '/follow-ups', label: 'Follow-ups', icon: PaperPlaneTilt },
  customers: { path: '/customers', label: 'Customers', icon: UsersThree },
  activity: { path: '/activity', label: 'Activity', icon: Pulse },
  ask: { path: '/ask', label: 'Ask the agent', icon: ChatsCircle },
  learned: { path: '/learned', label: 'What it has learned', icon: Brain },
  settings: { path: '/settings', label: 'Settings', icon: GearSix },
} satisfies Record<string, Page>

export const pageAt = (pathname: string): Page =>
  Object.values(pages).find((page) => page.path !== '/' && pathname.startsWith(page.path)) ?? pages.today

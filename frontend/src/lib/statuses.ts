import {
  CalendarCheck,
  CalendarX,
  CheckCircle,
  type Icon,
  HandPalm,
  Hourglass,
  PaperPlaneTilt,
  Prohibit,
  Question,
  SpeakerSlash,
  Warning,
  XCircle,
} from '@phosphor-icons/react'
import type { ActionName, ClaimKind, Status } from '@/api/types'
import type { Tone } from './tones'

export interface StatusLabel {
  label: string
  /** The heading for a group of these. */
  plural: string
  tone: Tone
  icon: Icon
}

/** One colour means one thing: blue is promised, green is paid, red is disputed, orange needs a check. */
export const statuses: Record<Status, StatusLabel> = {
  chasing: { label: 'Chasing', plural: 'Chasing', tone: 'purple', icon: PaperPlaneTilt },
  promised: { label: 'Promised', plural: 'Promised', tone: 'blue', icon: CalendarCheck },
  confirming: { label: 'Waiting for confirmation', plural: 'Says paid', tone: 'orange', icon: Hourglass },
  disputed: { label: 'Disputed', plural: 'Disputes', tone: 'red', icon: Warning },
  promise_missed: { label: 'Promise date passed', plural: 'Promise date passed', tone: 'orange', icon: CalendarX },
  no_reply: { label: 'No answer', plural: 'No answer', tone: 'gray', icon: SpeakerSlash },
  opted_out: { label: 'Asked us to stop', plural: 'Asked us to stop', tone: 'gray', icon: HandPalm },
  unsure: { label: 'Needs a person', plural: 'Needs a person', tone: 'orange', icon: Question },
  not_started: { label: 'Not started', plural: 'Not started', tone: 'gray', icon: Prohibit },
  paid: { label: 'Paid', plural: 'Paid', tone: 'green', icon: CheckCircle },
  closed: { label: 'Closed', plural: 'Closed', tone: 'gray', icon: XCircle },
}

/** The order a person works through them. */
export const attentionOrder: Status[] = ['confirming', 'disputed', 'promise_missed', 'unsure', 'opted_out', 'no_reply']
export const statusOrder: Status[] = ['chasing', 'promised', ...attentionOrder, 'not_started', 'paid', 'closed']

export const claimLabels: Record<ClaimKind, string> = { promise: 'Promise', dispute: 'Dispute', paid: 'Says paid', other: 'Something else' }
export const claimTones: Record<ClaimKind, Tone> = { promise: 'blue', dispute: 'red', paid: 'orange', other: 'gray' }

export const actionLabels: Record<ActionName, string> = {
  start: 'Start chasing',
  confirm_payment: 'Payment received',
  not_received: 'Not received',
  resolve_dispute: 'Dispute resolved',
  resume: 'Resume chasing',
  record_promise: 'Record a promise',
  mark_disputed: 'Mark as disputed',
  stop: 'Stop chasing',
  close: 'Close invoice',
}

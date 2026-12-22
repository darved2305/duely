import { CalendarCheck, EnvelopeOpen, HandPalm, type Icon, Hourglass, PaperPlaneTilt, Play, Question, SpeakerSlash, UserCircle, Warning, WarningCircle } from '@phosphor-icons/react'
import type { ActivityEvent, Status } from '@/api/types'
import type { Tone } from '@/lib/tones'

const tints: Record<Tone, string> = {
  blue: 'bg-blue text-white',
  green: 'bg-green text-white',
  orange: 'bg-orange text-black',
  purple: 'bg-purple text-white',
  red: 'bg-red text-white',
  gray: 'bg-raised-strong text-ink-2',
}

const byStatus: Partial<Record<Status, { icon: Icon; tone: Tone }>> = {
  promised: { icon: CalendarCheck, tone: 'blue' },
  disputed: { icon: Warning, tone: 'red' },
  confirming: { icon: Hourglass, tone: 'orange' },
  promise_missed: { icon: WarningCircle, tone: 'orange' },
  no_reply: { icon: SpeakerSlash, tone: 'gray' },
  opted_out: { icon: HandPalm, tone: 'gray' },
  unsure: { icon: Question, tone: 'orange' },
}

/** The picture for an event. A person always looks the same, so their decisions stand out. */
export function eventLook(event: ActivityEvent): { icon: Icon; className: string } {
  const pick = (icon: Icon, tone: Tone) => ({ icon, className: tints[tone] })
  if (event.actor === 'person') return { icon: event.title === 'Chasing started' ? Play : UserCircle, className: 'bg-ink text-surface' }
  if (event.kind === 'email_sent') return pick(PaperPlaneTilt, 'purple')
  if (event.kind === 'email_failed') return pick(WarningCircle, 'red')
  const changed = event.status_after && event.status_after !== event.status_before ? byStatus[event.status_after] : undefined
  if (changed) return pick(changed.icon, changed.tone)
  return event.kind === 'reply_read' ? pick(EnvelopeOpen, 'gray') : pick(Question, 'gray')
}

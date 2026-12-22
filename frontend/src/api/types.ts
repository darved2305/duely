/** What the API returns. Kept next to the calls that use it. */

export type Status =
  | 'not_started'
  | 'chasing'
  | 'promised'
  | 'promise_missed'
  | 'disputed'
  | 'confirming'
  | 'no_reply'
  | 'opted_out'
  | 'unsure'
  | 'paid'
  | 'closed'

export type ActionName =
  | 'start'
  | 'confirm_payment'
  | 'not_received'
  | 'resolve_dispute'
  | 'resume'
  | 'record_promise'
  | 'mark_disputed'
  | 'stop'
  | 'close'

export type ClaimKind = 'promise' | 'dispute' | 'paid' | 'other'
export type Moment = string
export type Day = string

export interface PromisePart {
  due_on: Day
  amount: number | null
  is_estimate: boolean
}

export interface Invoice {
  number: string
  customer: string
  customer_slug: string
  contact_name: string
  email: string
  amount: number
  received: number
  credited: number
  balance: number
  invoiced_on: Day
  due_on: Day
  status: Status
  reason: string
  status_since: Moment | null
  steps_sent: number
  cycle: number
  chasing_since: Moment | null
  next_timer: 'send_step' | 'flag_silence' | 'check_promise' | null
  next_at: Moment | null
  promise: PromisePart[]
  claimed_amount: number | null
  actions: ActionName[]
  version: number
}

export interface TrackedInvoice extends Invoice {
  emails: { step: number; status: string; at: Moment }[]
  replies: { kind: ClaimKind; at: Moment }[]
}

export interface Statement {
  kind: ClaimKind
  topic: string | null
  summary: string
  quote: string
  paid_amount: number | null
  payment_reference: string | null
  depends_on: string | null
  new_contact: string | null
}

export interface Reply {
  id: string
  from: string
  subject: string
  text: string
  attachments: string[]
  at: Moment
  matched_by: string | null
  status: string
}

export interface ReplyAbout extends Reply {
  corrected: boolean
  statement: Statement | null
  also_about: string[]
}

export interface Check {
  name: string
  passed: boolean
  detail: string
}

export interface Attempt {
  source: 'shortcut' | 'cache' | 'model'
  model: string | null
  accepted: boolean
  checks: Check[]
  error: string | null
  latency_ms: number
  tokens: number
  cached_tokens: number
  cost_usd: number | null
}

export interface SentEmail {
  id: string
  cycle: number
  step: number
  step_name: string
  to: string
  subject: string
  body: string
  status: string
  problem: string | null
  at: Moment
}

export type EventKind = 'email_sent' | 'email_failed' | 'reply_read' | 'status_changed' | 'person_acted'

export interface ActivityEvent {
  id: number
  kind: EventKind
  actor: 'agent' | 'customer' | 'person'
  title: string
  reason: string
  invoice_no: string | null
  customer: string | null
  reply_id: string | null
  email_id: string | null
  status_before: Status | null
  status_after: Status | null
  at: Moment
  business_at: Moment
  reply_text?: string | null
}

export interface InvoiceDetail extends TrackedInvoice {
  emails_sent: SentEmail[]
  /** `read_again_at` is set while the models are too busy to read this one. */
  conversation: (ReplyAbout & { attempts: Attempt[]; read_again_at: Moment | null })[]
  events: ActivityEvent[]
  other_invoices: Invoice[]
}

export interface CustomerDetail {
  name: string
  slug: string
  contact_name: string
  email: string
  stopped: boolean
  invoices: TrackedInvoice[]
  replies: (Reply & { statements: (Statement & { invoice_no: string })[] })[]
}

export interface ClockState {
  anchor_real: Moment
  anchor_business: Moment
  seconds_per_day: number
  paused: boolean
}

export interface Overview {
  statuses: Partial<Record<Status, { count: number; balance: number }>>
  received: number
  needs_attention: number
  reading_now: number
  payments_open: number
  clock: ClockState
}

export interface AgentState {
  /** Only with the built-in mail server: answer as a customer from the page. */
  can_play_customer: boolean
  workers: number
  inbox: string
  models: { name: string; resting: boolean }[]
}

export type AttentionItem = Invoice & { last_reply: ReplyAbout | null }

export interface Attention {
  items: AttentionItem[]
  strays: Reply[]
}

export interface Page<T> {
  items: T[]
  next: number | null
}

export interface Step {
  number: number
  name: string
  day: number
  subject: string
  body: string
}

export interface Playbooks {
  everyone: Step[]
  /** The steps in playbook.json, before anyone changed them. */
  supplied: Step[]
  customers: Record<string, Step[]>
  reply_window: number
}

export interface ReplyItem extends Reply {
  customer: string | null
  customer_slug: string | null
  invoice_no: string | null
  corrected: boolean
  statements: (Statement & { invoice_no: string })[]
  waiting: string[]
}

export interface ReplyDetail extends ReplyItem {
  attempts: Attempt[]
  invoices: Invoice[]
}

export interface Allocation {
  invoice: string
  amount: number
  credit: number
  credit_reason: 'TDS' | 'Credit note' | null
}

export type PaymentStatus = 'open' | 'matched' | 'unidentified' | 'not_customer'

export interface BankPayment {
  id: string
  received_on: Day
  amount: number
  reference: string
  narration: string
  sender: string
  status: PaymentStatus
  version: number
  customer: string | null
  customer_slug: string | null
  allocations: Allocation[]
  advance: number
  suggestion: {
    strength: 'certain' | 'likely' | 'unknown' | 'not_customer'
    summary: string
    customer: string | null
    customer_slug: string | null
    clues: { supports: boolean; text: string }[]
    allocations: Allocation[]
  } | null
}

export interface Lesson {
  id: number
  kind: 'reading' | 'name'
  text: string
  source: string
  times_used: number
  customer: string | null
  customer_slug: string | null
}

export interface Answer {
  text: string
  rows: { id: string; title: string; detail: string; amount: number | null; status: Status | null; href: string }[]
  note: string | null
  link: { label: string; href: string } | null
}

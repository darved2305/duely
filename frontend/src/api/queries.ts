import { keepPreviousData, QueryClient, useInfiniteQuery, useMutation, useQuery } from '@tanstack/react-query'
import { useNotices } from '@/lib/notices'
import { get, patch, post, put, remove } from './client'
import type {
  ActionName,
  ActivityEvent,
  Allocation,
  Answer,
  BankPayment,
  ClaimKind,
  Lesson,
  ReplyDetail,
  ReplyItem,
  Step,
  AgentState,
  Attention,
  ClockState,
  CustomerDetail,
  EventKind,
  InvoiceDetail,
  Overview,
  Page,
  Playbooks,
  TrackedInvoice,
} from './types'

export const queryClient = new QueryClient({
  defaultOptions: {
    // The server says when something changes, so nothing is fetched on a timer. Coming back to a tab checks once
    // more, which costs nothing when nothing has changed.
    queries: { staleTime: Infinity, retry: 1, refetchOnWindowFocus: 'always' },
  },
})

export const refresh = () => queryClient.invalidateQueries({ queryKey: ['live'] })

export const useOverview = () => useQuery({ queryKey: ['live', 'overview'], queryFn: () => get<Overview>('/overview') })
/** Asked for on a timer, because an agent that has died cannot say so. */
export const useAgent = () => useQuery({ queryKey: ['agent'], queryFn: () => get<AgentState>('/agent'), refetchInterval: 5000 })
export const useAttention = () => useQuery({ queryKey: ['live', 'attention'], queryFn: () => get<Attention>('/attention') })
export const usePlaybooks = () => useQuery({ queryKey: ['live', 'playbooks'], queryFn: () => get<Playbooks>('/playbooks') })

/** The steps one customer gets, and the day silence is flagged. */
export function usePlaybook(slug?: string) {
  const playbooks = usePlaybooks().data
  if (!playbooks) return undefined
  const steps = (slug ? playbooks.customers[slug] : undefined) ?? playbooks.everyone
  return { steps, silence_day: (steps.at(-1)?.day ?? 0) + playbooks.reply_window }
}

const list = <T>(key: string) => ({ queryKey: ['live', key], queryFn: () => get<{ items: T[] }>(`/${key}`).then((page) => page.items) })
export const useReplies = () => useQuery(list<ReplyItem>('replies'))
export const usePayments = () => useQuery(list<BankPayment>('payments'))
export const useLessons = () => useQuery(list<Lesson>('lessons'))
export const useReply = (id: string | undefined) =>
  useQuery({ queryKey: ['live', 'reply', id], queryFn: () => get<ReplyDetail>(`/replies/${id}`), enabled: Boolean(id) })
export const useBankFor = (number: string) =>
  useQuery({ queryKey: ['live', 'bank', number], queryFn: () => get<{ items: BankPayment[] }>(`/invoices/${number}/bank`).then((page) => page.items) })
export const useRunning = (owner: string) =>
  useQuery({ queryKey: ['live', 'running', owner], queryFn: () => get<{ invoices: number }>(`/playbooks/${owner}/running`).then((page) => page.invoices) })
export const useInvoices = () =>
  useQuery({
    queryKey: ['live', 'invoices'],
    queryFn: () => get<{ items: TrackedInvoice[] }>('/invoices').then((page) => page.items),
  })
export const useInvoice = (number: string | undefined) =>
  useQuery({
    queryKey: ['live', 'invoice', number],
    queryFn: () => get<InvoiceDetail>(`/invoices/${number}`),
    enabled: Boolean(number),
    placeholderData: (previous) => (previous?.number === number ? previous : undefined),
  })

export const useCustomer = (slug: string | undefined) =>
  useQuery({
    queryKey: ['live', 'customer', slug],
    queryFn: () => get<CustomerDetail>(`/customers/${slug}`),
    enabled: Boolean(slug),
  })

export const useActivity = (kind: EventKind | 'all') =>
  useInfiniteQuery({
    queryKey: ['live', 'activity', kind],
    initialPageParam: null as number | null,
    queryFn: ({ pageParam }) => {
      const params = new URLSearchParams()
      if (kind !== 'all') params.set('kind', kind)
      if (pageParam) params.set('before', String(pageParam))
      return get<Page<ActivityEvent>>(`/activity?${params}`)
    },
    getNextPageParam: (page) => page.next,
    placeholderData: keepPreviousData,
  })

export type ActionRequest = { action: ActionName; note?: string; amount?: number | null; credit?: number; due_on?: string }

export const useAct = (invoice: { number: string; version: number }) => {
  const notify = useNotices((state) => state.show)
  return useMutation({
    mutationFn: (request: ActionRequest) =>
      post<InvoiceDetail>(
        `/invoices/${invoice.number}/actions`,
        { version: invoice.version, ...request },
        // The same click, however often it is sent, counts once.
        { 'Idempotency-Key': crypto.randomUUID() },
      ),
    onSuccess: (updated) => {
      const last = updated.events.at(-1)
      notify(last ? `${updated.number}: ${last.title}` : `${updated.number} updated`)
      return refresh()
    },
    onError: (error) => {
      notify(error.message, 'problem')
      return refresh()
    },
  })
}

const useTell = <T, R>(send: (value: T) => Promise<R>, done?: (result: R) => string) => {
  const notify = useNotices((state) => state.show)
  return useMutation({
    mutationFn: send,
    onSuccess: (result) => {
      if (done) notify(done(result))
      return refresh()
    },
    onError: (error) => notify(error.message, 'problem'),
  })
}

export const useStartChasing = () =>
  useTell(
    ({ invoices, on }: { invoices?: string[]; on?: string } = {}) => post<{ started: number }>('/chasing', { invoices, on }),
    ({ started }) => `Chasing started on ${started} ${started === 1 ? 'invoice' : 'invoices'}`,
  )

export const useChangeClock = () =>
  useTell((change: { seconds_per_day?: number; paused?: boolean; skip_to_next?: boolean }) => patch<ClockState>('/clock', change))

export const useChangeContact = () =>
  useTell(
    ({ number, email }: { number: string; email: string }) => put<void>(`/invoices/${number}/contact`, { email }),
    () => 'Contact address changed',
  )

export const useAssignReply = () =>
  useTell(
    ({ id, invoice }: { id: string; invoice: string }) => post<void>(`/replies/${id}/assign`, { invoice }),
    () => 'The agent is reading it now',
  )

export const useDismissReply = () =>
  useTell(
    (id: string) => post<void>(`/replies/${id}/dismiss`, {}),
    () => 'Email dismissed',
  )

export interface Correction {
  id: string
  invoice: string
  kind: ClaimKind
  wants_to_stop?: boolean
  due_on?: string
  amount?: number
  lesson?: string
}

export const useCorrect = () =>
  useTell(
    ({ id, ...correction }: Correction) => post<void>(`/replies/${id}/correct`, correction),
    () => 'Reading corrected',
  )

export const useMatch = () =>
  useTell(
    ({ payment, ...match }: { payment: BankPayment; customer: string; allocations: Allocation[]; remember?: boolean }) =>
      post<void>(`/payments/${payment.id}/match`, { version: payment.version, ...match }),
    () => 'Payment matched',
  )

export const useMatchCertain = () =>
  useTell(
    () => post<{ matched: number }>('/payments/match-certain', {}),
    ({ matched }) => `${matched} ${matched === 1 ? 'payment' : 'payments'} matched`,
  )

export const useSetAside = () =>
  useTell(
    ({ payment, status }: { payment: BankPayment; status: 'open' | 'unidentified' | 'not_customer' }) =>
      post<void>(`/payments/${payment.id}/set-aside`, { version: payment.version, status }),
    () => 'Payment updated',
  )

export const useSaveSteps = () =>
  useTell(
    ({ owner, steps }: { owner: string; steps: Step[] }) =>
      put<void>(`/playbooks/${owner}`, { steps: steps.map(({ name, day, subject, body }) => ({ name, day, subject, body })) }),
    () => 'Email steps saved',
  )

export const useResetSteps = () =>
  useTell(
    (owner: string) => remove(`/playbooks/${owner}`),
    () => 'Back to the standard steps',
  )

export const useTeach = () =>
  useTell(
    (lesson: { kind: 'reading' | 'name'; text?: string; customer?: string; alias?: string }) => post<void>('/lessons', lesson),
    () => 'The agent will remember that',
  )

export const useChangeLesson = () => useTell(({ id, text }: { id: number; text: string }) => patch<void>(`/lessons/${id}`, { text }))
export const useForget = () =>
  useTell(
    (id: number) => remove(`/lessons/${id}`),
    () => 'Forgotten',
  )

export const askAgent = (question: string) => post<Answer>('/ask', { question })

export const usePlayCustomer = (number: string) =>
  useTell(
    (text: string) => post<void>(`/invoices/${number}/play-customer`, { text }),
    () => 'Email sent. The agent is reading it',
  )

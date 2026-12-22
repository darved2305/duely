import type { Status } from '@/api/types'
import { Pill } from '@/components/ui/Pill'
import { statuses } from '@/lib/statuses'

export function StatusPill({ status }: { status: Status }) {
  const { label, tone } = statuses[status]
  return <Pill tone={tone}>{label}</Pill>
}

import { ListBullets, Path } from '@phosphor-icons/react'
import { useSearchParams } from 'react-router'
import { pages } from '@/app/pages'
import { PageHeader } from '@/components/layout/PageHeader'
import { type TabItem, Tabs } from '@/components/ui/Tabs'
import { InvoiceTable } from './InvoiceTable'
import { StepsEditor } from './StepsEditor'

type View = 'invoices' | 'steps'

const tabs: readonly TabItem<View>[] = [
  { value: 'invoices', label: 'Who to chase', icon: ListBullets },
  { value: 'steps', label: 'Steps and emails', icon: Path },
]

export function FollowUpsPage() {
  const [params, setParams] = useSearchParams()
  const view: View = params.get('view') === 'steps' ? 'steps' : 'invoices'
  return (
    <>
      <PageHeader title="Follow-ups" icon={pages.followUps.icon} />
      <Tabs label="Follow-ups" items={tabs} value={view} onChange={(next) => setParams(next === 'steps' ? { view: 'steps' } : {})} />
      {view === 'steps' ? <StepsEditor /> : <InvoiceTable />}
    </>
  )
}

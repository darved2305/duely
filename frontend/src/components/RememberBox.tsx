import { Checkbox } from '@/components/ui/Field'

/** Shows exactly what the agent would learn, before it learns it. */
export function RememberBox({ text, checked, onChange }: { text: string; checked: boolean; onChange: (checked: boolean) => void }) {
  return (
    <label className="flex cursor-pointer items-start gap-3 rounded-lg bg-raised px-3.5 py-3">
      <Checkbox className="mt-0.5" checked={checked} onChange={(event) => onChange(event.target.checked)} />
      <span>
        <span className="block font-medium">Remember this for next time</span>
        <span className="block text-pretty text-ink-2">{text}</span>
      </span>
    </label>
  )
}

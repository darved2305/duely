import { CheckCircle, Warning, X } from '@phosphor-icons/react'
import { AnimatePresence, motion } from 'motion/react'
import { useEffect } from 'react'
import { useNotices } from '@/lib/notices'

const VISIBLE_MS = 5000

/** Says what just happened. */
export function Notice() {
  const { notice, dismiss } = useNotices()
  const id = notice?.id

  useEffect(() => {
    if (id === undefined) return
    const timer = window.setTimeout(dismiss, VISIBLE_MS)
    return () => window.clearTimeout(timer)
  }, [id, dismiss])

  return (
    <div role="status" className="pointer-events-none fixed inset-x-4 bottom-6 z-50 flex justify-center">
      <AnimatePresence mode="popLayout">
        {notice ? (
          <motion.div
            key={notice.id}
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 6 }}
            transition={{ duration: 0.18 }}
            className="pointer-events-auto flex max-w-lg items-center gap-2.5 rounded-xl bg-ink py-1.5 pr-1.5 pl-3.5 text-surface shadow-xl"
          >
            {notice.tone === 'done' ? (
              <CheckCircle weight="fill" className="size-4 shrink-0" />
            ) : (
              <Warning weight="fill" className="size-4 shrink-0 text-orange" />
            )}
            <p className="text-pretty">{notice.text}</p>
            <button type="button" aria-label="Dismiss" onClick={dismiss} className="flex size-8 shrink-0 items-center justify-center rounded-lg hover:bg-surface/12">
              <X weight="bold" className="size-3.5" />
            </button>
          </motion.div>
        ) : null}
      </AnimatePresence>
    </div>
  )
}

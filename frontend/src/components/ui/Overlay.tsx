import { AnimatePresence, motion } from 'motion/react'
import { type ReactNode, useEffect, useRef } from 'react'
import { cx } from '@/lib/cx'

interface OverlayProps {
  open: boolean
  onClose: () => void
  label: string
  /** A panel slides in from the side. A palette drops in near the top. */
  shape: 'panel' | 'palette' | 'drawer'
  children: ReactNode
}

const shapes = {
  panel: {
    className: 'inset-y-0 right-0 w-full max-w-[520px] border-l sm:inset-y-2 sm:right-2 sm:rounded-xl sm:border',
    hidden: { x: '100%' },
    shown: { x: 0 },
  },
  drawer: { className: 'inset-y-0 left-0 w-64 border-r', hidden: { x: '-100%' }, shown: { x: 0 } },
  palette: {
    className: 'inset-x-4 top-[12vh] mx-auto max-h-[64vh] max-w-xl rounded-xl border',
    hidden: { opacity: 0, y: -8 },
    shown: { opacity: 1, y: 0 },
  },
}

const focusable = 'a[href], button:not(:disabled), input:not(:disabled), select, textarea, [tabindex="0"]'

export function Overlay({ open, onClose, label, shape, children }: OverlayProps) {
  return (
    <AnimatePresence>
      {open ? (
        <OverlayBody onClose={onClose} label={label} shape={shape}>
          {children}
        </OverlayBody>
      ) : null}
    </AnimatePresence>
  )
}

function OverlayBody({ onClose, label, shape, children }: Omit<OverlayProps, 'open'>) {
  const body = useRef<HTMLDivElement>(null)
  const { className, hidden, shown } = shapes[shape]

  /* Move focus in, and give it back when the overlay goes. */
  useEffect(() => {
    const before = document.activeElement
    if (!body.current?.contains(before)) body.current?.focus()
    return () => {
      if (before instanceof HTMLElement) before.focus()
    }
  }, [])

  const onKeyDown = (event: React.KeyboardEvent) => {
    if (event.key === 'Escape') {
      event.stopPropagation()
      onClose()
      return
    }
    if (event.key !== 'Tab') return
    const items = [...(body.current?.querySelectorAll<HTMLElement>(focusable) ?? [])]
    const edge = event.shiftKey ? items[0] : items.at(-1)
    if (document.activeElement === edge || document.activeElement === body.current) {
      event.preventDefault()
      const next = event.shiftKey ? items.at(-1) : items[0]
      next?.focus()
    }
  }

  return (
    <div className="fixed inset-0 z-40">
      <motion.div
        className="absolute inset-0 bg-black/50"
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        transition={{ duration: 0.15 }}
        onClick={onClose}
      />
      <motion.div
        ref={body}
        role="dialog"
        aria-modal="true"
        aria-label={label}
        tabIndex={-1}
        onKeyDown={onKeyDown}
        className={cx('absolute flex flex-col overflow-hidden border-line-strong bg-surface shadow-2xl outline-none', className)}
        initial={hidden}
        animate={shown}
        exit={hidden}
        transition={{ type: 'spring', duration: 0.35, bounce: 0 }}
      >
        {children}
      </motion.div>
    </div>
  )
}

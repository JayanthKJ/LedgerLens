import * as React from 'react'
import { cn } from '@/lib/utils'

interface DialogProps {
  open: boolean
  onClose: () => void
  labelledBy: string
  children: React.ReactNode
  className?: string
}

/**
 * Accessible native <dialog> modal with light-dismiss (`closedby="any"` + fallback),
 * smooth entrance animation, and native top-layer / Esc handling.
 */
export function Dialog({
  open,
  onClose,
  labelledBy,
  children,
  className,
}: DialogProps) {
  const ref = React.useRef<HTMLDialogElement>(null)
  const pressedOutsideRef = React.useRef(false)

  React.useEffect(() => {
    const dialog = ref.current
    if (!dialog) return
    if (open && !dialog.open) {
      dialog.showModal()
    } else if (!open && dialog.open) {
      dialog.close()
    }
  }, [open])

  const isOutside = (e: React.PointerEvent<HTMLDialogElement>) => {
    const dialog = ref.current
    if (!dialog) return false
    const r = dialog.getBoundingClientRect()
    return (
      e.clientX < r.left ||
      e.clientX > r.right ||
      e.clientY < r.top ||
      e.clientY > r.bottom
    )
  }

  return (
    <dialog
      ref={ref}
      aria-labelledby={labelledBy}
      {...({ closedby: 'any' } as Record<string, string>)}
      onClose={() => {
        if (open) onClose()
      }}
      onPointerDown={(e) => {
        if (!('closedBy' in HTMLDialogElement.prototype)) {
          pressedOutsideRef.current = isOutside(e)
        }
      }}
      onPointerUp={(e) => {
        if (
          !('closedBy' in HTMLDialogElement.prototype) &&
          pressedOutsideRef.current &&
          isOutside(e)
        ) {
          ref.current?.close()
        }
        pressedOutsideRef.current = false
      }}
      className={cn(
        'm-auto w-[calc(100%-2rem)] max-w-2xl glass-surface text-on-surface rounded-md shadow-2xl p-0 overflow-hidden transition-all duration-200 open:animate-[dialogIn_180ms_ease-out]',
        className,
      )}
    >
      {open ? children : null}
    </dialog>
  )
}

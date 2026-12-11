import * as React from 'react'
import * as RadixDialog from '@radix-ui/react-dialog'
import { cn } from '@/lib/utils'

interface DialogProps {
  open: boolean
  onClose: () => void
  labelledBy?: string
  children: React.ReactNode
  className?: string
}

/**
 * Accessible Radix Dialog modal with focus trapping, backdrop blur,
 * Esc & outside-click dismissal, and smooth enter transition.
 */
export function Dialog({
  open,
  onClose,
  labelledBy,
  children,
  className,
}: DialogProps) {
  return (
    <RadixDialog.Root
      open={open}
      onOpenChange={(nextOpen) => {
        if (!nextOpen) onClose()
      }}
    >
      <RadixDialog.Portal>
        <RadixDialog.Overlay className="fixed inset-0 z-50 bg-scrim/75 backdrop-blur-md transition-opacity data-[state=open]:animate-[dialogIn_180ms_ease-out]" />
        <RadixDialog.Content
          aria-labelledby={labelledBy}
          aria-describedby={undefined}
          className={cn(
            'fixed left-1/2 top-1/2 z-50 -translate-x-1/2 -translate-y-1/2 w-[calc(100%-2rem)] max-w-2xl glass-surface hairline-gradient text-on-surface rounded-md shadow-2xl p-0 overflow-hidden focus:outline-none data-[state=open]:animate-[dialogIn_180ms_ease-out]',
            className,
          )}
        >
          {children}
        </RadixDialog.Content>
      </RadixDialog.Portal>
    </RadixDialog.Root>
  )
}

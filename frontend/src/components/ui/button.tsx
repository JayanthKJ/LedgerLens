import * as React from 'react'
import { cva, type VariantProps } from 'class-variance-authority'
import { cn } from '@/lib/utils'

const buttonVariants = cva(
  'inline-flex items-center justify-center gap-gutter-xs rounded-lg font-label text-label-lg whitespace-nowrap transition-all duration-state-change ease-state-change cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary disabled:pointer-events-none disabled:opacity-45 active:scale-[0.98]',
  {
    variants: {
      variant: {
        primary:
          'bg-gradient-to-r from-blue-500 via-cyan-500 to-cyan-400 text-[#03131f] font-semibold hover:brightness-110 shadow-[0_0_24px_-6px_rgba(34,211,238,0.55)]',
        outline:
          'border border-outline-variant bg-surface/70 text-on-surface hover:border-primary/50 hover:bg-surface-container-low',
        ghost:
          'text-on-surface-variant hover:bg-surface-container-low hover:text-on-surface',
        danger:
          'border border-danger/50 bg-danger-container/45 text-danger hover:bg-danger-container/75',
        secondary:
          'border border-blue-500/30 bg-blue-500/12 text-blue-700 hover:bg-blue-500/20 dark:border-blue-400/35 dark:text-cyan-300',
        emerald:
          'bg-gradient-to-r from-emerald-500 to-teal-400 text-[#022c22] font-semibold hover:brightness-110 shadow-[0_0_24px_-6px_rgba(16,185,129,0.55)]',
      },
      size: {
        default: 'px-gutter-md py-gutter-sm',
        sm: 'px-3 py-1.5 text-xs',
        lg: 'px-6 py-3 text-[0.9375rem]',
        icon: 'w-9 h-9 p-0',
      },
    },
    defaultVariants: {
      variant: 'primary',
      size: 'default',
    },
  },
)

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size, type = 'button', ...props }, ref) => (
    <button
      ref={ref}
      type={type}
      className={cn(buttonVariants({ variant, size, className }))}
      {...props}
    />
  ),
)
Button.displayName = 'Button'

export { buttonVariants }

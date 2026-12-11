import * as React from 'react'
import { cva, type VariantProps } from 'class-variance-authority'
import { cn } from '@/lib/utils'

const buttonVariants = cva(
  'inline-flex items-center justify-center gap-gutter-xs rounded font-label text-label-lg whitespace-nowrap transition-all duration-state-change ease-state-change cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary disabled:pointer-events-none disabled:opacity-45 active:scale-[0.98]',
  {
    variants: {
      variant: {
        primary:
          'bg-primary text-on-primary hover:brightness-110 shadow-[0_0_20px_-6px_rgba(34,211,238,0.55)]',
        outline:
          'border border-outline-variant bg-surface/60 text-on-surface hover:border-primary/50 hover:bg-surface-container-low',
        ghost:
          'text-on-surface-variant hover:bg-surface-container-low hover:text-on-surface',
        danger:
          'border border-danger/50 bg-danger-container/40 text-danger hover:bg-danger-container/70',
        secondary:
          'border border-primary/40 bg-primary/10 text-primary hover:bg-primary/20',
        emerald:
          'bg-success text-on-success hover:brightness-110 shadow-[0_0_20px_-6px_rgba(16,185,129,0.55)]',
      },
      size: {
        default: 'px-gutter-md py-gutter-sm',
        sm: 'px-gutter-sm py-gutter-xs',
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

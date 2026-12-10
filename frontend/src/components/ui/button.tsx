import * as React from 'react'
import { cva, type VariantProps } from 'class-variance-authority'
import { cn } from '@/lib/utils'

const buttonVariants = cva(
  'inline-flex items-center justify-center gap-gutter-xs rounded font-label text-label-lg whitespace-nowrap transition-colors duration-state-change ease-state-change cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary disabled:pointer-events-none disabled:opacity-50',
  {
    variants: {
      variant: {
        primary:
          'bg-primary text-on-primary hover:bg-primary-container',
        outline:
          'border border-outline-variant bg-surface text-on-surface hover:bg-surface-container-low',
        ghost:
          'text-on-surface-variant hover:bg-surface-container-low hover:text-on-surface',
        danger:
          'border border-danger bg-surface text-danger hover:bg-danger-container/30',
        secondary:
          'border border-primary bg-surface text-primary hover:bg-info-container/20',
      },
      size: {
        default: 'px-gutter-md py-gutter-sm',
        sm: 'px-gutter-sm py-gutter-xs',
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

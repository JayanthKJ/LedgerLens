import { cn } from '@/lib/utils'

export function Skeleton({ className }: { className?: string }) {
  return (
    <div
      aria-hidden="true"
      className={cn(
        'animate-pulse rounded-lg bg-surface-container-high/75 border border-outline-variant/40',
        className,
      )}
    />
  )
}

export function StatSkeleton() {
  return (
    <div className="glass-surface rounded-md p-gutter-md space-y-3 h-[116px]">
      <div className="flex items-center justify-between">
        <Skeleton className="h-3.5 w-24" />
        <Skeleton className="h-4 w-4 rounded-full" />
      </div>
      <Skeleton className="h-7 w-36" />
      <Skeleton className="h-3 w-28" />
    </div>
  )
}

export function ChartSkeleton({ heightClass = 'h-[320px]' }: { heightClass?: string }) {
  return (
    <div className={cn('glass-surface rounded-md p-gutter-lg flex flex-col justify-between gap-4', heightClass)}>
      <div className="flex items-center justify-between">
        <div className="space-y-2">
          <Skeleton className="h-5 w-48" />
          <Skeleton className="h-3.5 w-64" />
        </div>
        <Skeleton className="h-6 w-20 rounded-full" />
      </div>
      <Skeleton className="flex-1 w-full rounded-xl" />
    </div>
  )
}

export function TableSkeleton({ rows = 4 }: { rows?: number }) {
  return (
    <div className="glass-surface rounded-md overflow-hidden">
      <div className="px-gutter-lg py-gutter-md border-b border-outline-variant flex items-center justify-between">
        <Skeleton className="h-5 w-44" />
        <Skeleton className="h-4 w-24" />
      </div>
      <div className="divide-y divide-outline-variant">
        {Array.from({ length: rows }).map((_, i) => (
          <div key={i} className="px-gutter-lg py-3.5 flex items-center justify-between gap-4">
            <Skeleton className="h-4 w-40" />
            <Skeleton className="h-4 w-28" />
            <Skeleton className="h-4 w-24" />
            <Skeleton className="h-5 w-20 rounded-full" />
          </div>
        ))}
      </div>
    </div>
  )
}

export function DashboardSkeleton() {
  return (
    <div className="flex flex-col gap-gutter-lg" aria-label="Loading workspace">
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-gutter-md">
        {Array.from({ length: 5 }).map((_, i) => (
          <StatSkeleton key={i} />
        ))}
      </div>
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg">
        <div className="lg:col-span-7">
          <ChartSkeleton />
        </div>
        <div className="lg:col-span-5">
          <ChartSkeleton />
        </div>
      </div>
      <TableSkeleton rows={4} />
    </div>
  )
}

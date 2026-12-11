import * as React from 'react'
import * as echarts from 'echarts/core'
import { SankeyChart } from 'echarts/charts'
import { TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import type { EChartsCoreOption } from 'echarts/core'
import { useReducedMotion } from 'framer-motion'
import { cn } from '@/lib/utils'

echarts.use([SankeyChart, TooltipComponent, CanvasRenderer])

interface EChartBoxProps {
  option: EChartsCoreOption
  className?: string
  height?: number
  ariaLabel?: string
}

export function EChartBox({
  option,
  className,
  height = 300,
  ariaLabel = 'Interactive financial flow chart',
}: EChartBoxProps) {
  const containerRef = React.useRef<HTMLDivElement>(null)
  const chartRef = React.useRef<echarts.ECharts | null>(null)
  const prefersReduced = useReducedMotion()

  React.useEffect(() => {
    const el = containerRef.current
    if (!el) return

    const instance = echarts.init(el, undefined, { renderer: 'canvas' })
    chartRef.current = instance

    const ro = new ResizeObserver(() => {
      instance.resize()
    })
    ro.observe(el)

    return () => {
      ro.disconnect()
      instance.dispose()
      chartRef.current = null
    }
  }, [])

  React.useEffect(() => {
    if (!chartRef.current) return
    chartRef.current.setOption(
      {
        animation: !prefersReduced,
        animationDuration: prefersReduced ? 0 : 450,
        ...option,
      },
      true,
    )
  }, [option, prefersReduced])

  return (
    <div
      ref={containerRef}
      role="img"
      aria-label={ariaLabel}
      style={{ height: `${height}px` }}
      className={cn('w-full', className)}
    />
  )
}

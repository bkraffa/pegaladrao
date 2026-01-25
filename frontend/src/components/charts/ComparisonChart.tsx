'use client'

import { ResponsiveBar, BarDatum } from '@nivo/bar'
import type { ComparacaoTipo, ComparacaoUF } from '@/lib/types'

interface ComparisonChartProps {
  data: ComparacaoTipo[] | ComparacaoUF[]
  height?: number
  compareWith?: 'camara' | 'uf' | 'both'
}

function formatCurrency(value: number): string {
  return new Intl.NumberFormat('pt-BR', {
    style: 'currency',
    currency: 'BRL',
    notation: 'compact',
    maximumFractionDigits: 1,
  }).format(value)
}

function truncateLabel(label: string, maxLength = 20): string {
  if (label.length <= maxLength) return label
  return label.slice(0, maxLength) + '...'
}

function isComparacaoUF(item: ComparacaoTipo | ComparacaoUF): item is ComparacaoUF {
  return 'media_uf' in item
}

export function ComparisonChart({ data, height = 300, compareWith = 'camara' }: ComparisonChartProps) {
  if (!data || data.length === 0) {
    return (
      <div className="flex items-center justify-center h-48 bg-gray-50 rounded-lg">
        <p className="text-gray-500">Sem dados para comparação</p>
      </div>
    )
  }

  // Determine if we're dealing with UF comparison or Camara comparison
  const isUFData = data.length > 0 && isComparacaoUF(data[0])

  // Transform data for nivo bar chart
  const chartData: BarDatum[] = data.slice(0, 8).map((item) => {
    const base: BarDatum = {
      tipo: truncateLabel(item.tipo),
      Parlamentar: item.valor_parlamentar,
    }

    if (isUFData && isComparacaoUF(item)) {
      base['Média UF'] = item.media_uf || 0
      base['Média Nacional'] = item.media_nacional || 0
    } else if (!isUFData && !isComparacaoUF(item)) {
      base['Média Câmara'] = item.media_camara || 0
    }

    return base
  })

  const keys =
    compareWith === 'both'
      ? ['Parlamentar', 'Média UF', 'Média Nacional']
      : compareWith === 'uf'
        ? ['Parlamentar', 'Média UF']
        : ['Parlamentar', 'Média Câmara']

  const colors = {
    'Parlamentar': '#3b82f6',
    'Média Câmara': '#9ca3af',
    'Média UF': '#f97316',
    'Média Nacional': '#6b7280',
  }

  return (
    <div style={{ height }}>
      <ResponsiveBar
        data={chartData}
        keys={keys}
        indexBy="tipo"
        margin={{ top: 20, right: 130, bottom: 50, left: 80 }}
        padding={0.3}
        groupMode="grouped"
        layout="horizontal"
        valueScale={{ type: 'linear' }}
        indexScale={{ type: 'band', round: true }}
        colors={(d) => colors[d.id as keyof typeof colors] || '#3b82f6'}
        borderColor={{ from: 'color', modifiers: [['darker', 1.6]] }}
        axisTop={null}
        axisRight={null}
        axisBottom={{
          tickSize: 5,
          tickPadding: 5,
          tickRotation: 0,
          format: (v) => formatCurrency(v),
        }}
        axisLeft={{
          tickSize: 5,
          tickPadding: 5,
          tickRotation: 0,
        }}
        labelSkipWidth={12}
        labelSkipHeight={12}
        labelTextColor={{ from: 'color', modifiers: [['darker', 1.6]] }}
        legends={[
          {
            dataFrom: 'keys',
            anchor: 'bottom-right',
            direction: 'column',
            justify: false,
            translateX: 120,
            translateY: 0,
            itemsSpacing: 2,
            itemWidth: 100,
            itemHeight: 20,
            itemDirection: 'left-to-right',
            itemOpacity: 0.85,
            symbolSize: 20,
          },
        ]}
        tooltip={({ id, value, indexValue }) => (
          <div className="bg-white px-3 py-2 rounded shadow-lg border text-sm">
            <strong>{indexValue}</strong>
            <br />
            {id}: {formatCurrency(value)}
          </div>
        )}
      />
    </div>
  )
}

// Simple horizontal bar for inline comparisons
interface SimpleComparisonBarProps {
  label: string
  value: number
  comparison: number
  maxValue?: number
}

export function SimpleComparisonBar({ label, value, comparison, maxValue }: SimpleComparisonBarProps) {
  const max = maxValue || Math.max(value, comparison) * 1.1
  const valueWidth = (value / max) * 100
  const comparisonWidth = (comparison / max) * 100
  const isAbove = value > comparison
  const pctDiff = comparison > 0 ? ((value - comparison) / comparison) * 100 : 0

  return (
    <div className="space-y-2">
      <div className="flex justify-between items-center">
        <span className="text-sm font-medium truncate max-w-[200px]" title={label}>
          {label}
        </span>
        <span className={`text-xs font-bold ${isAbove ? 'text-red-600' : 'text-green-600'}`}>
          {pctDiff > 0 ? '+' : ''}
          {pctDiff.toFixed(1)}%
        </span>
      </div>
      <div className="space-y-1">
        <div className="flex items-center gap-2">
          <span className="text-xs text-gray-500 w-20">Parlamentar:</span>
          <div className="flex-1 bg-gray-100 rounded h-4 overflow-hidden">
            <div
              className={`h-full rounded transition-all ${isAbove ? 'bg-red-500' : 'bg-blue-500'}`}
              style={{ width: `${valueWidth}%` }}
            />
          </div>
          <span className="text-xs w-20 text-right">{formatCurrency(value)}</span>
        </div>
        <div className="flex items-center gap-2">
          <span className="text-xs text-gray-500 w-20">Média:</span>
          <div className="flex-1 bg-gray-100 rounded h-4 overflow-hidden">
            <div
              className="h-full bg-gray-400 rounded transition-all"
              style={{ width: `${comparisonWidth}%` }}
            />
          </div>
          <span className="text-xs w-20 text-right">{formatCurrency(comparison)}</span>
        </div>
      </div>
    </div>
  )
}

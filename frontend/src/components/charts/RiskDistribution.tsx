'use client'

import { ResponsiveBar } from '@nivo/bar'
import type { DistribuicaoRisco } from '@/lib/types'

interface RiskDistributionProps {
  data: DistribuicaoRisco
  height?: number
}

const COLORS: Record<string, string> = {
  low: '#22c55e',
  medium: '#eab308',
  high: '#f97316',
  critical: '#ef4444',
}

export function RiskDistribution({ data, height = 300 }: RiskDistributionProps) {
  if (!data?.buckets || data.buckets.length === 0) {
    return (
      <div className="flex items-center justify-center h-48 bg-gray-50 rounded-lg">
        <p className="text-gray-500">Sem dados de distribuição</p>
      </div>
    )
  }

  const chartData = data.buckets.map((bucket) => ({
    range: bucket.range,
    count: bucket.count,
    color: COLORS[bucket.nivel] || COLORS.medium,
  }))

  return (
    <div style={{ height }}>
      <ResponsiveBar
        data={chartData}
        keys={['count']}
        indexBy="range"
        margin={{ top: 20, right: 20, bottom: 50, left: 60 }}
        padding={0.3}
        valueScale={{ type: 'linear' }}
        indexScale={{ type: 'band', round: true }}
        colors={(d) => {
          const item = chartData.find((c) => c.range === d.indexValue)
          return item?.color || '#9ca3af'
        }}
        borderRadius={4}
        axisTop={null}
        axisRight={null}
        axisBottom={{
          tickSize: 5,
          tickPadding: 5,
          tickRotation: 0,
          legend: 'Faixa de Risco',
          legendPosition: 'middle',
          legendOffset: 40,
        }}
        axisLeft={{
          tickSize: 5,
          tickPadding: 5,
          tickRotation: 0,
          legend: 'Parlamentares',
          legendPosition: 'middle',
          legendOffset: -50,
        }}
        labelSkipWidth={12}
        labelSkipHeight={12}
        labelTextColor="#ffffff"
        tooltip={({ indexValue, value }) => (
          <div className="bg-white px-3 py-2 rounded shadow-lg border text-sm">
            <strong>Risco {indexValue}</strong>
            <br />
            {value} parlamentares
          </div>
        )}
      />
    </div>
  )
}

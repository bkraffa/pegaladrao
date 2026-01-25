'use client'

import { Fuel, Plane, Hotel, Car, FileText } from 'lucide-react'
import type { ComparacaoTipo } from '@/lib/types'

interface ExpenseBreakdownProps {
  comparacoes: ComparacaoTipo[]
}

// Average prices for estimation (Brazilian market 2024)
const PRICE_ESTIMATES = {
  'COMBUSTÍVEIS E LUBRIFICANTES.': {
    unit: 'litros',
    avgPrice: 6.20, // R$/litro gasolina
    icon: Fuel,
    color: 'text-yellow-600',
    bgColor: 'bg-yellow-100',
  },
  'PASSAGEM AÉREA - SIGEPA': {
    unit: 'passagens',
    avgPrice: 800, // R$ média nacional
    icon: Plane,
    color: 'text-blue-600',
    bgColor: 'bg-blue-100',
  },
  'PASSAGEM AÉREA - RPA': {
    unit: 'passagens',
    avgPrice: 800,
    icon: Plane,
    color: 'text-blue-600',
    bgColor: 'bg-blue-100',
  },
  'PASSAGEM AÉREA - REEMBOLSO': {
    unit: 'passagens',
    avgPrice: 800,
    icon: Plane,
    color: 'text-blue-600',
    bgColor: 'bg-blue-100',
  },
  'HOSPEDAGEM ,EXCETO DO PARLAMENTAR NO DISTRITO FEDERAL.': {
    unit: 'diárias',
    avgPrice: 400, // R$ média hotel categoria
    icon: Hotel,
    color: 'text-purple-600',
    bgColor: 'bg-purple-100',
  },
  'LOCAÇÃO OU FRETAMENTO DE VEÍCULOS AUTOMOTORES': {
    unit: 'dias',
    avgPrice: 250, // R$ dia locação
    icon: Car,
    color: 'text-green-600',
    bgColor: 'bg-green-100',
  },
  'LOCAÇÃO OU FRETAMENTO DE AERONAVES': {
    unit: 'horas voo',
    avgPrice: 5000, // R$ hora voo
    icon: Plane,
    color: 'text-red-600',
    bgColor: 'bg-red-100',
  },
}

function formatNumber(value: number): string {
  return new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 0 }).format(value)
}

function formatCurrency(value: number): string {
  return new Intl.NumberFormat('pt-BR', {
    style: 'currency',
    currency: 'BRL',
    notation: 'compact',
  }).format(value)
}

export function ExpenseBreakdown({ comparacoes }: ExpenseBreakdownProps) {
  // Filter to only show types we can estimate
  const estimable = comparacoes.filter((c) =>
    Object.keys(PRICE_ESTIMATES).includes(c.tipo)
  )

  if (estimable.length === 0) {
    return null
  }

  return (
    <div className="space-y-4">
      <h3 className="text-sm font-medium text-gray-700">Estimativa de Unidades</h3>
      <p className="text-xs text-gray-500 mb-4">
        Baseado em preços médios de mercado (valores aproximados)
      </p>

      <div className="grid grid-cols-2 lg:grid-cols-3 gap-4">
        {estimable.map((c) => {
          const config = PRICE_ESTIMATES[c.tipo as keyof typeof PRICE_ESTIMATES]
          if (!config) return null

          const estimatedQty = Math.round(c.valor_parlamentar / config.avgPrice)
          const avgQty = Math.round(c.media_camara / config.avgPrice)
          const pctDiff = avgQty > 0 ? ((estimatedQty - avgQty) / avgQty) * 100 : 0
          const Icon = config.icon

          return (
            <div
              key={c.tipo}
              className="p-4 rounded-lg border bg-white hover:shadow-md transition-shadow"
            >
              <div className="flex items-center gap-3 mb-3">
                <div className={`p-2 rounded-lg ${config.bgColor}`}>
                  <Icon className={`w-5 h-5 ${config.color}`} />
                </div>
                <div className="flex-1 min-w-0">
                  <p className="text-xs text-gray-500 truncate" title={c.tipo}>
                    {c.tipo.length > 30 ? c.tipo.slice(0, 30) + '...' : c.tipo}
                  </p>
                </div>
              </div>

              <div className="space-y-2">
                <div className="flex justify-between items-baseline">
                  <span className="text-2xl font-bold text-gray-900">
                    {formatNumber(estimatedQty)}
                  </span>
                  <span className="text-sm text-gray-500">{config.unit}</span>
                </div>

                <div className="flex justify-between items-center text-xs">
                  <span className="text-gray-500">Total gasto:</span>
                  <span className="font-medium">{formatCurrency(c.valor_parlamentar)}</span>
                </div>

                <div className="flex justify-between items-center text-xs">
                  <span className="text-gray-500">Média Câmara:</span>
                  <span className="text-gray-600">{formatNumber(avgQty)} {config.unit}</span>
                </div>

                {/* Comparison bar */}
                <div className="mt-2">
                  <div className="h-2 bg-gray-100 rounded-full overflow-hidden">
                    <div
                      className={`h-full transition-all ${
                        pctDiff > 50 ? 'bg-red-500' : pctDiff > 0 ? 'bg-yellow-500' : 'bg-green-500'
                      }`}
                      style={{
                        width: `${Math.min(100, (estimatedQty / Math.max(estimatedQty, avgQty)) * 100)}%`,
                      }}
                    />
                  </div>
                  <div className="flex justify-between mt-1">
                    <span className={`text-xs font-medium ${
                      pctDiff > 50 ? 'text-red-600' : pctDiff > 0 ? 'text-yellow-600' : 'text-green-600'
                    }`}>
                      {pctDiff > 0 ? '+' : ''}{pctDiff.toFixed(0)}% vs média
                    </span>
                    <span className="text-xs text-gray-400">
                      R$ {config.avgPrice.toFixed(2)}/{config.unit.slice(0, -1)}
                    </span>
                  </div>
                </div>
              </div>
            </div>
          )
        })}
      </div>

      <p className="text-xs text-gray-400 mt-4 p-2 bg-gray-50 rounded">
        * Valores estimados com base em preços médios: gasolina R$ 6,20/L, passagem aérea R$ 800,
        diária hotel R$ 400, locação veículo R$ 250/dia, hora de voo R$ 5.000
      </p>
    </div>
  )
}

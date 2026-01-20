import { clsx } from 'clsx'

interface RiskBadgeProps {
  level?: string
  score?: number
  showScore?: boolean
}

export function RiskBadge({ level, score, showScore = true }: RiskBadgeProps) {
  const levelConfig: Record<string, { label: string; className: string }> = {
    MUITO_ALTO: {
      label: 'Muito Alto',
      className: 'bg-red-100 text-red-800 border-red-200',
    },
    ALTO: {
      label: 'Alto',
      className: 'bg-orange-100 text-orange-800 border-orange-200',
    },
    MEDIO: {
      label: 'Médio',
      className: 'bg-yellow-100 text-yellow-800 border-yellow-200',
    },
    BAIXO: {
      label: 'Baixo',
      className: 'bg-green-100 text-green-800 border-green-200',
    },
    MUITO_BAIXO: {
      label: 'Muito Baixo',
      className: 'bg-gray-100 text-gray-800 border-gray-200',
    },
  }

  const config = levelConfig[level || 'MUITO_BAIXO'] || levelConfig.MUITO_BAIXO

  return (
    <div className="flex items-center gap-2">
      <span className={clsx(
        'badge border',
        config.className
      )}>
        {config.label}
      </span>
      {showScore && score !== undefined && (
        <span className="text-sm text-gray-500">
          {(score * 100).toFixed(0)}%
        </span>
      )}
    </div>
  )
}

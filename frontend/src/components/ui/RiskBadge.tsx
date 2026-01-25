import { clsx } from 'clsx'

interface RiskBadgeProps {
  level?: string
  score?: number
  showScore?: boolean
}

export function RiskBadge({ level, score, showScore = true }: RiskBadgeProps) {
  const levelConfig: Record<string, { label: string; className: string }> = {
    // Portuguese uppercase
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
    // English lowercase
    critical: {
      label: 'Crítico',
      className: 'bg-red-100 text-red-800 border-red-200',
    },
    high: {
      label: 'Alto',
      className: 'bg-orange-100 text-orange-800 border-orange-200',
    },
    medium: {
      label: 'Médio',
      className: 'bg-yellow-100 text-yellow-800 border-yellow-200',
    },
    low: {
      label: 'Baixo',
      className: 'bg-green-100 text-green-800 border-green-200',
    },
  }

  const config = levelConfig[level || 'low'] || levelConfig.low

  // Score is now 0-100, not 0-1
  const displayScore = score !== undefined ? (score > 1 ? score : score * 100) : undefined

  return (
    <div className="flex items-center gap-2">
      <span className={clsx(
        'px-2 py-1 text-xs font-medium rounded-full border',
        config.className
      )}>
        {config.label}
      </span>
      {showScore && displayScore !== undefined && (
        <span className="text-sm font-bold text-gray-600">
          {displayScore.toFixed(0)}
        </span>
      )}
    </div>
  )
}

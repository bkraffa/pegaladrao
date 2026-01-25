'use client'

import { motion } from 'framer-motion'

interface RiskGaugeProps {
  score: number
  size?: 'sm' | 'md' | 'lg'
  showLabel?: boolean
}

const SIZES = {
  sm: { width: 80, height: 50, fontSize: 14, labelSize: 8 },
  md: { width: 140, height: 85, fontSize: 22, labelSize: 10 },
  lg: { width: 200, height: 120, fontSize: 32, labelSize: 12 },
}

function getRiskColor(score: number): string {
  if (score > 80) return '#dc2626' // red
  if (score > 60) return '#f97316' // orange
  if (score > 40) return '#eab308' // yellow
  if (score > 20) return '#84cc16' // lime
  return '#22c55e' // green
}

function getRiskLabel(score: number): string {
  if (score > 80) return 'CRÍTICO'
  if (score > 60) return 'ALTO'
  if (score > 40) return 'MÉDIO'
  if (score > 20) return 'BAIXO'
  return 'MÍNIMO'
}

export function RiskGauge({ score, size = 'md', showLabel = true }: RiskGaugeProps) {
  const { width, height, fontSize, labelSize } = SIZES[size]
  const color = getRiskColor(score)
  const label = getRiskLabel(score)

  // Calculate arc path
  const centerX = width / 2
  const centerY = height - 5
  const radius = Math.min(width, height) * 0.7
  const startAngle = Math.PI
  const endAngle = 0
  const scoreAngle = startAngle - (score / 100) * Math.PI

  // Arc for background (full semi-circle)
  const bgArcStart = {
    x: centerX - radius,
    y: centerY,
  }
  const bgArcEnd = {
    x: centerX + radius,
    y: centerY,
  }

  // Arc for score
  const scoreArcEnd = {
    x: centerX + radius * Math.cos(scoreAngle),
    y: centerY - radius * Math.sin(scoreAngle),
  }

  const bgPath = `M ${bgArcStart.x} ${bgArcStart.y} A ${radius} ${radius} 0 0 1 ${bgArcEnd.x} ${bgArcEnd.y}`
  const scorePath = `M ${bgArcStart.x} ${bgArcStart.y} A ${radius} ${radius} 0 0 1 ${scoreArcEnd.x} ${scoreArcEnd.y}`

  // Needle endpoint
  const needleLength = radius * 0.85
  const needleX = centerX + needleLength * Math.cos(scoreAngle)
  const needleY = centerY - needleLength * Math.sin(scoreAngle)

  return (
    <div className="flex flex-col items-center">
      <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`}>
        <defs>
          <linearGradient id="gaugeGradient" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stopColor="#22c55e" />
            <stop offset="25%" stopColor="#84cc16" />
            <stop offset="50%" stopColor="#eab308" />
            <stop offset="75%" stopColor="#f97316" />
            <stop offset="100%" stopColor="#dc2626" />
          </linearGradient>
        </defs>

        {/* Background arc */}
        <path
          d={bgPath}
          fill="none"
          stroke="#e5e7eb"
          strokeWidth={radius * 0.18}
          strokeLinecap="round"
        />

        {/* Score arc with gradient */}
        <motion.path
          d={scorePath}
          fill="none"
          stroke="url(#gaugeGradient)"
          strokeWidth={radius * 0.18}
          strokeLinecap="round"
          initial={{ pathLength: 0 }}
          animate={{ pathLength: 1 }}
          transition={{ duration: 1, ease: 'easeOut' }}
        />

        {/* Needle */}
        <motion.g
          initial={{ rotate: -180 }}
          animate={{ rotate: -180 + (score / 100) * 180 }}
          transition={{ duration: 1, ease: 'easeOut' }}
          style={{ transformOrigin: `${centerX}px ${centerY}px` }}
        >
          <line
            x1={centerX}
            y1={centerY}
            x2={centerX + needleLength}
            y2={centerY}
            stroke="#1f2937"
            strokeWidth={2}
          />
        </motion.g>

        {/* Center dot */}
        <circle cx={centerX} cy={centerY} r={radius * 0.08} fill="#1f2937" />

        {/* Score text */}
        <text
          x={centerX}
          y={centerY - radius * 0.3}
          textAnchor="middle"
          fontSize={fontSize}
          fontWeight="bold"
          fill={color}
        >
          {score}
        </text>
      </svg>

      {showLabel && (
        <motion.span
          className="font-bold mt-1"
          style={{ fontSize: labelSize, color }}
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          transition={{ delay: 0.5 }}
        >
          {label}
        </motion.span>
      )}
    </div>
  )
}

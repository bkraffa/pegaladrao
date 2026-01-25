'use client'

import { ReactNode, useState, useEffect } from 'react'
import { clsx } from 'clsx'

interface StatsCardProps {
  title: string
  value: string | number
  subtitle?: string
  icon: ReactNode
  color?: 'primary' | 'blue' | 'green' | 'purple' | 'red' | 'yellow'
  change?: {
    value: number
    positive: boolean
  }
}

export function StatsCard({ title, value, subtitle, icon, color = 'primary', change }: StatsCardProps) {
  const [mounted, setMounted] = useState(false)

  useEffect(() => {
    setMounted(true)
  }, [])

  const colorClasses = {
    primary: 'bg-primary-100 text-primary-600',
    blue: 'bg-blue-100 text-blue-600',
    green: 'bg-green-100 text-green-600',
    purple: 'bg-purple-100 text-purple-600',
    red: 'bg-red-100 text-red-600',
    yellow: 'bg-yellow-100 text-yellow-600',
  }

  return (
    <div className="card">
      <div className="flex items-center justify-between">
        <div>
          <p className="text-sm font-medium text-gray-500">{title}</p>
          <p className="text-2xl font-bold text-gray-900 mt-1" suppressHydrationWarning>
            {mounted ? value : '...'}
          </p>
          {subtitle && (
            <p className="text-xs text-gray-400 mt-0.5" suppressHydrationWarning>
              {mounted ? subtitle : ''}
            </p>
          )}
          {change && (
            <p className={clsx(
              'text-sm mt-1',
              change.positive ? 'text-green-600' : 'text-red-600'
            )}>
              {change.positive ? '+' : ''}{change.value}%
            </p>
          )}
        </div>
        <div className={clsx('p-3 rounded-lg', colorClasses[color])}>
          {icon}
        </div>
      </div>
    </div>
  )
}

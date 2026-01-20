'use client'

import { useState, useEffect } from 'react'
import Link from 'next/link'
import { Search, AlertTriangle, Users, Building2, MapPin, TrendingUp } from 'lucide-react'
import { SearchBar } from '@/components/ui/SearchBar'
import { StatsCard } from '@/components/ui/StatsCard'
import { RiskBadge } from '@/components/ui/RiskBadge'
import { api } from '@/lib/api'
import type { DashboardStats, RankingItem } from '@/lib/types'

export default function HomePage() {
  const [stats, setStats] = useState<DashboardStats | null>(null)
  const [topParlamentares, setTopParlamentares] = useState<RankingItem[]>([])
  const [topEmpresas, setTopEmpresas] = useState<RankingItem[]>([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    async function loadData() {
      try {
        const [statsData, rankingData] = await Promise.all([
          api.getStats(),
          api.getRanking(),
        ])
        setStats(statsData)
        setTopParlamentares(rankingData.top_parlamentares || [])
        setTopEmpresas(rankingData.top_empresas || [])
      } catch (error) {
        console.error('Error loading dashboard data:', error)
      } finally {
        setLoading(false)
      }
    }
    loadData()
  }, [])

  const formatCurrency = (value: number) => {
    return new Intl.NumberFormat('pt-BR', {
      style: 'currency',
      currency: 'BRL',
      notation: 'compact',
      maximumFractionDigits: 1,
    }).format(value)
  }

  const formatNumber = (value: number) => {
    return new Intl.NumberFormat('pt-BR').format(value)
  }

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
      {/* Hero Section */}
      <div className="text-center mb-12">
        <h1 className="text-4xl font-bold text-gray-900 mb-4">
          PegaLadrão
        </h1>
        <p className="text-xl text-gray-600 mb-8 max-w-3xl mx-auto">
          Rastreie emendas parlamentares e identifique conexões suspeitas entre
          parlamentares, empresas e doadores de campanha.
        </p>

        {/* Search */}
        <div className="max-w-2xl mx-auto">
          <SearchBar />
        </div>
      </div>

      {/* Stats Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6 mb-12">
        <StatsCard
          title="Total em Emendas"
          value={formatCurrency(stats?.resumo?.valor_total || 0)}
          icon={<TrendingUp className="w-6 h-6" />}
          color="primary"
        />
        <StatsCard
          title="Emendas Registradas"
          value={formatNumber(stats?.resumo?.total_emendas || 0)}
          icon={<Search className="w-6 h-6" />}
          color="blue"
        />
        <StatsCard
          title="Parlamentares"
          value={formatNumber(stats?.resumo?.total_parlamentares || 0)}
          icon={<Users className="w-6 h-6" />}
          color="green"
        />
        <StatsCard
          title="Municípios"
          value={formatNumber(stats?.resumo?.total_municipios || 0)}
          icon={<MapPin className="w-6 h-6" />}
          color="purple"
        />
      </div>

      {/* Rankings */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-8 mb-12">
        {/* Top Parlamentares */}
        <div className="card">
          <div className="flex items-center justify-between mb-6">
            <h2 className="text-xl font-semibold text-gray-900">
              Parlamentares com Maior Risco
            </h2>
            <Link href="/ranking/parlamentares" className="text-primary-600 hover:text-primary-700 text-sm font-medium">
              Ver todos
            </Link>
          </div>

          {loading ? (
            <div className="animate-pulse space-y-4">
              {[1, 2, 3, 4, 5].map((i) => (
                <div key={i} className="h-16 bg-gray-200 rounded"></div>
              ))}
            </div>
          ) : (
            <div className="space-y-4">
              {topParlamentares.slice(0, 5).map((item, index) => (
                <Link
                  key={item.id}
                  href={`/parlamentar/${item.id}`}
                  className="flex items-center justify-between p-4 bg-gray-50 rounded-lg hover:bg-gray-100 transition-colors"
                >
                  <div className="flex items-center gap-4">
                    <span className="text-lg font-semibold text-gray-500 w-6">
                      {index + 1}
                    </span>
                    <div>
                      <p className="font-medium text-gray-900">{item.nome}</p>
                      <p className="text-sm text-gray-500">
                        {item.partido}/{item.uf}
                      </p>
                    </div>
                  </div>
                  <RiskBadge level={item.risk_level} score={item.risk_score} />
                </Link>
              ))}
            </div>
          )}
        </div>

        {/* Top Empresas */}
        <div className="card">
          <div className="flex items-center justify-between mb-6">
            <h2 className="text-xl font-semibold text-gray-900">
              Empresas com Maior Risco
            </h2>
            <Link href="/ranking/empresas" className="text-primary-600 hover:text-primary-700 text-sm font-medium">
              Ver todas
            </Link>
          </div>

          {loading ? (
            <div className="animate-pulse space-y-4">
              {[1, 2, 3, 4, 5].map((i) => (
                <div key={i} className="h-16 bg-gray-200 rounded"></div>
              ))}
            </div>
          ) : (
            <div className="space-y-4">
              {topEmpresas.slice(0, 5).map((item, index) => (
                <Link
                  key={item.cnpj}
                  href={`/empresa/${item.cnpj}`}
                  className="flex items-center justify-between p-4 bg-gray-50 rounded-lg hover:bg-gray-100 transition-colors"
                >
                  <div className="flex items-center gap-4">
                    <span className="text-lg font-semibold text-gray-500 w-6">
                      {index + 1}
                    </span>
                    <div>
                      <p className="font-medium text-gray-900 truncate max-w-[250px]">
                        {item.razao_social || item.nome_fantasia}
                      </p>
                      <p className="text-sm text-gray-500">{item.uf}</p>
                    </div>
                  </div>
                  <RiskBadge level={item.risk_level} score={item.risk_score} />
                </Link>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Quick Links */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
        <Link href="/ranking" className="card hover:shadow-lg transition-shadow">
          <div className="flex items-center gap-4">
            <div className="p-3 bg-red-100 rounded-lg">
              <AlertTriangle className="w-6 h-6 text-red-600" />
            </div>
            <div>
              <h3 className="font-semibold text-gray-900">Ranking de Riscos</h3>
              <p className="text-sm text-gray-500">Ver entidades com maiores alertas</p>
            </div>
          </div>
        </Link>

        <Link href="/grafo" className="card hover:shadow-lg transition-shadow">
          <div className="flex items-center gap-4">
            <div className="p-3 bg-blue-100 rounded-lg">
              <Users className="w-6 h-6 text-blue-600" />
            </div>
            <div>
              <h3 className="font-semibold text-gray-900">Mapa de Conexões</h3>
              <p className="text-sm text-gray-500">Explore relacionamentos</p>
            </div>
          </div>
        </Link>

        <Link href="/busca" className="card hover:shadow-lg transition-shadow">
          <div className="flex items-center gap-4">
            <div className="p-3 bg-green-100 rounded-lg">
              <Building2 className="w-6 h-6 text-green-600" />
            </div>
            <div>
              <h3 className="font-semibold text-gray-900">Buscar Entidades</h3>
              <p className="text-sm text-gray-500">Pesquise parlamentares e empresas</p>
            </div>
          </div>
        </Link>
      </div>
    </div>
  )
}

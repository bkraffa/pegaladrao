'use client'

import { useState, useEffect } from 'react'
import Link from 'next/link'
import { Search, AlertTriangle, Users, Building2, MapPin, TrendingUp, DollarSign, FileText } from 'lucide-react'
import { SearchBar } from '@/components/ui/SearchBar'
import { StatsCard } from '@/components/ui/StatsCard'
import { RiskGauge, RiskDistribution } from '@/components/charts'
import { api } from '@/lib/api'
import type { DashboardStats, RankingItem, DistribuicaoRisco } from '@/lib/types'

export default function HomePage() {
  const [stats, setStats] = useState<DashboardStats | null>(null)
  const [topParlamentares, setTopParlamentares] = useState<RankingItem[]>([])
  const [topEmpresas, setTopEmpresas] = useState<RankingItem[]>([])
  const [distribuicaoRisco, setDistribuicaoRisco] = useState<DistribuicaoRisco | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    async function loadData() {
      try {
        const [statsData, rankingData, distribuicaoData] = await Promise.all([
          api.getStats(),
          api.getRanking(),
          api.getDistribuicaoRisco().catch(() => null),
        ])
        setStats(statsData)
        setTopParlamentares(rankingData.top_parlamentares || [])
        setTopEmpresas(rankingData.top_empresas || [])
        setDistribuicaoRisco(distribuicaoData)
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

  const getRiskColor = (score: number): string => {
    if (score > 80) return 'bg-red-500'
    if (score > 60) return 'bg-orange-500'
    if (score > 40) return 'bg-yellow-500'
    if (score > 20) return 'bg-lime-500'
    return 'bg-green-500'
  }

  const getRiskTextColor = (score: number): string => {
    if (score > 80) return 'text-red-600'
    if (score > 60) return 'text-orange-600'
    if (score > 40) return 'text-yellow-600'
    if (score > 20) return 'text-lime-600'
    return 'text-green-600'
  }

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
      {/* Hero Section */}
      <div className="text-center mb-12">
        <h1 className="text-4xl font-bold text-gray-900 mb-4">
          PegaLadrão
        </h1>
        <p className="text-xl text-gray-600 mb-8 max-w-3xl mx-auto">
          Rastreie gastos parlamentares, emendas e doações.
          Identifique conexões suspeitas com visualizações intuitivas.
        </p>

        {/* Search */}
        <div className="max-w-2xl mx-auto">
          <SearchBar />
        </div>
      </div>

      {/* Stats Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6 mb-8">
        <StatsCard
          title="Total em Despesas"
          value={formatCurrency(stats?.resumo?.valor_total || 0)}
          subtitle={`${formatNumber(stats?.resumo?.total_transacoes || 0)} transações`}
          icon={<DollarSign className="w-6 h-6" />}
          color="primary"
        />
        <StatsCard
          title="Emendas"
          value={formatNumber(stats?.resumo?.total_emendas || 0)}
          subtitle="Emendas parlamentares"
          icon={<FileText className="w-6 h-6" />}
          color="blue"
        />
        <StatsCard
          title="Parlamentares"
          value={formatNumber(stats?.resumo?.total_parlamentares || 0)}
          subtitle="Analisados"
          icon={<Users className="w-6 h-6" />}
          color="green"
        />
        <StatsCard
          title="Alertas"
          value={formatNumber(stats?.resumo?.total_alertas || 0)}
          subtitle={`${formatNumber(stats?.resumo?.alertas_criticos || 0)} críticos`}
          icon={<AlertTriangle className="w-6 h-6" />}
          color="red"
        />
      </div>

      {/* Risk Distribution Chart */}
      {distribuicaoRisco && (
        <div className="card mb-8">
          <h2 className="text-xl font-semibold text-gray-900 mb-4">
            Distribuição de Risco dos Parlamentares
          </h2>
          <p className="text-sm text-gray-500 mb-4">
            Quantos parlamentares estão em cada faixa de risco, de 0 (mínimo) a 100 (crítico)
          </p>
          <RiskDistribution data={distribuicaoRisco} height={280} />
        </div>
      )}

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
                <div key={i} className="h-20 bg-gray-200 rounded"></div>
              ))}
            </div>
          ) : (
            <div className="space-y-3">
              {topParlamentares.slice(0, 7).map((item, index) => (
                <Link
                  key={item.id}
                  href={`/parlamentar/${item.id}`}
                  className="block p-4 bg-gray-50 rounded-lg hover:bg-gray-100 transition-colors"
                >
                  <div className="flex items-center justify-between mb-2">
                    <div className="flex items-center gap-3">
                      <span className="text-lg font-bold text-gray-400 w-6">
                        {index + 1}
                      </span>
                      <div>
                        <p className="font-medium text-gray-900">{item.nome}</p>
                        <p className="text-sm text-gray-500">
                          {item.partido}-{item.uf} · {item.num_alertas || 0} alertas
                        </p>
                      </div>
                    </div>
                    <div className="flex items-center gap-3">
                      <RiskGauge score={item.risk_score || 0} size="sm" showLabel={false} />
                    </div>
                  </div>
                  {/* Visual risk bar */}
                  <div className="ml-9">
                    <div className="flex items-center gap-2">
                      <div className="flex-1 h-2 bg-gray-200 rounded-full overflow-hidden">
                        <div
                          className={`h-full ${getRiskColor(item.risk_score || 0)} transition-all`}
                          style={{ width: `${item.risk_score || 0}%` }}
                        />
                      </div>
                      <span className={`text-sm font-bold ${getRiskTextColor(item.risk_score || 0)}`}>
                        {item.risk_score || 0}
                      </span>
                    </div>
                    {item.total_despesas && (
                      <p className="text-xs text-gray-400 mt-1">
                        {formatCurrency(item.total_despesas)} em gastos
                      </p>
                    )}
                  </div>
                </Link>
              ))}
            </div>
          )}
        </div>

        {/* Top Empresas */}
        <div className="card">
          <div className="flex items-center justify-between mb-6">
            <h2 className="text-xl font-semibold text-gray-900">
              Fornecedores Mais Frequentes
            </h2>
            <Link href="/ranking/empresas" className="text-primary-600 hover:text-primary-700 text-sm font-medium">
              Ver todas
            </Link>
          </div>

          {loading ? (
            <div className="animate-pulse space-y-4">
              {[1, 2, 3, 4, 5].map((i) => (
                <div key={i} className="h-20 bg-gray-200 rounded"></div>
              ))}
            </div>
          ) : (
            <div className="space-y-3">
              {topEmpresas.slice(0, 7).map((item, index) => (
                <Link
                  key={item.cnpj || index}
                  href={`/empresa/${item.cnpj}`}
                  className="block p-4 bg-gray-50 rounded-lg hover:bg-gray-100 transition-colors"
                >
                  <div className="flex items-center justify-between mb-2">
                    <div className="flex items-center gap-3">
                      <span className="text-lg font-bold text-gray-400 w-6">
                        {index + 1}
                      </span>
                      <div>
                        <p className="font-medium text-gray-900 truncate max-w-[220px]">
                          {item.razao_social || item.nome_fantasia || item.nome}
                        </p>
                        <p className="text-sm text-gray-500">
                          {item.uf} · {item.num_parlamentares || 0} parlamentares
                        </p>
                      </div>
                    </div>
                    {item.risk_score !== undefined && (
                      <RiskGauge score={item.risk_score} size="sm" showLabel={false} />
                    )}
                  </div>
                  {/* Visual metrics bar */}
                  <div className="ml-9">
                    {item.total_recebido && (
                      <div className="flex items-center justify-between text-xs">
                        <span className="text-gray-500">Total recebido:</span>
                        <span className="font-medium text-gray-700">
                          {formatCurrency(item.total_recebido)}
                        </span>
                      </div>
                    )}
                    {item.num_transacoes && (
                      <div className="flex items-center justify-between text-xs">
                        <span className="text-gray-500">Transações:</span>
                        <span className="font-medium text-gray-700">
                          {formatNumber(item.num_transacoes)}
                        </span>
                      </div>
                    )}
                  </div>
                </Link>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Quick Links */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
        <Link href="/ranking" className="card hover:shadow-lg transition-shadow group">
          <div className="flex items-center gap-4">
            <div className="p-3 bg-red-100 rounded-lg group-hover:bg-red-200 transition-colors">
              <AlertTriangle className="w-6 h-6 text-red-600" />
            </div>
            <div>
              <h3 className="font-semibold text-gray-900">Ranking de Riscos</h3>
              <p className="text-sm text-gray-500">Ver todos os parlamentares por risco</p>
            </div>
          </div>
        </Link>

        <Link href="/grafo" className="card hover:shadow-lg transition-shadow group">
          <div className="flex items-center gap-4">
            <div className="p-3 bg-blue-100 rounded-lg group-hover:bg-blue-200 transition-colors">
              <Users className="w-6 h-6 text-blue-600" />
            </div>
            <div>
              <h3 className="font-semibold text-gray-900">Mapa de Conexões</h3>
              <p className="text-sm text-gray-500">Explore relacionamentos entre entidades</p>
            </div>
          </div>
        </Link>

        <Link href="/busca" className="card hover:shadow-lg transition-shadow group">
          <div className="flex items-center gap-4">
            <div className="p-3 bg-green-100 rounded-lg group-hover:bg-green-200 transition-colors">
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

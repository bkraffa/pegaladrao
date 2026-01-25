'use client'

import { useState, useEffect } from 'react'
import Link from 'next/link'
import { Users, Building2 } from 'lucide-react'
import { RiskBadge } from '@/components/ui/RiskBadge'
import { api } from '@/lib/api'
import type { RankingItem } from '@/lib/types'

type Tab = 'parlamentares' | 'empresas'

export default function RankingPage() {
  const [activeTab, setActiveTab] = useState<Tab>('parlamentares')
  const [parlamentares, setParlamentares] = useState<RankingItem[]>([])
  const [empresas, setEmpresas] = useState<RankingItem[]>([])
  const [loading, setLoading] = useState(true)
  const [filters, setFilters] = useState({
    partido: '',
    uf: '',
  })

  useEffect(() => {
    async function loadData() {
      setLoading(true)
      try {
        if (activeTab === 'parlamentares') {
          const data = await api.getRankingParlamentares({
            partido: filters.partido || undefined,
            uf: filters.uf || undefined,
            limit: 50,
          })
          setParlamentares(data.ranking || [])
        } else {
          const data = await api.getRankingEmpresas({
            uf: filters.uf || undefined,
            limit: 50,
          })
          setEmpresas(data.ranking || [])
        }
      } catch (error) {
        console.error('Error loading ranking:', error)
      } finally {
        setLoading(false)
      }
    }
    loadData()
  }, [activeTab, filters])

  const ufs = [
    'AC', 'AL', 'AP', 'AM', 'BA', 'CE', 'DF', 'ES', 'GO', 'MA', 'MT', 'MS',
    'MG', 'PA', 'PB', 'PR', 'PE', 'PI', 'RJ', 'RN', 'RS', 'RO', 'RR', 'SC',
    'SP', 'SE', 'TO'
  ]

  const partidos = [
    'PT', 'PL', 'PP', 'MDB', 'UNIÃO', 'PSD', 'REPUBLICANOS', 'PDT', 'PSB',
    'PODE', 'PSDB', 'PSOL', 'AVANTE', 'CIDADANIA', 'PSC', 'PCdoB', 'NOVO',
    'SOLIDARIEDADE', 'PROS', 'PV', 'REDE'
  ]

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
      <h1 className="text-3xl font-bold text-gray-900 mb-8">Ranking de Risco</h1>

      {/* Tabs */}
      <div className="flex gap-4 mb-6">
        <button
          onClick={() => setActiveTab('parlamentares')}
          className={`flex items-center gap-2 px-6 py-3 rounded-lg font-medium transition-colors ${
            activeTab === 'parlamentares'
              ? 'bg-primary-600 text-white'
              : 'bg-gray-100 text-gray-700 hover:bg-gray-200'
          }`}
        >
          <Users className="w-5 h-5" />
          Parlamentares
        </button>
        <button
          onClick={() => setActiveTab('empresas')}
          className={`flex items-center gap-2 px-6 py-3 rounded-lg font-medium transition-colors ${
            activeTab === 'empresas'
              ? 'bg-primary-600 text-white'
              : 'bg-gray-100 text-gray-700 hover:bg-gray-200'
          }`}
        >
          <Building2 className="w-5 h-5" />
          Empresas
        </button>
      </div>

      {/* Filters */}
      <div className="card mb-6">
        <div className="flex flex-wrap gap-4">
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">UF</label>
            <select
              value={filters.uf}
              onChange={(e) => setFilters({ ...filters, uf: e.target.value })}
              className="input w-32"
            >
              <option value="">Todas</option>
              {ufs.map((uf) => (
                <option key={uf} value={uf}>{uf}</option>
              ))}
            </select>
          </div>

          {activeTab === 'parlamentares' && (
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Partido</label>
              <select
                value={filters.partido}
                onChange={(e) => setFilters({ ...filters, partido: e.target.value })}
                className="input w-40"
              >
                <option value="">Todos</option>
                {partidos.map((p) => (
                  <option key={p} value={p}>{p}</option>
                ))}
              </select>
            </div>
          )}

          <div className="flex items-end">
            <button
              onClick={() => setFilters({ partido: '', uf: '' })}
              className="btn btn-secondary"
            >
              Limpar Filtros
            </button>
          </div>
        </div>
      </div>

      {/* Ranking List */}
      <div className="card">
        {loading ? (
          <div className="animate-pulse space-y-4">
            {[1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map((i) => (
              <div key={i} className="h-20 bg-gray-200 rounded"></div>
            ))}
          </div>
        ) : activeTab === 'parlamentares' ? (
          <div className="space-y-4">
            {parlamentares.length > 0 ? parlamentares.map((item, index) => (
              <Link
                key={item.id}
                href={`/parlamentar/${item.id}`}
                className="flex items-center justify-between p-4 bg-gray-50 rounded-lg hover:bg-gray-100 transition-colors"
              >
                <div className="flex items-center gap-4">
                  <span className="text-2xl font-bold text-gray-400 w-10">
                    {index + 1}
                  </span>
                  {item.foto_url ? (
                    <img
                      src={item.foto_url}
                      alt={item.nome}
                      className="w-12 h-12 rounded-full object-cover"
                    />
                  ) : (
                    <div className="w-12 h-12 rounded-full bg-gray-200 flex items-center justify-center">
                      <Users className="w-6 h-6 text-gray-400" />
                    </div>
                  )}
                  <div>
                    <p className="font-medium text-gray-900">{item.nome}</p>
                    <p className="text-sm text-gray-500">
                      {item.partido}/{item.uf} - {item.cargo?.replace('_', ' ')}
                    </p>
                  </div>
                </div>
                <div className="flex items-center gap-4">
                  {item.alerts && item.alerts.length > 0 && (
                    <span className="text-sm text-warning-600">
                      {item.alerts.length} alerta{item.alerts.length > 1 ? 's' : ''}
                    </span>
                  )}
                  <RiskBadge level={item.risk_level} score={item.risk_score} />
                </div>
              </Link>
            )) : (
              <p className="text-center text-gray-500 py-8">
                Nenhum parlamentar encontrado com os filtros selecionados
              </p>
            )}
          </div>
        ) : (
          <div className="space-y-4">
            {empresas.length > 0 ? empresas.map((item, index) => (
              <Link
                key={item.cnpj}
                href={`/empresa/${item.cnpj}`}
                className="flex items-center justify-between p-4 bg-gray-50 rounded-lg hover:bg-gray-100 transition-colors"
              >
                <div className="flex items-center gap-4">
                  <span className="text-2xl font-bold text-gray-400 w-10">
                    {index + 1}
                  </span>
                  <div className="w-12 h-12 rounded-lg bg-green-100 flex items-center justify-center">
                    <Building2 className="w-6 h-6 text-green-600" />
                  </div>
                  <div>
                    <p className="font-medium text-gray-900 truncate max-w-md">
                      {item.razao_social || item.nome_fantasia || item.nome}
                    </p>
                    <p className="text-sm text-gray-500">
                      {item.total_recebido
                        ? `R$ ${(item.total_recebido / 1e6).toFixed(2)}M recebidos`
                        : item.situacao || ''
                      }
                      {item.num_parlamentares && ` • ${item.num_parlamentares} parlamentares`}
                      {item.num_transacoes && ` • ${item.num_transacoes} transações`}
                    </p>
                  </div>
                </div>
                <div className="flex items-center gap-4">
                  {item.alerts && item.alerts.length > 0 && (
                    <span className="text-sm text-orange-600 bg-orange-50 px-2 py-1 rounded">
                      {item.alerts.length} alerta{item.alerts.length > 1 ? 's' : ''}
                    </span>
                  )}
                  <RiskBadge level={item.risk_level} score={item.risk_score} />
                </div>
              </Link>
            )) : (
              <p className="text-center text-gray-500 py-8">
                Nenhuma empresa encontrada com os filtros selecionados
              </p>
            )}
          </div>
        )}
      </div>
    </div>
  )
}

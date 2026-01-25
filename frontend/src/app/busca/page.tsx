'use client'

import { useState, useCallback, useEffect } from 'react'
import Link from 'next/link'
import { Search, User, Building2, MapPin, AlertTriangle, Filter, X } from 'lucide-react'
import { RiskBadge } from '@/components/ui/RiskBadge'
import { api } from '@/lib/api'
import type { SearchResult } from '@/lib/types'

type EntityType = 'PARLAMENTAR' | 'EMPRESA' | 'MUNICIPIO' | ''

export default function BuscaPage() {
  const [query, setQuery] = useState('')
  const [results, setResults] = useState<SearchResult[]>([])
  const [loading, setLoading] = useState(false)
  const [total, setTotal] = useState(0)
  const [typeFilter, setTypeFilter] = useState<EntityType>('')
  const [hasSearched, setHasSearched] = useState(false)

  const handleSearch = useCallback(async () => {
    if (!query.trim()) {
      setResults([])
      setTotal(0)
      setHasSearched(false)
      return
    }

    setLoading(true)
    setHasSearched(true)

    try {
      const data = await api.search(query, typeFilter || undefined, 50)
      setResults(data.results || [])
      setTotal(data.total || 0)
    } catch (error) {
      console.error('Search error:', error)
      setResults([])
      setTotal(0)
    } finally {
      setLoading(false)
    }
  }, [query, typeFilter])

  useEffect(() => {
    const timer = setTimeout(() => {
      if (query.length >= 2) {
        handleSearch()
      }
    }, 300)

    return () => clearTimeout(timer)
  }, [query, typeFilter, handleSearch])

  const getEntityIcon = (type: string) => {
    switch (type) {
      case 'PARLAMENTAR':
        return <User className="w-5 h-5 text-blue-500" />
      case 'EMPRESA':
        return <Building2 className="w-5 h-5 text-green-500" />
      case 'MUNICIPIO':
        return <MapPin className="w-5 h-5 text-purple-500" />
      default:
        return null
    }
  }

  const getEntityLink = (result: SearchResult) => {
    switch (result.type) {
      case 'PARLAMENTAR':
        return `/parlamentar/${result.id}`
      case 'EMPRESA':
        return `/empresa/${result.cnpj}`
      case 'MUNICIPIO':
        return `/municipio/${result.ibge_code}`
      default:
        return '#'
    }
  }

  const getEntityName = (result: SearchResult) => {
    return result.nome || result.razao_social || 'N/A'
  }

  const getEntitySubtitle = (result: SearchResult) => {
    switch (result.type) {
      case 'PARLAMENTAR':
        return `${result.partido || '-'} / ${result.uf || '-'} - ${result.cargo || 'Deputado'}`
      case 'EMPRESA':
        return `CNPJ: ${result.cnpj} - ${result.situacao || 'N/A'}`
      case 'MUNICIPIO':
        return `${result.uf || '-'}`
      default:
        return ''
    }
  }

  const getTypeLabel = (type: string) => {
    const labels: Record<string, string> = {
      PARLAMENTAR: 'Parlamentar',
      EMPRESA: 'Empresa',
      MUNICIPIO: 'Município',
    }
    return labels[type] || type
  }

  return (
    <div className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
      <div className="mb-8">
        <h1 className="text-3xl font-bold text-gray-900 mb-2">
          Busca Avançada
        </h1>
        <p className="text-gray-600">
          Pesquise parlamentares, empresas e municípios por nome, CNPJ ou código.
        </p>
      </div>

      {/* Search Box */}
      <div className="card mb-6">
        <div className="flex flex-col md:flex-row gap-4">
          <div className="flex-1 relative">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-5 h-5 text-gray-400" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Digite o nome, CNPJ ou código..."
              className="w-full pl-10 pr-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500 text-lg"
              autoFocus
            />
            {query && (
              <button
                onClick={() => setQuery('')}
                className="absolute right-3 top-1/2 -translate-y-1/2 text-gray-400 hover:text-gray-600"
              >
                <X className="w-5 h-5" />
              </button>
            )}
          </div>

          {/* Type Filter */}
          <div className="flex items-center gap-2">
            <Filter className="w-5 h-5 text-gray-400" />
            <select
              value={typeFilter}
              onChange={(e) => setTypeFilter(e.target.value as EntityType)}
              className="px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
            >
              <option value="">Todos os tipos</option>
              <option value="PARLAMENTAR">Parlamentares</option>
              <option value="EMPRESA">Empresas</option>
              <option value="MUNICIPIO">Municípios</option>
            </select>
          </div>
        </div>
      </div>

      {/* Results */}
      {loading ? (
        <div className="card">
          <div className="animate-pulse space-y-4">
            {[1, 2, 3, 4, 5].map((i) => (
              <div key={i} className="flex items-center gap-4">
                <div className="w-10 h-10 bg-gray-200 rounded-full"></div>
                <div className="flex-1">
                  <div className="h-4 bg-gray-200 rounded w-1/3 mb-2"></div>
                  <div className="h-3 bg-gray-200 rounded w-1/2"></div>
                </div>
              </div>
            ))}
          </div>
        </div>
      ) : hasSearched ? (
        <div className="card">
          {/* Results Header */}
          <div className="flex items-center justify-between mb-4 pb-4 border-b">
            <p className="text-gray-600">
              {total > 0 ? (
                <>
                  <span className="font-semibold">{total}</span> resultado{total !== 1 ? 's' : ''} encontrado{total !== 1 ? 's' : ''}
                  {query && <> para &quot;<span className="font-semibold">{query}</span>&quot;</>}
                </>
              ) : (
                <>Nenhum resultado encontrado para &quot;<span className="font-semibold">{query}</span>&quot;</>
              )}
            </p>
          </div>

          {/* Results List */}
          {results.length > 0 ? (
            <div className="divide-y divide-gray-100">
              {results.map((result, index) => (
                <Link
                  key={`${result.type}-${result.id || result.cnpj || result.ibge_code || index}`}
                  href={getEntityLink(result)}
                  className="flex items-center gap-4 py-4 hover:bg-gray-50 -mx-6 px-6 transition-colors"
                >
                  <div className="w-10 h-10 rounded-full bg-gray-100 flex items-center justify-center">
                    {getEntityIcon(result.type)}
                  </div>

                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2 mb-1">
                      <span className="text-xs font-medium px-2 py-0.5 rounded bg-gray-100 text-gray-600">
                        {getTypeLabel(result.type)}
                      </span>
                      <p className="font-medium text-gray-900 truncate">
                        {getEntityName(result)}
                      </p>
                    </div>
                    <p className="text-sm text-gray-500 truncate">
                      {getEntitySubtitle(result)}
                    </p>
                  </div>

                  {result.risk_score !== undefined && (
                    <div className="flex items-center gap-2">
                      <RiskBadge
                        level={result.risk_level}
                        score={result.risk_score}
                        showScore
                      />
                    </div>
                  )}
                </Link>
              ))}
            </div>
          ) : (
            <div className="text-center py-12">
              <AlertTriangle className="w-12 h-12 text-gray-300 mx-auto mb-4" />
              <p className="text-gray-500">
                Tente buscar por outro termo ou ajuste os filtros.
              </p>
            </div>
          )}
        </div>
      ) : (
        <div className="card">
          <div className="text-center py-12">
            <Search className="w-12 h-12 text-gray-300 mx-auto mb-4" />
            <p className="text-gray-500">
              Digite pelo menos 2 caracteres para buscar.
            </p>
          </div>
        </div>
      )}

      {/* Quick Search Suggestions */}
      {!hasSearched && (
        <div className="mt-6">
          <h3 className="text-sm font-medium text-gray-500 mb-3">
            Sugestões de busca
          </h3>
          <div className="flex flex-wrap gap-2">
            {['PT', 'PL', 'PSDB', 'MDB', 'São Paulo', 'Rio de Janeiro', 'Brasília'].map((suggestion) => (
              <button
                key={suggestion}
                onClick={() => setQuery(suggestion)}
                className="px-3 py-1.5 bg-gray-100 text-gray-700 rounded-full text-sm hover:bg-gray-200 transition-colors"
              >
                {suggestion}
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

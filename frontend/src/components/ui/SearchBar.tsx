'use client'

import { useState, useEffect, useRef } from 'react'
import { useRouter } from 'next/navigation'
import { Search, X, User, Building2, MapPin } from 'lucide-react'
import { api } from '@/lib/api'
import type { SearchResult } from '@/lib/types'

export function SearchBar() {
  const [query, setQuery] = useState('')
  const [results, setResults] = useState<SearchResult[]>([])
  const [loading, setLoading] = useState(false)
  const [showDropdown, setShowDropdown] = useState(false)
  const inputRef = useRef<HTMLInputElement>(null)
  const dropdownRef = useRef<HTMLDivElement>(null)
  const router = useRouter()

  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (
        dropdownRef.current &&
        !dropdownRef.current.contains(event.target as Node) &&
        inputRef.current &&
        !inputRef.current.contains(event.target as Node)
      ) {
        setShowDropdown(false)
      }
    }

    document.addEventListener('mousedown', handleClickOutside)
    return () => document.removeEventListener('mousedown', handleClickOutside)
  }, [])

  useEffect(() => {
    if (query.length < 2) {
      setResults([])
      return
    }

    const timeoutId = setTimeout(async () => {
      setLoading(true)
      try {
        const data = await api.search(query)
        setResults(data.results || [])
        setShowDropdown(true)
      } catch (error) {
        console.error('Search error:', error)
      } finally {
        setLoading(false)
      }
    }, 300)

    return () => clearTimeout(timeoutId)
  }, [query])

  const handleSelect = (result: SearchResult) => {
    setShowDropdown(false)
    setQuery('')

    if (result.type === 'PARLAMENTAR') {
      router.push(`/parlamentar/${result.id}`)
    } else if (result.type === 'EMPRESA') {
      router.push(`/empresa/${result.cnpj}`)
    } else if (result.type === 'MUNICIPIO') {
      router.push(`/municipio/${result.ibge_code}`)
    }
  }

  const getIcon = (type: string) => {
    switch (type) {
      case 'PARLAMENTAR':
        return <User className="w-4 h-4 text-blue-600" />
      case 'EMPRESA':
        return <Building2 className="w-4 h-4 text-green-600" />
      case 'MUNICIPIO':
        return <MapPin className="w-4 h-4 text-purple-600" />
      default:
        return <Search className="w-4 h-4 text-gray-400" />
    }
  }

  return (
    <div className="relative">
      <div className="relative">
        <Search className="absolute left-4 top-1/2 transform -translate-y-1/2 w-5 h-5 text-gray-400" />
        <input
          ref={inputRef}
          type="text"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onFocus={() => query.length >= 2 && setShowDropdown(true)}
          placeholder="Buscar parlamentar, empresa ou município..."
          className="w-full pl-12 pr-10 py-4 text-lg border border-gray-300 rounded-xl focus:outline-none focus:ring-2 focus:ring-primary-500 focus:border-transparent shadow-sm"
        />
        {query && (
          <button
            onClick={() => {
              setQuery('')
              setResults([])
              inputRef.current?.focus()
            }}
            className="absolute right-4 top-1/2 transform -translate-y-1/2 text-gray-400 hover:text-gray-600"
          >
            <X className="w-5 h-5" />
          </button>
        )}
      </div>

      {/* Dropdown */}
      {showDropdown && (query.length >= 2) && (
        <div
          ref={dropdownRef}
          className="absolute top-full left-0 right-0 mt-2 bg-white rounded-xl shadow-lg border border-gray-200 max-h-96 overflow-y-auto z-50"
        >
          {loading ? (
            <div className="p-4 text-center text-gray-500">
              Buscando...
            </div>
          ) : results.length > 0 ? (
            <ul className="py-2">
              {results.map((result, index) => (
                <li key={`${result.type}-${result.id || result.cnpj || result.ibge_code}-${index}`}>
                  <button
                    onClick={() => handleSelect(result)}
                    className="w-full px-4 py-3 flex items-center gap-3 hover:bg-gray-50 text-left"
                  >
                    {getIcon(result.type)}
                    <div className="flex-1 min-w-0">
                      <p className="font-medium text-gray-900 truncate">
                        {result.nome || result.razao_social}
                      </p>
                      <p className="text-sm text-gray-500">
                        {result.type === 'PARLAMENTAR' && `${result.partido}/${result.uf}`}
                        {result.type === 'EMPRESA' && result.uf}
                        {result.type === 'MUNICIPIO' && result.uf}
                      </p>
                    </div>
                    {result.risk_level && (
                      <span className={`badge badge-${result.risk_level === 'ALTO' || result.risk_level === 'MUITO_ALTO' ? 'danger' : 'info'}`}>
                        {result.risk_level}
                      </span>
                    )}
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <div className="p-4 text-center text-gray-500">
              Nenhum resultado encontrado
            </div>
          )}
        </div>
      )}
    </div>
  )
}

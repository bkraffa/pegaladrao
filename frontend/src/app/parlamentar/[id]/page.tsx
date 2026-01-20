'use client'

import { useState, useEffect } from 'react'
import { useParams } from 'next/navigation'
import Link from 'next/link'
import { ArrowLeft, User, Mail, MapPin, Building2, AlertTriangle } from 'lucide-react'
import { RiskBadge } from '@/components/ui/RiskBadge'
import { api } from '@/lib/api'
import type { Parlamentar, Emenda } from '@/lib/types'

export default function ParlamentarPage() {
  const params = useParams()
  const id = params.id as string

  const [parlamentar, setParlamentar] = useState<Parlamentar | null>(null)
  const [emendas, setEmendas] = useState<Emenda[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    async function loadData() {
      try {
        const [parlData, emendasData] = await Promise.all([
          api.getParlamentar(id),
          api.getParlamentarEmendas(id),
        ])
        setParlamentar(parlData)
        setEmendas(emendasData.emendas || [])
      } catch (err) {
        setError('Erro ao carregar dados do parlamentar')
        console.error(err)
      } finally {
        setLoading(false)
      }
    }
    loadData()
  }, [id])

  const formatCurrency = (value: number) => {
    return new Intl.NumberFormat('pt-BR', {
      style: 'currency',
      currency: 'BRL',
    }).format(value)
  }

  if (loading) {
    return (
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
        <div className="animate-pulse">
          <div className="h-8 w-64 bg-gray-200 rounded mb-8"></div>
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
            <div className="lg:col-span-1">
              <div className="h-96 bg-gray-200 rounded-lg"></div>
            </div>
            <div className="lg:col-span-2">
              <div className="h-64 bg-gray-200 rounded-lg"></div>
            </div>
          </div>
        </div>
      </div>
    )
  }

  if (error || !parlamentar) {
    return (
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
        <div className="text-center py-12">
          <p className="text-red-600">{error || 'Parlamentar não encontrado'}</p>
          <Link href="/" className="text-primary-600 hover:text-primary-700 mt-4 inline-block">
            Voltar para a página inicial
          </Link>
        </div>
      </div>
    )
  }

  const totalEmendas = emendas.reduce((acc, e) => acc + (e.valor || e.valor_empenhado || 0), 0)

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
      {/* Back button */}
      <Link
        href="/"
        className="inline-flex items-center gap-2 text-gray-600 hover:text-gray-900 mb-6"
      >
        <ArrowLeft className="w-4 h-4" />
        Voltar
      </Link>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
        {/* Profile Card */}
        <div className="lg:col-span-1">
          <div className="card">
            <div className="text-center">
              {parlamentar.foto_url ? (
                <img
                  src={parlamentar.foto_url}
                  alt={parlamentar.nome}
                  className="w-32 h-32 rounded-full mx-auto mb-4 object-cover"
                />
              ) : (
                <div className="w-32 h-32 rounded-full bg-gray-200 mx-auto mb-4 flex items-center justify-center">
                  <User className="w-16 h-16 text-gray-400" />
                </div>
              )}

              <h1 className="text-2xl font-bold text-gray-900">{parlamentar.nome}</h1>
              <p className="text-lg text-gray-600 mt-1">
                {parlamentar.partido}/{parlamentar.uf}
              </p>
              <p className="text-sm text-gray-500 mt-1 capitalize">
                {parlamentar.cargo?.replace('_', ' ')}
              </p>
            </div>

            <div className="mt-6 pt-6 border-t">
              <div className="flex justify-between items-center mb-4">
                <span className="text-gray-600">Score de Risco</span>
                <RiskBadge level={parlamentar.risk_level} score={parlamentar.risk_score} />
              </div>

              {parlamentar.email && (
                <div className="flex items-center gap-2 text-sm text-gray-600 mb-2">
                  <Mail className="w-4 h-4" />
                  <a href={`mailto:${parlamentar.email}`} className="hover:text-primary-600">
                    {parlamentar.email}
                  </a>
                </div>
              )}

              <div className="flex items-center gap-2 text-sm text-gray-600">
                <MapPin className="w-4 h-4" />
                <span>{parlamentar.uf}</span>
              </div>
            </div>

            {/* Alerts */}
            {parlamentar.alerts && parlamentar.alerts.length > 0 && (
              <div className="mt-6 pt-6 border-t">
                <h3 className="text-sm font-semibold text-gray-900 mb-3 flex items-center gap-2">
                  <AlertTriangle className="w-4 h-4 text-warning-500" />
                  Alertas
                </h3>
                <ul className="space-y-2">
                  {parlamentar.alerts.map((alert, i) => (
                    <li key={i} className="text-sm text-warning-700 bg-warning-50 p-2 rounded">
                      {alert.replace(/_/g, ' ')}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {/* Graph Link */}
            <div className="mt-6 pt-6 border-t">
              <Link
                href={`/grafo?entity=PARLAMENTAR%23${id}`}
                className="btn btn-primary w-full text-center"
              >
                Ver Mapa de Conexões
              </Link>
            </div>
          </div>
        </div>

        {/* Content */}
        <div className="lg:col-span-2 space-y-6">
          {/* Summary */}
          <div className="card">
            <h2 className="text-xl font-semibold text-gray-900 mb-4">Resumo de Emendas</h2>
            <div className="grid grid-cols-2 gap-4">
              <div className="bg-gray-50 p-4 rounded-lg">
                <p className="text-sm text-gray-600">Total em Emendas</p>
                <p className="text-2xl font-bold text-gray-900">{formatCurrency(totalEmendas)}</p>
              </div>
              <div className="bg-gray-50 p-4 rounded-lg">
                <p className="text-sm text-gray-600">Quantidade de Emendas</p>
                <p className="text-2xl font-bold text-gray-900">{emendas.length}</p>
              </div>
            </div>
          </div>

          {/* Emendas List */}
          <div className="card">
            <h2 className="text-xl font-semibold text-gray-900 mb-4">Emendas Recentes</h2>
            {emendas.length > 0 ? (
              <div className="space-y-4">
                {emendas.slice(0, 10).map((emenda) => (
                  <div
                    key={emenda.id}
                    className="flex items-center justify-between p-4 bg-gray-50 rounded-lg"
                  >
                    <div>
                      <p className="font-medium text-gray-900">
                        {emenda.tipo || 'Emenda'} - {emenda.ano}
                      </p>
                      <p className="text-sm text-gray-500 truncate max-w-md">
                        {emenda.objeto || 'Sem descrição'}
                      </p>
                    </div>
                    <div className="text-right">
                      <p className="font-semibold text-gray-900">
                        {formatCurrency(emenda.valor || emenda.valor_empenhado || 0)}
                      </p>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-gray-500 text-center py-4">
                Nenhuma emenda encontrada
              </p>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}

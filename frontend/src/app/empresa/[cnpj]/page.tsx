'use client'

import { useState, useEffect } from 'react'
import { useParams } from 'next/navigation'
import Link from 'next/link'
import { ArrowLeft, Building2, MapPin, Calendar, AlertTriangle, Users } from 'lucide-react'
import { RiskBadge } from '@/components/ui/RiskBadge'
import { api } from '@/lib/api'
import type { Empresa, Emenda, Socio } from '@/lib/types'

export default function EmpresaPage() {
  const params = useParams()
  const cnpj = params.cnpj as string

  const [empresa, setEmpresa] = useState<Empresa | null>(null)
  const [emendas, setEmendas] = useState<Emenda[]>([])
  const [socios, setSocios] = useState<Socio[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    async function loadData() {
      try {
        const [empresaData, emendasData, sociosData] = await Promise.all([
          api.getEmpresa(cnpj),
          api.getEmpresaEmendas(cnpj).catch(() => ({ emendas: [] })),
          api.getEmpresaSocios(cnpj).catch(() => ({ socios: [] })),
        ])
        setEmpresa(empresaData)
        setEmendas(emendasData.emendas || [])
        setSocios(sociosData.socios || [])
      } catch (err) {
        setError('Erro ao carregar dados da empresa')
        console.error(err)
      } finally {
        setLoading(false)
      }
    }
    loadData()
  }, [cnpj])

  const formatCurrency = (value: number) => {
    return new Intl.NumberFormat('pt-BR', {
      style: 'currency',
      currency: 'BRL',
    }).format(value)
  }

  const formatCNPJ = (cnpj: string) => {
    const digits = cnpj.replace(/\D/g, '').padStart(14, '0')
    return `${digits.slice(0, 2)}.${digits.slice(2, 5)}.${digits.slice(5, 8)}/${digits.slice(8, 12)}-${digits.slice(12, 14)}`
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

  if (error || !empresa) {
    return (
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
        <div className="text-center py-12">
          <p className="text-red-600">{error || 'Empresa não encontrada'}</p>
          <Link href="/" className="text-primary-600 hover:text-primary-700 mt-4 inline-block">
            Voltar para a página inicial
          </Link>
        </div>
      </div>
    )
  }

  const totalRecebido = emendas.reduce((acc, e) => acc + (e.valor || e.valor_empenhado || 0), 0)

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
            <div className="flex items-center gap-4 mb-6">
              <div className="p-3 bg-green-100 rounded-lg">
                <Building2 className="w-8 h-8 text-green-600" />
              </div>
              <div>
                <h1 className="text-xl font-bold text-gray-900">
                  {empresa.razao_social || empresa.nome_fantasia}
                </h1>
                {empresa.nome_fantasia && empresa.razao_social !== empresa.nome_fantasia && (
                  <p className="text-sm text-gray-500">{empresa.nome_fantasia}</p>
                )}
              </div>
            </div>

            <div className="space-y-3 text-sm">
              <div className="flex items-center gap-2 text-gray-600">
                <span className="font-medium">CNPJ:</span>
                <span>{formatCNPJ(empresa.cnpj)}</span>
              </div>

              <div className="flex items-center gap-2 text-gray-600">
                <MapPin className="w-4 h-4" />
                <span>{empresa.municipio ? `${empresa.municipio} - ` : ''}{empresa.uf}</span>
              </div>

              {empresa.data_abertura && (
                <div className="flex items-center gap-2 text-gray-600">
                  <Calendar className="w-4 h-4" />
                  <span>Abertura: {new Date(empresa.data_abertura).toLocaleDateString('pt-BR')}</span>
                </div>
              )}

              <div className="flex items-center gap-2">
                <span className="font-medium text-gray-600">Situação:</span>
                <span className={`badge ${empresa.situacao === 'ATIVA' ? 'badge-success' : 'badge-warning'}`}>
                  {empresa.situacao}
                </span>
              </div>

              {empresa.cnae_descricao && (
                <div className="pt-3 border-t">
                  <p className="font-medium text-gray-700 mb-1">Atividade Principal</p>
                  <p className="text-gray-600">{empresa.cnae_descricao}</p>
                  <p className="text-xs text-gray-400">CNAE: {empresa.cnae_principal}</p>
                </div>
              )}
            </div>

            <div className="mt-6 pt-6 border-t">
              <div className="flex justify-between items-center">
                <span className="text-gray-600">Score de Risco</span>
                <RiskBadge level={empresa.risk_level} score={empresa.risk_score} />
              </div>
            </div>

            {/* Alerts */}
            {empresa.alerts && empresa.alerts.length > 0 && (
              <div className="mt-6 pt-6 border-t">
                <h3 className="text-sm font-semibold text-gray-900 mb-3 flex items-center gap-2">
                  <AlertTriangle className="w-4 h-4 text-warning-500" />
                  Alertas
                </h3>
                <ul className="space-y-2">
                  {empresa.alerts.map((alert, i) => (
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
                href={`/grafo?entity=EMPRESA%23${cnpj}`}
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
            <h2 className="text-xl font-semibold text-gray-900 mb-4">Resumo</h2>
            <div className="grid grid-cols-2 gap-4">
              <div className="bg-gray-50 p-4 rounded-lg">
                <p className="text-sm text-gray-600">Total Recebido em Emendas</p>
                <p className="text-2xl font-bold text-gray-900">{formatCurrency(totalRecebido)}</p>
              </div>
              <div className="bg-gray-50 p-4 rounded-lg">
                <p className="text-sm text-gray-600">Emendas Recebidas</p>
                <p className="text-2xl font-bold text-gray-900">{emendas.length}</p>
              </div>
            </div>
          </div>

          {/* Sócios */}
          {socios.length > 0 && (
            <div className="card">
              <h2 className="text-xl font-semibold text-gray-900 mb-4 flex items-center gap-2">
                <Users className="w-5 h-5" />
                Quadro Societário
              </h2>
              <div className="space-y-3">
                {socios.map((socio, index) => (
                  <div
                    key={index}
                    className="flex items-center justify-between p-3 bg-gray-50 rounded-lg"
                  >
                    <div>
                      <p className="font-medium text-gray-900">{socio.nome}</p>
                      <p className="text-sm text-gray-500">{socio.qualificacao}</p>
                    </div>
                    <span className="text-sm text-gray-400">
                      {socio.cpf_masked}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Emendas */}
          <div className="card">
            <h2 className="text-xl font-semibold text-gray-900 mb-4">Emendas Recebidas</h2>
            {emendas.length > 0 ? (
              <div className="space-y-4">
                {emendas.slice(0, 10).map((emenda) => (
                  <div
                    key={emenda.id}
                    className="flex items-center justify-between p-4 bg-gray-50 rounded-lg"
                  >
                    <div>
                      <p className="font-medium text-gray-900">
                        {emenda.autor_nome || 'Parlamentar'}
                      </p>
                      <p className="text-sm text-gray-500">
                        {emenda.partido}/{emenda.uf} - {emenda.ano}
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

'use client'

import { useState, useEffect } from 'react'
import { useParams } from 'next/navigation'
import Link from 'next/link'
import { motion } from 'framer-motion'
import {
  ArrowLeft, User, MapPin, AlertTriangle, Building2, Users,
  DollarSign, FileText, Briefcase, TrendingUp, TrendingDown,
  ChevronDown, ChevronUp, ExternalLink, Fuel, Network, Eye
} from 'lucide-react'
import { RiskGauge } from '@/components/charts/RiskGauge'
import { ComparisonChart, SimpleComparisonBar } from '@/components/charts/ComparisonChart'
import { MoneyFlowSankey, buildParlamentarSankeyData } from '@/components/charts/MoneyFlowSankey'
import { ExpenseBreakdown } from '@/components/charts/ExpenseBreakdown'
import { api } from '@/lib/api'
import type {
  Parlamentar, EmendasResponse, DoacoesResponse,
  ComparacaoUFResponse, GabineteResponse
} from '@/lib/types'

function formatCurrency(value: number): string {
  return new Intl.NumberFormat('pt-BR', {
    style: 'currency', currency: 'BRL'
  }).format(value)
}

function formatCurrencyCompact(value: number): string {
  return new Intl.NumberFormat('pt-BR', {
    style: 'currency', currency: 'BRL', notation: 'compact', maximumFractionDigits: 1
  }).format(value)
}

function formatNumber(value: number): string {
  return new Intl.NumberFormat('pt-BR').format(value)
}

// Collapsible section component
function Section({
  title, icon, children, defaultOpen = true, badge
}: {
  title: string
  icon: React.ReactNode
  children: React.ReactNode
  defaultOpen?: boolean
  badge?: React.ReactNode
}) {
  const [isOpen, setIsOpen] = useState(defaultOpen)

  return (
    <motion.div
      className="bg-white rounded-xl shadow-sm border overflow-hidden"
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
    >
      <button
        className="w-full flex items-center justify-between p-4 hover:bg-gray-50 transition-colors"
        onClick={() => setIsOpen(!isOpen)}
      >
        <div className="flex items-center gap-3">
          {icon}
          <h2 className="text-lg font-semibold">{title}</h2>
          {badge}
        </div>
        {isOpen ? <ChevronUp className="w-5 h-5" /> : <ChevronDown className="w-5 h-5" />}
      </button>
      {isOpen && <div className="p-4 pt-0 border-t">{children}</div>}
    </motion.div>
  )
}

export default function ParlamentarPage() {
  const params = useParams()
  const id = params.id as string

  const [parlamentar, setParlamentar] = useState<Parlamentar | null>(null)
  const [emendas, setEmendas] = useState<EmendasResponse | null>(null)
  const [doacoes, setDoacoes] = useState<DoacoesResponse | null>(null)
  const [comparacaoUF, setComparacaoUF] = useState<ComparacaoUFResponse | null>(null)
  const [gabinete, setGabinete] = useState<GabineteResponse | null>(null)
  const [despesasFluxo, setDespesasFluxo] = useState<{
    tipos: Array<{
      tipo: string
      valor: number
      num_transacoes: number
      fornecedores: Array<{ cnpj: string; nome: string; valor: number; count: number }>
    }>
    total: number
  } | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [activeTab, setActiveTab] = useState<'visao' | 'gastos' | 'emendas' | 'doacoes' | 'gabinete'>('visao')

  useEffect(() => {
    async function loadData() {
      try {
        const [parlData, emendasData, doacoesData, compUFData, gabineteData, despesasFluxoData] = await Promise.all([
          api.getParlamentar(id),
          api.getParlamentarEmendas(id).catch(() => null),
          api.getParlamentarDoacoes(id).catch(() => null),
          api.getParlamentarComparacaoUF(id).catch(() => null),
          api.getParlamentarGabinete(id).catch(() => null),
          api.getParlamentarDespesasFluxo(id).catch(() => null),
        ])
        setParlamentar(parlData)
        setEmendas(emendasData)
        setDoacoes(doacoesData)
        setComparacaoUF(compUFData)
        setGabinete(gabineteData)
        setDespesasFluxo(despesasFluxoData)
      } catch (err) {
        console.error(err)
        setError('Erro ao carregar dados')
      } finally {
        setLoading(false)
      }
    }
    loadData()
  }, [id])

  if (loading) {
    return (
      <div className="min-h-screen bg-gray-50 flex items-center justify-center">
        <div className="text-center">
          <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-blue-600 mx-auto" />
          <p className="mt-4 text-gray-600">Carregando dados...</p>
        </div>
      </div>
    )
  }

  if (error || !parlamentar) {
    return (
      <div className="min-h-screen bg-gray-50 flex items-center justify-center">
        <div className="text-center">
          <AlertTriangle className="w-12 h-12 text-red-500 mx-auto" />
          <p className="mt-4 text-gray-600">{error || 'Parlamentar não encontrado'}</p>
          <Link href="/" className="mt-4 text-blue-600 hover:underline inline-block">
            Voltar
          </Link>
        </div>
      </div>
    )
  }

  const risco = parlamentar.risco || { score_total: 0, nivel: 'low', num_alertas: 0 }
  const resumo = parlamentar.resumo || {
    total_despesas: 0, num_despesas: 0, total_doacoes: 0,
    num_doadores: 0, total_emendas: 0, num_emendas: 0, num_funcionarios: 0
  }

  // Build Sankey data with proper multi-level flow
  // Using despesasFluxo for: Parlamentar → Tipo → Fornecedor
  const despesasForSankey = despesasFluxo?.tipos?.map(t => ({
    tipo: t.tipo,
    valor: t.valor,
    fornecedorNome: t.fornecedores?.[0]?.nome,  // Main fornecedor for legacy compat
  })) || parlamentar.comparacao?.map(c => ({ tipo: c.tipo, valor: c.valor_parlamentar })) || []

  // Build fornecedores with tipo linkage when we have despesasFluxo
  const fornecedoresForSankey = despesasFluxo?.tipos?.flatMap(t =>
    t.fornecedores.map(f => ({
      nome: f.nome,
      cnpj: f.cnpj,
      valor: f.valor,
      tipo: t.tipo,  // Link to tipo for proper flow
    }))
  ) || parlamentar.top_fornecedores?.map(f => ({ nome: f.nome, valor: f.valor })) || []

  // Build emendas data with favorecidos for Sankey
  const emendasForSankey = emendas?.emendas?.map(e => ({
    localidade: e.localidade || 'Não especificado',
    valor: e.valor_empenhado || 0,
    codigo: e.codigo,
    // Include favorecidos from scraped data if available
    favorecido: e.favorecidos?.[0]?.nome,  // Primary favorecido for the flow
  })) || []

  // Also use top_favorecidos if available for aggregated view
  const emendasComFavorecidos = emendas?.top_favorecidos?.length
    ? emendas.top_favorecidos.map(f => ({
        localidade: f.nome,  // Use favorecido name as "localidade" for flow
        valor: f.valor,
        favorecido: f.nome,
      }))
    : emendasForSankey

  const sankeyData = buildParlamentarSankeyData(
    parlamentar.nome,
    despesasForSankey,
    fornecedoresForSankey,
    emendasComFavorecidos
  )

  const tabs = [
    { id: 'visao', label: 'Visão Geral', icon: TrendingUp },
    { id: 'gastos', label: 'Gastos', icon: DollarSign },
    { id: 'emendas', label: 'Emendas', icon: FileText },
    { id: 'doacoes', label: 'Doações', icon: Briefcase },
    { id: 'gabinete', label: 'Gabinete', icon: Users },
  ] as const

  return (
    <div className="min-h-screen bg-gray-50">
      {/* Header */}
      <div className="bg-gradient-to-r from-blue-900 to-blue-700 text-white">
        <div className="max-w-7xl mx-auto px-4 py-6">
          <Link href="/" className="inline-flex items-center gap-2 text-blue-200 hover:text-white mb-4">
            <ArrowLeft className="w-4 h-4" />
            Voltar
          </Link>

          <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-6">
            <div className="flex items-center gap-6">
              {parlamentar.foto ? (
                <img
                  src={parlamentar.foto}
                  alt={parlamentar.nome}
                  className="w-24 h-24 rounded-full border-4 border-white/20 object-cover"
                />
              ) : (
                <div className="w-24 h-24 rounded-full bg-blue-800 flex items-center justify-center border-4 border-white/20">
                  <User className="w-12 h-12 text-blue-300" />
                </div>
              )}
              <div>
                <h1 className="text-3xl font-bold">{parlamentar.nome}</h1>
                <p className="text-xl text-blue-200">{parlamentar.partido}/{parlamentar.uf}</p>
                <div className="flex items-center gap-2 mt-2 text-blue-300">
                  <MapPin className="w-4 h-4" />
                  <span>{parlamentar.distancia_brasilia?.toLocaleString()}km de Brasília</span>
                </div>
              </div>
            </div>

            <div className="flex flex-col items-center gap-4">
              <div className="bg-white/10 backdrop-blur rounded-xl p-6 text-center">
                <RiskGauge score={risco.score_total} size="lg" />
              </div>
              <Link
                href={`/grafo?entity=${encodeURIComponent(parlamentar.nome)}`}
                className="flex items-center gap-2 px-4 py-2 bg-white/20 hover:bg-white/30 rounded-lg text-sm font-medium transition-colors"
              >
                <Network className="w-4 h-4" />
                Ver Conexões
              </Link>
            </div>
          </div>
        </div>
      </div>

      {/* Stats Cards */}
      <div className="max-w-7xl mx-auto px-4 -mt-8">
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          {[
            { label: 'Despesas', value: resumo.total_despesas, sub: `${resumo.num_despesas} transações`, color: 'green' },
            { label: 'Doações', value: doacoes?.total || resumo.total_doacoes, sub: `${doacoes?.num_doadores || resumo.num_doadores} doadores`, color: 'purple' },
            { label: 'Emendas', value: emendas?.total_empenhado || resumo.total_emendas, sub: `${emendas?.num_emendas || resumo.num_emendas} emendas`, color: 'blue' },
            { label: 'Gabinete', value: gabinete?.total_salarios_estimado || 0, sub: `${gabinete?.num_funcionarios || resumo.num_funcionarios} funcionários`, color: 'orange' },
          ].map((stat) => (
            <motion.div
              key={stat.label}
              className={`bg-white rounded-xl shadow-lg p-4 border-l-4 border-${stat.color}-500`}
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
            >
              <p className="text-sm text-gray-500">{stat.label}</p>
              <p className="text-2xl font-bold text-gray-900">{formatCurrencyCompact(stat.value)}</p>
              <p className="text-xs text-gray-400">{stat.sub}</p>
            </motion.div>
          ))}
        </div>
      </div>

      {/* Tab Navigation */}
      <div className="max-w-7xl mx-auto px-4 mt-8">
        <div className="flex gap-2 overflow-x-auto pb-2">
          {tabs.map((tab) => (
            <button
              key={tab.id}
              onClick={() => setActiveTab(tab.id)}
              className={`flex items-center gap-2 px-4 py-2 rounded-lg font-medium transition-colors whitespace-nowrap ${
                activeTab === tab.id
                  ? 'bg-blue-600 text-white'
                  : 'bg-white text-gray-600 hover:bg-gray-100'
              }`}
            >
              <tab.icon className="w-4 h-4" />
              {tab.label}
            </button>
          ))}
        </div>
      </div>

      {/* Content */}
      <div className="max-w-7xl mx-auto px-4 py-8 space-y-6">
        {/* Visão Geral */}
        {activeTab === 'visao' && (
          <>
            {/* Alertas */}
            {parlamentar.suspeitas && parlamentar.suspeitas.length > 0 && (
              <Section
                title="Alertas Identificados"
                icon={<AlertTriangle className="w-5 h-5 text-red-500" />}
                badge={
                  <span className="bg-red-100 text-red-700 text-xs px-2 py-1 rounded-full">
                    {parlamentar.suspeitas.length}
                  </span>
                }
              >
                <div className="space-y-4">
                  {parlamentar.suspeitas.map((s, i) => (
                    <div
                      key={i}
                      className={`p-4 rounded-lg border-l-4 ${
                        s.severidade === 'ALTA' ? 'bg-red-50 border-red-500' : 'bg-yellow-50 border-yellow-500'
                      }`}
                    >
                      <div className="flex justify-between items-start mb-2">
                        <div className="flex items-center gap-2">
                          <span className={`text-xs px-2 py-0.5 rounded font-medium ${
                            s.tipo === 'SUPERFATURAMENTO' ? 'bg-red-100 text-red-700' :
                            s.tipo === 'NEPOTISMO' ? 'bg-purple-100 text-purple-700' :
                            s.tipo === 'DOADOR_FORNECEDOR' ? 'bg-orange-100 text-orange-700' :
                            s.tipo === 'GASTO_GEOGRAFICO_ANOMALO' ? 'bg-blue-100 text-blue-700' :
                            'bg-gray-100 text-gray-700'
                          }`}>
                            {s.tipo.replace(/_/g, ' ')}
                          </span>
                          <h3 className="font-semibold">{s.titulo}</h3>
                        </div>
                        <div className="flex items-center gap-2">
                          <span className="text-xs font-bold text-gray-500">Score: {s.score}</span>
                          <span className={`text-xs px-2 py-1 rounded ${
                            s.severidade === 'ALTA' ? 'bg-red-600 text-white' : 'bg-yellow-500 text-white'
                          }`}>
                            {s.severidade}
                          </span>
                        </div>
                      </div>
                      <p className="text-sm text-gray-600 mb-2">{s.descricao}</p>
                      {s.detalhes && (
                        <p className="text-xs text-gray-500 italic mb-3">{s.detalhes}</p>
                      )}

                      {/* Evidências específicas por tipo */}
                      {s.tipo === 'DOADOR_FORNECEDOR' && s.evidencias && (s.evidencias as Array<{nome?: string; cpf_cnpj?: string; valor_doado?: number; valor_recebido?: number}>).length > 0 && (
                        <div className="mt-3 bg-white/50 rounded p-3">
                          <p className="text-xs font-medium text-gray-700 mb-2">Doadores que viraram fornecedores:</p>
                          <div className="space-y-2">
                            {(s.evidencias as Array<{nome?: string; cpf_cnpj?: string; valor_doado?: number; valor_recebido?: number}>).slice(0, 5).map((ev, j) => (
                              <div key={j} className="flex justify-between text-xs bg-white p-2 rounded">
                                <div>
                                  <p className="font-medium">{ev.nome}</p>
                                  <p className="text-gray-400">{ev.cpf_cnpj}</p>
                                </div>
                                <div className="text-right">
                                  <p className="text-purple-600">Doou: {formatCurrency(ev.valor_doado || 0)}</p>
                                  <p className="text-green-600">Recebeu: {formatCurrency(ev.valor_recebido || 0)}</p>
                                </div>
                              </div>
                            ))}
                          </div>
                        </div>
                      )}

                      {s.tipo === 'NEPOTISMO' && s.evidencias && (s.evidencias as Array<{funcionario_nome?: string; funcionario_cargo?: string; confianca?: number; sobrenomes_comuns?: string[]}>).length > 0 && (
                        <div className="mt-3 bg-white/50 rounded p-3">
                          <p className="text-xs font-medium text-gray-700 mb-2">Funcionários com sobrenome coincidente:</p>
                          <div className="space-y-2">
                            {(s.evidencias as Array<{funcionario_nome?: string; funcionario_cargo?: string; confianca?: number; sobrenomes_comuns?: string[]}>).slice(0, 5).map((ev, j) => (
                              <div key={j} className="flex justify-between text-xs bg-white p-2 rounded">
                                <div>
                                  <p className="font-medium">{ev.funcionario_nome}</p>
                                  <p className="text-gray-400">Cargo: {ev.funcionario_cargo}</p>
                                </div>
                                <div className="text-right">
                                  <span className="bg-red-100 text-red-700 px-2 py-0.5 rounded">
                                    {((ev.confianca || 0) * 100).toFixed(0)}% confiança
                                  </span>
                                  <p className="text-xs text-gray-500 mt-1">
                                    Sobrenomes: {ev.sobrenomes_comuns?.join(', ')}
                                  </p>
                                </div>
                              </div>
                            ))}
                          </div>
                        </div>
                      )}

                      {s.comparacoes && s.comparacoes.length > 0 && (
                        <div className="mt-4 space-y-3">
                          <p className="text-xs font-medium text-gray-700">Comparação com média:</p>
                          {s.comparacoes.slice(0, 3).map((c, j) => (
                            <SimpleComparisonBar
                              key={j}
                              label={c.tipo}
                              value={c.valor_parlamentar}
                              comparison={c.media_camara}
                            />
                          ))}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </Section>
            )}

            {/* Fluxo do Dinheiro */}
            <Section
              title="Fluxo do Dinheiro"
              icon={<TrendingUp className="w-5 h-5 text-blue-500" />}
            >
              <p className="text-sm text-gray-500 mb-4">
                Visualização de como os recursos fluem do parlamentar para fornecedores e destinos de emendas
              </p>
              <MoneyFlowSankey data={sankeyData} height={400} />
            </Section>

            {/* Comparação com Estado */}
            {comparacaoUF && comparacaoUF.comparacoes?.length > 0 && (
              <Section
                title={`Comparação com ${comparacaoUF.uf}`}
                icon={<MapPin className="w-5 h-5 text-green-500" />}
              >
                <p className="text-sm text-gray-500 mb-4">
                  Como os gastos deste parlamentar se comparam com outros do mesmo estado
                </p>
                <ComparisonChart data={comparacaoUF.comparacoes} height={350} compareWith="both" />
              </Section>
            )}
          </>
        )}

        {/* Gastos */}
        {activeTab === 'gastos' && (
          <>
            {/* Expense Breakdown - Estimated Units */}
            {parlamentar.comparacao && parlamentar.comparacao.length > 0 && (
              <Section
                title="Consumo Estimado"
                icon={<Fuel className="w-5 h-5 text-yellow-500" />}
                defaultOpen={true}
              >
                <ExpenseBreakdown comparacoes={parlamentar.comparacao} />
              </Section>
            )}

            {parlamentar.comparacao && parlamentar.comparacao.length > 0 && (
              <Section
                title="Gastos por Categoria"
                icon={<DollarSign className="w-5 h-5 text-green-500" />}
              >
                <div className="grid lg:grid-cols-2 gap-6">
                  <div>
                    <h3 className="font-medium mb-4">Comparação com Média da Câmara</h3>
                    <div className="space-y-4">
                      {parlamentar.comparacao.slice(0, 6).map((c, i) => (
                        <SimpleComparisonBar
                          key={i}
                          label={c.tipo}
                          value={c.valor_parlamentar}
                          comparison={c.media_camara}
                        />
                      ))}
                    </div>
                  </div>
                  <div>
                    <h3 className="font-medium mb-4">Detalhamento</h3>
                    <div className="space-y-2">
                      {parlamentar.comparacao.slice(0, 8).map((c, i) => (
                        <div key={i} className="flex justify-between p-2 bg-gray-50 rounded">
                          <span className="text-sm truncate max-w-[200px]" title={c.tipo}>{c.tipo}</span>
                          <div className="text-right">
                            <span className="font-medium">{formatCurrency(c.valor_parlamentar)}</span>
                            <span className={`ml-2 text-xs ${c.percentual_acima > 0 ? 'text-red-600' : 'text-green-600'}`}>
                              {c.percentual_acima > 0 ? '+' : ''}{c.percentual_acima}%
                            </span>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                </div>
              </Section>
            )}

            {parlamentar.top_fornecedores && parlamentar.top_fornecedores.length > 0 && (
              <Section
                title="Principais Fornecedores"
                icon={<Building2 className="w-5 h-5 text-orange-500" />}
              >
                <div className="overflow-x-auto">
                  <table className="w-full">
                    <thead className="bg-gray-50">
                      <tr>
                        <th className="text-left p-3">Fornecedor</th>
                        <th className="text-right p-3">Valor Total</th>
                        <th className="text-right p-3">Transações</th>
                        <th className="text-center p-3">Detalhes</th>
                      </tr>
                    </thead>
                    <tbody>
                      {parlamentar.top_fornecedores.map((f, i) => (
                        <tr key={i} className="border-b hover:bg-gray-50">
                          <td className="p-3">
                            <p className="font-medium">{f.nome}</p>
                            <p className="text-xs text-gray-500">CNPJ: {f.cnpj}</p>
                          </td>
                          <td className="p-3 text-right font-medium">{formatCurrency(f.valor)}</td>
                          <td className="p-3 text-right">{f.count}</td>
                          <td className="p-3 text-center">
                            <Link
                              href={`/empresa/${f.cnpj}`}
                              className="text-blue-600 hover:text-blue-800"
                            >
                              <ExternalLink className="w-4 h-4 inline" />
                            </Link>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </Section>
            )}
          </>
        )}

        {/* Emendas */}
        {activeTab === 'emendas' && (
          <Section
            title="Emendas Parlamentares"
            icon={<FileText className="w-5 h-5 text-blue-500" />}
            badge={
              <span className="bg-blue-100 text-blue-700 text-xs px-2 py-1 rounded-full ml-2">
                {emendas?.num_emendas || 0}
              </span>
            }
          >
            {emendas?.emendas && emendas.emendas.length > 0 ? (
              <>
                <div className="grid grid-cols-3 gap-4 mb-6">
                  <div className="bg-blue-50 p-4 rounded-lg text-center">
                    <p className="text-sm text-blue-600">Total Empenhado</p>
                    <p className="text-xl font-bold text-blue-700">{formatCurrencyCompact(emendas.total_empenhado)}</p>
                  </div>
                  <div className="bg-green-50 p-4 rounded-lg text-center">
                    <p className="text-sm text-green-600">Total Pago</p>
                    <p className="text-xl font-bold text-green-700">{formatCurrencyCompact(emendas.total_pago)}</p>
                  </div>
                  <div className="bg-orange-50 p-4 rounded-lg text-center">
                    <p className="text-sm text-orange-600">% Executado</p>
                    <p className="text-xl font-bold text-orange-700">
                      {emendas.total_empenhado > 0 ? ((emendas.total_pago / emendas.total_empenhado) * 100).toFixed(1) : 0}%
                    </p>
                  </div>
                </div>

                <div className="space-y-3 max-h-[500px] overflow-y-auto">
                  {emendas.emendas.map((e, i) => (
                    <div key={i} className="p-4 bg-gray-50 rounded-lg">
                      <div className="flex justify-between items-start">
                        <div>
                          <p className="font-medium">{e.codigo || e.tipo}</p>
                          <p className="text-sm text-gray-500">{e.funcao} - {e.localidade}</p>
                          <p className="text-xs text-gray-400">{e.ano}</p>
                        </div>
                        <div className="text-right">
                          <p className="font-bold text-blue-600">{formatCurrency(e.valor_empenhado || 0)}</p>
                          <p className="text-sm text-green-600">Pago: {formatCurrency(e.valor_pago || 0)}</p>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </>
            ) : (
              <p className="text-gray-500 text-center py-8">Nenhuma emenda encontrada</p>
            )}
          </Section>
        )}

        {/* Doações */}
        {activeTab === 'doacoes' && (
          <Section
            title="Doações de Campanha"
            icon={<Briefcase className="w-5 h-5 text-purple-500" />}
            badge={
              <span className="bg-purple-100 text-purple-700 text-xs px-2 py-1 rounded-full ml-2">
                {doacoes?.num_doadores || 0} doadores
              </span>
            }
          >
            {doacoes?.doadores && doacoes.doadores.length > 0 ? (
              <>
                <div className="bg-purple-50 p-4 rounded-lg mb-6 text-center">
                  <p className="text-sm text-purple-600">Total Recebido</p>
                  <p className="text-3xl font-bold text-purple-700">{formatCurrency(doacoes.total)}</p>
                </div>

                <div className="space-y-3 max-h-[500px] overflow-y-auto">
                  {doacoes.doadores.map((d, i) => (
                    <div
                      key={i}
                      className={`p-4 rounded-lg border ${
                        d.eh_fornecedor ? 'bg-red-50 border-red-200' : 'bg-gray-50 border-gray-200'
                      }`}
                    >
                      <div className="flex justify-between items-start">
                        <div>
                          <p className="font-medium">{d.nome || 'Nome não informado'}</p>
                          <p className="text-xs text-gray-500">{d.tipo}: {d.cpf_cnpj}</p>
                        </div>
                        <div className="text-right">
                          <p className="font-bold text-purple-600">{formatCurrency(d.valor)}</p>
                          {d.eh_fornecedor && (
                            <span className="inline-flex items-center text-xs text-red-600 bg-red-100 px-2 py-1 rounded mt-1">
                              <AlertTriangle className="w-3 h-3 mr-1" />
                              Também fornecedor ({formatCurrencyCompact(d.valor_como_fornecedor || 0)})
                            </span>
                          )}
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </>
            ) : (
              <p className="text-gray-500 text-center py-8">Nenhuma doação encontrada</p>
            )}
          </Section>
        )}

        {/* Gabinete */}
        {activeTab === 'gabinete' && (
          <>
            {gabinete && (
              <Section
                title="Gabinete Parlamentar"
                icon={<Users className="w-5 h-5 text-indigo-500" />}
                badge={
                  <span className="bg-indigo-100 text-indigo-700 text-xs px-2 py-1 rounded-full ml-2">
                    {gabinete.num_funcionarios} funcionários
                  </span>
                }
              >
                <div className="grid grid-cols-3 gap-4 mb-6">
                  <div className="bg-indigo-50 p-4 rounded-lg text-center">
                    <p className="text-sm text-indigo-600">Folha Mensal Est.</p>
                    <p className="text-xl font-bold text-indigo-700">{formatCurrency(gabinete.total_salarios_estimado)}</p>
                  </div>
                  <div className="bg-indigo-50 p-4 rounded-lg text-center">
                    <p className="text-sm text-indigo-600">Média Salarial</p>
                    <p className="text-xl font-bold text-indigo-700">{formatCurrency(gabinete.media_salario)}</p>
                  </div>
                  <div className="bg-indigo-50 p-4 rounded-lg text-center">
                    <p className="text-sm text-indigo-600">Folha Anual Est.</p>
                    <p className="text-xl font-bold text-indigo-700">{formatCurrency(gabinete.total_salarios_estimado * 13)}</p>
                  </div>
                </div>

                {gabinete.alertas && gabinete.alertas.length > 0 && (
                  <div className="mb-4 space-y-2">
                    {gabinete.alertas.map((a, i) => (
                      <div key={i} className="p-3 bg-yellow-50 border-l-4 border-yellow-400 rounded">
                        <p className="text-sm text-yellow-800">
                          <AlertTriangle className="w-4 h-4 inline mr-1" />
                          {a.descricao}
                        </p>
                      </div>
                    ))}
                  </div>
                )}

                {parlamentar.casos_nepotismo && parlamentar.casos_nepotismo.filter(c => c.confianca >= 0.7).length > 0 && (
                  <div className="mb-4">
                    <h3 className="font-medium text-red-600 mb-2">
                      <AlertTriangle className="w-4 h-4 inline mr-1" />
                      Possível Nepotismo
                    </h3>
                    <div className="space-y-2">
                      {parlamentar.casos_nepotismo.filter(c => c.confianca >= 0.7).map((c, i) => (
                        <div key={i} className="p-3 bg-red-50 border border-red-200 rounded-lg">
                          <div className="flex justify-between">
                            <div>
                              <p className="font-medium">{c.funcionario_nome}</p>
                              <p className="text-xs text-gray-500">Cargo: {c.funcionario_cargo}</p>
                            </div>
                            <span className="bg-red-600 text-white text-xs px-2 py-1 rounded-full h-fit">
                              {(c.confianca * 100).toFixed(0)}%
                            </span>
                          </div>
                          <p className="text-xs text-red-600 mt-1">
                            Sobrenomes: {c.sobrenomes_comuns?.join(', ')}
                          </p>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead className="bg-gray-50">
                      <tr>
                        <th className="text-left p-2">Nome</th>
                        <th className="text-left p-2">Cargo</th>
                        <th className="text-right p-2">Salário Est.</th>
                        <th className="text-right p-2">Tempo</th>
                      </tr>
                    </thead>
                    <tbody>
                      {gabinete.funcionarios.slice(0, 20).map((f, i) => (
                        <tr key={i} className="border-b">
                          <td className="p-2">{f.nome}</td>
                          <td className="p-2 text-xs">{f.cargo}</td>
                          <td className="p-2 text-right font-medium">
                            {f.salario_estimado ? formatCurrency(f.salario_estimado) : '-'}
                          </td>
                          <td className="p-2 text-right text-xs">
                            {f.tempo_cargo_anos ? `${f.tempo_cargo_anos} anos` : '-'}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </Section>
            )}
          </>
        )}
      </div>
    </div>
  )
}

'use client'

import { ResponsiveSankey, SankeyNodeDatum, SankeyLinkDatum } from '@nivo/sankey'
import type { SankeyData, SankeyNode, SankeyLink } from '@/lib/types'

interface MoneyFlowSankeyProps {
  data: SankeyData
  height?: number
}

const COLORS = {
  parlamentar: '#3b82f6',
  despesa: '#ef4444',
  fornecedor: '#22c55e',
  doacao: '#a855f7',
  emenda: '#f97316',
  municipio: '#06b6d4',
}

function formatCurrency(value: number): string {
  if (value >= 1e9) return `R$ ${(value / 1e9).toFixed(1)}B`
  if (value >= 1e6) return `R$ ${(value / 1e6).toFixed(1)}M`
  if (value >= 1e3) return `R$ ${(value / 1e3).toFixed(0)}k`
  return `R$ ${value.toFixed(0)}`
}

function formatCurrencyFull(value: number): string {
  return new Intl.NumberFormat('pt-BR', {
    style: 'currency',
    currency: 'BRL',
  }).format(value)
}

export function MoneyFlowSankey({ data, height = 400 }: MoneyFlowSankeyProps) {
  if (!data.nodes.length || !data.links.length) {
    return (
      <div className="flex items-center justify-center h-64 bg-gray-50 rounded-lg">
        <p className="text-gray-500">Sem dados de fluxo para exibir</p>
      </div>
    )
  }

  // Calculate total value for each node
  const nodeValues: Record<string, number> = {}
  data.links.forEach(link => {
    nodeValues[link.target] = (nodeValues[link.target] || 0) + link.value
    if (!nodeValues[link.source]) {
      nodeValues[link.source] = data.links
        .filter(l => l.source === link.source)
        .reduce((sum, l) => sum + l.value, 0)
    }
  })

  return (
    <div>
      {/* Legend */}
      <div className="flex flex-wrap gap-4 mb-3 text-xs">
        <div className="flex items-center gap-1.5">
          <div className="w-3 h-3 rounded" style={{ backgroundColor: COLORS.parlamentar }} />
          <span className="text-gray-600">Parlamentar (origem)</span>
        </div>
        <div className="flex items-center gap-1.5">
          <div className="w-3 h-3 rounded" style={{ backgroundColor: COLORS.despesa }} />
          <span className="text-gray-600">Categoria de Despesa</span>
        </div>
        <div className="flex items-center gap-1.5">
          <div className="w-3 h-3 rounded" style={{ backgroundColor: COLORS.fornecedor }} />
          <span className="text-gray-600">Fornecedor/Favorecido</span>
        </div>
        <div className="flex items-center gap-1.5">
          <div className="w-3 h-3 rounded" style={{ backgroundColor: COLORS.emenda }} />
          <span className="text-gray-600">Destino de Emenda</span>
        </div>
      </div>
      <p className="text-xs text-gray-400 mb-2">
        Fluxo: Parlamentar → Categoria → Fornecedor (CEAP) | Parlamentar → Localidade → Favorecido (Emendas)
      </p>
      <div style={{ height }}>
        <ResponsiveSankey
        data={data}
        margin={{ top: 20, right: 200, bottom: 20, left: 20 }}
        align="justify"
        colors={(node) => (node as { color?: string }).color || COLORS.parlamentar}
        nodeOpacity={1}
        nodeHoverOthersOpacity={0.35}
        nodeThickness={20}
        nodeSpacing={28}
        nodeBorderWidth={0}
        nodeBorderRadius={3}
        linkOpacity={0.5}
        linkHoverOthersOpacity={0.1}
        linkContract={3}
        enableLinkGradient={true}
        labelPosition="outside"
        labelOrientation="horizontal"
        labelPadding={16}
        labelTextColor={{ from: 'color', modifiers: [['darker', 1.2]] }}
        label={(node) => {
          const n = node as { id: string; label?: string }
          const value = nodeValues[n.id] || 0
          const label = n.label || n.id
          if (value > 0 && n.id !== 'parlamentar') {
            return `${label} (${formatCurrency(value)})`
          }
          return label
        }}
        nodeTooltip={({ node }) => {
          const value = nodeValues[node.id] || 0
          return (
            <div className="bg-white px-3 py-2 rounded-lg shadow-lg border text-sm">
              <strong className="block">{node.label || node.id}</strong>
              {value > 0 && (
                <span className="text-gray-600">{formatCurrencyFull(value)}</span>
              )}
            </div>
          )
        }}
        linkTooltip={({ link }) => (
          <div className="bg-white px-3 py-2 rounded-lg shadow-lg border text-sm">
            <div className="font-medium">{(link.source as SankeyNodeDatum<SankeyNode, SankeyLink>).label || link.source.id}</div>
            <div className="text-gray-400">↓</div>
            <div className="font-medium">{(link.target as SankeyNodeDatum<SankeyNode, SankeyLink>).label || link.target.id}</div>
            <div className="text-green-600 font-bold mt-1">{formatCurrencyFull(link.value)}</div>
          </div>
        )}
      />
      </div>
    </div>
  )
}

// Category labels for human-readable expense types
const CATEGORIA_LABELS: Record<string, { label: string; emoji: string }> = {
  "MANUTENÇÃO DE ESCRITÓRIO DE APOIO À ATIVIDADE PARLAMENTAR": { label: "Escritório", emoji: "🏢" },
  "COMBUSTÍVEIS E LUBRIFICANTES.": { label: "Combustível", emoji: "⛽" },
  "CONSULTORIAS, PESQUISAS E TRABALHOS TÉCNICOS.": { label: "Consultorias", emoji: "📊" },
  "DIVULGAÇÃO DA ATIVIDADE PARLAMENTAR.": { label: "Divulgação", emoji: "📢" },
  "PASSAGEM AÉREA - SIGEPA": { label: "Passagens", emoji: "✈️" },
  "PASSAGEM AÉREA - RPA": { label: "Passagens", emoji: "✈️" },
  "PASSAGEM AÉREA - REEMBOLSO": { label: "Reemb. Passagens", emoji: "✈️" },
  "TELEFONIA": { label: "Telefonia", emoji: "📱" },
  "SERVIÇOS POSTAIS": { label: "Correios", emoji: "📬" },
  "HOSPEDAGEM ,EXCETO DO PARLAMENTAR NO DISTRITO FEDERAL.": { label: "Hospedagem", emoji: "🏨" },
  "LOCAÇÃO OU FRETAMENTO DE VEÍCULOS AUTOMOTORES": { label: "Veículos", emoji: "🚗" },
  "LOCAÇÃO OU FRETAMENTO DE AERONAVES": { label: "Aeronaves", emoji: "🛩️" },
  "SERVIÇO DE TÁXI, PEDÁGIO E ESTACIONAMENTO": { label: "Táxi/Pedágios", emoji: "🚕" },
  "SERVIÇO DE SEGURANÇA PRESTADO POR EMPRESA ESPECIALIZADA.": { label: "Segurança", emoji: "🛡️" },
  "ALIMENTAÇÃO DO PARLAMENTAR": { label: "Alimentação", emoji: "🍽️" },
  "FORNECIMENTO DE ALIMENTAÇÃO DO PARLAMENTAR": { label: "Alimentação", emoji: "🍽️" },
  "ASSINATURA DE PUBLICAÇÕES": { label: "Assinaturas", emoji: "📰" },
  "PARTICIPAÇÃO EM CURSO, PALESTRA OU EVENTO SIMILAR": { label: "Eventos", emoji: "🎓" },
}

function getCategoriaLabel(tipo: string): string {
  const info = CATEGORIA_LABELS[tipo]
  if (info) return `${info.emoji} ${info.label}`

  // Fallback: simplify common terms
  const tipoUpper = tipo.toUpperCase()
  if (tipoUpper.includes("PASSAGEM") || tipoUpper.includes("AÉREA")) return "✈️ Passagens"
  if (tipoUpper.includes("COMBUSTÍVEL") || tipoUpper.includes("COMBUSTÍVEIS")) return "⛽ Combustível"
  if (tipoUpper.includes("HOSPEDAGEM") || tipoUpper.includes("HOTEL")) return "🏨 Hospedagem"
  if (tipoUpper.includes("VEÍCULO") || tipoUpper.includes("LOCAÇÃO")) return "🚗 Veículos"
  if (tipoUpper.includes("TELEFON")) return "📱 Telefonia"
  if (tipoUpper.includes("ESCRITÓRIO") || tipoUpper.includes("MANUTENÇÃO")) return "🏢 Escritório"
  if (tipoUpper.includes("DIVULGAÇÃO") || tipoUpper.includes("PUBLICIDADE")) return "📢 Divulgação"
  if (tipoUpper.includes("ALIMENTAÇÃO") || tipoUpper.includes("REFEIÇÃO")) return "🍽️ Alimentação"
  if (tipoUpper.includes("CONSULTORIA") || tipoUpper.includes("PESQUISA")) return "📊 Consultorias"
  if (tipoUpper.includes("SEGURANÇA")) return "🛡️ Segurança"

  // Last resort: truncate
  return "💰 " + (tipo.length > 15 ? tipo.slice(0, 15) + "..." : tipo)
}

/**
 * Build Sankey data with proper multi-level flow:
 *
 * DESPESAS (CEAP):
 *   Parlamentar → Tipo de Despesa → Fornecedor
 *
 * EMENDAS:
 *   Parlamentar → Localidade → (Favorecido se disponível)
 *
 * This separates tipos de despesa (categories) from fornecedores (suppliers)
 * at different levels, avoiding the mixing issue.
 */
export function buildParlamentarSankeyData(
  nome: string,
  despesas: { tipo: string; valor: number; fornecedor?: string; fornecedorNome?: string }[],
  fornecedores: { nome: string; cnpj?: string; valor: number; tipo?: string }[],
  emendas: { localidade: string; valor: number; codigo?: string; favorecido?: string }[]
): SankeyData {
  const nodes: SankeyData['nodes'] = []
  const links: SankeyData['links'] = []
  const nodeIds = new Set<string>()

  const addNode = (id: string, label: string, color: string) => {
    if (!nodeIds.has(id)) {
      nodeIds.add(id)
      nodes.push({ id, label, color })
    }
  }

  // Center node - Parlamentar
  addNode('parlamentar', nome, COLORS.parlamentar)

  // ============ DESPESAS FLOW: Parlamentar → Tipo → Fornecedor ============

  // Group despesas by tipo
  const despesasPorTipo: Record<string, { total: number }> = {}

  despesas.forEach(d => {
    const tipoLabel = getCategoriaLabel(d.tipo)
    if (!despesasPorTipo[tipoLabel]) {
      despesasPorTipo[tipoLabel] = { total: 0 }
    }
    despesasPorTipo[tipoLabel].total += d.valor
  })

  // Group fornecedores by tipo (if tipo is provided)
  const fornecedoresPorTipo: Record<string, Array<{ nome: string; valor: number }>> = {}

  fornecedores.forEach(f => {
    const tipoLabel = f.tipo ? getCategoriaLabel(f.tipo) : null

    if (tipoLabel) {
      if (!fornecedoresPorTipo[tipoLabel]) {
        fornecedoresPorTipo[tipoLabel] = []
      }
      fornecedoresPorTipo[tipoLabel].push({ nome: f.nome, valor: f.valor })
    }
  })

  // Sort tipos by value and take top 6
  const topTipos = Object.entries(despesasPorTipo)
    .sort((a, b) => b[1].total - a[1].total)
    .slice(0, 6)

  topTipos.forEach(([tipoLabel, data]) => {
    const tipoId = `tipo_${tipoLabel.replace(/[^a-zA-Z0-9]/g, '_').slice(0, 20)}`
    addNode(tipoId, tipoLabel, COLORS.despesa)
    links.push({ source: 'parlamentar', target: tipoId, value: data.total })

    // Add top fornecedores for this tipo (if we have tipo-linked data)
    const tipoFornecedores = fornecedoresPorTipo[tipoLabel] || []
    tipoFornecedores
      .sort((a, b) => b.valor - a.valor)
      .slice(0, 3) // Top 3 fornecedores per tipo
      .forEach(({ nome: fornNome, valor }) => {
        if (valor > 0) {
          const fornId = `forn_${tipoId}_${fornNome.replace(/[^a-zA-Z0-9]/g, '_').slice(0, 10)}`
          const shortName = fornNome.length > 18 ? fornNome.slice(0, 15) + "..." : fornNome
          addNode(fornId, `🏢 ${shortName}`, COLORS.fornecedor)
          links.push({ source: tipoId, target: fornId, value: valor })
        }
      })
  })

  // ============ EMENDAS FLOW: Parlamentar → Localidade → Favorecido ============

  // Group emendas by localidade
  const emendasPorLocal: Record<string, { total: number; favorecidos: Record<string, number> }> = {}

  emendas.filter(e => e.valor > 0).forEach(e => {
    const local = e.localidade || 'Localidade não especificada'

    if (!emendasPorLocal[local]) {
      emendasPorLocal[local] = { total: 0, favorecidos: {} }
    }

    emendasPorLocal[local].total += e.valor

    // Track favorecido for this emenda
    if (e.favorecido) {
      emendasPorLocal[local].favorecidos[e.favorecido] =
        (emendasPorLocal[local].favorecidos[e.favorecido] || 0) + e.valor
    }
  })

  // Sort localidades by value and take top 5
  const topLocais = Object.entries(emendasPorLocal)
    .sort((a, b) => b[1].total - a[1].total)
    .slice(0, 5)

  topLocais.forEach(([local, data]) => {
    const localId = `emenda_${local.replace(/[^a-zA-Z0-9]/g, '_').slice(0, 15)}`
    const shortLocal = local.length > 20 ? local.slice(0, 17) + "..." : local
    addNode(localId, `📍 ${shortLocal}`, COLORS.emenda)
    links.push({ source: 'parlamentar', target: localId, value: data.total })

    // Add top favorecidos for this emenda
    const topFavorecidos = Object.entries(data.favorecidos)
      .sort((a, b) => b[1] - a[1])
      .slice(0, 3) // Top 3 favorecidos per localidade

    topFavorecidos.forEach(([favNome, valor]) => {
      if (valor > 0) {
        const favId = `fav_${favNome.replace(/[^a-zA-Z0-9]/g, '_').slice(0, 15)}`
        const shortName = favNome.length > 20 ? favNome.slice(0, 17) + "..." : favNome
        addNode(favId, `👤 ${shortName}`, COLORS.municipio) // Using municipio color for favorecidos
        links.push({ source: localId, target: favId, value: valor })
      }
    })
  })

  return { nodes, links }
}

/**
 * Build Sankey data from detailed emenda documents (empenhos, pagamentos, favorecidos).
 * This creates a 4-level flow:
 *
 *   Parlamentar → Emenda → Tipo de Despesa → Favorecido
 */
export function buildEmendaSankeyData(
  parlamentar: string,
  emendaDocumentos: {
    codigo: string
    empenhos: { tipo: string; valor: number }[]
    pagamentos: { favorecido: string; favorecidoNome: string; valor: number }[]
    fluxo?: { de: string; para: string; valor: number; tipo: string }[]
  }[]
): SankeyData {
  const nodes: SankeyData['nodes'] = []
  const links: SankeyData['links'] = []
  const nodeIds = new Set<string>()

  const addNode = (id: string, label: string, color: string) => {
    if (!nodeIds.has(id)) {
      nodeIds.add(id)
      nodes.push({ id, label, color })
    }
  }

  // Source: Parlamentar
  addNode('parlamentar', parlamentar, COLORS.parlamentar)

  emendaDocumentos.forEach(emenda => {
    const emendaId = `emenda_${emenda.codigo}`
    const emendaLabel = `📋 Emenda ${emenda.codigo.slice(-6)}`
    addNode(emendaId, emendaLabel, COLORS.emenda)

    // Calculate total for emenda
    const totalEmenda = emenda.pagamentos.reduce((sum, p) => sum + p.valor, 0)
    if (totalEmenda > 0) {
      links.push({ source: 'parlamentar', target: emendaId, value: totalEmenda })
    }

    // Group by tipo de despesa
    const porTipo: Record<string, { total: number; favorecidos: Record<string, { nome: string; valor: number }> }> = {}

    emenda.empenhos.forEach(emp => {
      const tipo = getCategoriaLabel(emp.tipo || 'OUTROS')
      if (!porTipo[tipo]) {
        porTipo[tipo] = { total: 0, favorecidos: {} }
      }
      porTipo[tipo].total += emp.valor
    })

    // If we have fluxo data, use it
    if (emenda.fluxo && emenda.fluxo.length > 0) {
      emenda.fluxo
        .filter(f => f.tipo === 'PAGAMENTO' && f.valor > 0)
        .forEach(f => {
          const tipoMatch = f.de.match(/TIPO_DESPESA#(.+)/)
          const favMatch = f.para.match(/FAVORECIDO#(.+)/)

          if (tipoMatch && favMatch) {
            const tipo = getCategoriaLabel(tipoMatch[1])
            if (!porTipo[tipo]) {
              porTipo[tipo] = { total: 0, favorecidos: {} }
            }
            porTipo[tipo].favorecidos[favMatch[1]] = {
              nome: (f as any).nome_favorecido || favMatch[1],
              valor: f.valor
            }
          }
        })
    } else {
      // Use pagamentos directly
      emenda.pagamentos.forEach(pag => {
        const tipo = '💰 Pagamento Direto'
        if (!porTipo[tipo]) {
          porTipo[tipo] = { total: 0, favorecidos: {} }
        }
        porTipo[tipo].favorecidos[pag.favorecido] = {
          nome: pag.favorecidoNome,
          valor: pag.valor
        }
        porTipo[tipo].total += pag.valor
      })
    }

    // Add tipo nodes and links
    Object.entries(porTipo).forEach(([tipo, data]) => {
      if (data.total > 0) {
        const tipoId = `tipo_${emenda.codigo}_${tipo.replace(/[^a-zA-Z0-9]/g, '_').slice(0, 15)}`
        addNode(tipoId, tipo, COLORS.despesa)
        links.push({ source: emendaId, target: tipoId, value: data.total })

        // Add favorecido nodes
        Object.entries(data.favorecidos)
          .sort((a, b) => b[1].valor - a[1].valor)
          .slice(0, 5)
          .forEach(([cpf, { nome, valor }]) => {
            if (valor > 0) {
              const favId = `fav_${cpf.slice(-8)}`
              const shortName = nome.length > 20 ? nome.slice(0, 17) + "..." : nome
              addNode(favId, `👤 ${shortName}`, COLORS.fornecedor)
              links.push({ source: tipoId, target: favId, value: valor })
            }
          })
      }
    })
  })

  return { nodes, links }
}

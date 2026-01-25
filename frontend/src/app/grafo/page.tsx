'use client'

import { useState, useCallback, useRef, useEffect } from 'react'
import dynamic from 'next/dynamic'
import Link from 'next/link'
import { Search, ZoomIn, ZoomOut, Maximize2, User, Building2, DollarSign, AlertTriangle, X, ArrowLeft, Info } from 'lucide-react'
import { RiskBadge } from '@/components/ui/RiskBadge'
import { api } from '@/lib/api'
import type { GraphData, GraphNode, GraphEdge } from '@/lib/types'

// Dynamic import for ForceGraph (SSR issues)
const ForceGraph2D = dynamic(
  () => import('react-force-graph-2d'),
  { ssr: false }
)

interface GraphNodeDisplay {
  id: string
  label: string
  type: string
  color: string
  size: number
  data: Record<string, unknown>
}

interface GraphLinkDisplay {
  source: string
  target: string
  relationship: string
  color: string
  width: number
}

const NODE_COLORS: Record<string, string> = {
  PARLAMENTAR: '#3b82f6',
  EMPRESA: '#10b981',
  FORNECEDOR: '#f59e0b',
  DOADOR: '#8b5cf6',
  MUNICIPIO: '#ec4899',
  EMENDA: '#06b6d4',
  default: '#6b7280'
}

const RELATIONSHIP_COLORS: Record<string, string> = {
  CONTRATOU: '#ef4444',
  RECEBEU_DOACAO: '#8b5cf6',
  EMENDA_PARA: '#06b6d4',
  SOCIO_DE: '#f59e0b',
  default: '#9ca3af'
}

// Helper component to display node data
function NodeDataDetails({ data }: { data: Record<string, unknown> }) {
  if (!data || Object.keys(data).length === 0) return null

  const partido = data.partido as string | undefined
  const uf = data.uf as string | undefined
  const cnpj = data.cnpj as string | undefined
  const valor = data.valor as number | undefined
  const risk_score = data.risk_score as number | undefined
  const risk_level = data.risk_level as string | undefined

  return (
    <div className="space-y-1 text-sm mb-3">
      {partido && (
        <p className="text-gray-600">
          <span className="font-medium">Partido:</span> {partido}
        </p>
      )}
      {uf && (
        <p className="text-gray-600">
          <span className="font-medium">UF:</span> {uf}
        </p>
      )}
      {cnpj && (
        <p className="text-gray-600">
          <span className="font-medium">CNPJ:</span> {cnpj}
        </p>
      )}
      {valor !== undefined && (
        <p className="text-gray-600">
          <span className="font-medium">Valor:</span> {new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' }).format(valor)}
        </p>
      )}
      {risk_score !== undefined && (
        <div className="flex items-center gap-2">
          <span className="font-medium text-gray-600">Risco:</span>
          <RiskBadge
            level={risk_level as 'low' | 'medium' | 'high' | 'critical'}
            score={risk_score}
            showScore
          />
        </div>
      )}
    </div>
  )
}

export default function GrafoPage() {
  const [searchQuery, setSearchQuery] = useState('')
  const [graphData, setGraphData] = useState<{ nodes: GraphNodeDisplay[], links: GraphLinkDisplay[] } | null>(null)
  const [loading, setLoading] = useState(false)
  const [selectedNode, setSelectedNode] = useState<GraphNodeDisplay | null>(null)
  const [centerEntity, setCenterEntity] = useState<string>('')
  const [depth, setDepth] = useState(1)
  const graphRef = useRef<{ zoomToFit: (duration: number, padding: number) => void } | null>(null)

  const transformGraphData = (data: GraphData): { nodes: GraphNodeDisplay[], links: GraphLinkDisplay[] } => {
    const nodes: GraphNodeDisplay[] = data.nodes.map((node: GraphNode) => ({
      id: node.id,
      label: node.label || node.id,
      type: node.type,
      color: NODE_COLORS[node.type] || NODE_COLORS.default,
      size: node.id === data.center ? 20 : (node.type === 'PARLAMENTAR' ? 15 : 10),
      data: node.data || {}
    }))

    const links: GraphLinkDisplay[] = data.edges.map((edge: GraphEdge) => ({
      source: edge.source,
      target: edge.target,
      relationship: edge.relationship,
      color: RELATIONSHIP_COLORS[edge.relationship] || RELATIONSHIP_COLORS.default,
      width: edge.relationship === 'CONTRATOU' ? 2 : 1
    }))

    return { nodes, links }
  }

  const loadGraph = useCallback(async (entity: string, graphDepth: number = 1) => {
    if (!entity.trim()) return

    setLoading(true)
    try {
      const data = await api.getGraph(entity, graphDepth)
      const transformed = transformGraphData(data)
      setGraphData(transformed)
      setCenterEntity(entity)

      // Auto-fit after loading
      setTimeout(() => {
        if (graphRef.current) {
          graphRef.current.zoomToFit(400, 50)
        }
      }, 100)
    } catch (error) {
      console.error('Error loading graph:', error)
      setGraphData({ nodes: [], links: [] })
    } finally {
      setLoading(false)
    }
  }, [])

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault()
    if (searchQuery.trim()) {
      loadGraph(searchQuery, depth)
    }
  }

  const handleNodeClick = useCallback((node: GraphNodeDisplay) => {
    setSelectedNode(node)
  }, [])

  const handleNodeDoubleClick = useCallback((node: GraphNodeDisplay) => {
    loadGraph(node.id, depth)
  }, [loadGraph, depth])

  const zoomIn = () => {
    if (graphRef.current) {
      // @ts-expect-error - zoom method exists
      graphRef.current.zoom(1.5, 400)
    }
  }

  const zoomOut = () => {
    if (graphRef.current) {
      // @ts-expect-error - zoom method exists
      graphRef.current.zoom(0.67, 400)
    }
  }

  const fitGraph = () => {
    if (graphRef.current) {
      graphRef.current.zoomToFit(400, 50)
    }
  }

  const getNodeIcon = (type: string) => {
    switch (type) {
      case 'PARLAMENTAR':
        return <User className="w-4 h-4" />
      case 'EMPRESA':
      case 'FORNECEDOR':
        return <Building2 className="w-4 h-4" />
      case 'DOADOR':
        return <DollarSign className="w-4 h-4" />
      default:
        return null
    }
  }

  const getNodeLink = (node: GraphNodeDisplay) => {
    const data = node.data as Record<string, string | undefined>
    switch (node.type) {
      case 'PARLAMENTAR':
        return `/parlamentar/${node.id.replace('PARLAMENTAR_', '')}`
      case 'EMPRESA':
      case 'FORNECEDOR':
        return `/empresa/${data?.cnpj || node.id.replace('EMPRESA_', '').replace('FORNECEDOR_', '')}`
      default:
        return null
    }
  }

  // Draw node with custom rendering
  const nodeCanvasObject = useCallback((node: GraphNodeDisplay & { x?: number; y?: number }, ctx: CanvasRenderingContext2D, globalScale: number) => {
    const label = node.label
    const fontSize = 12 / globalScale
    const nodeSize = node.size / globalScale

    // Draw node circle
    ctx.beginPath()
    ctx.arc(node.x || 0, node.y || 0, nodeSize, 0, 2 * Math.PI)
    ctx.fillStyle = node.color
    ctx.fill()

    // Add border for selected node
    if (selectedNode?.id === node.id) {
      ctx.strokeStyle = '#1f2937'
      ctx.lineWidth = 3 / globalScale
      ctx.stroke()
    }

    // Draw label if zoomed in enough
    if (globalScale > 0.5) {
      ctx.font = `${fontSize}px Sans-Serif`
      ctx.textAlign = 'center'
      ctx.textBaseline = 'top'
      ctx.fillStyle = '#374151'

      // Truncate label if too long
      const maxLength = 20
      const displayLabel = label.length > maxLength ? label.slice(0, maxLength) + '...' : label
      ctx.fillText(displayLabel, node.x || 0, (node.y || 0) + nodeSize + 2)
    }
  }, [selectedNode])

  return (
    <div className="h-screen flex flex-col">
      {/* Header */}
      <div className="bg-white border-b px-4 py-3">
        <div className="max-w-7xl mx-auto flex items-center justify-between">
          <div className="flex items-center gap-4">
            <Link href="/" className="text-gray-500 hover:text-gray-700">
              <ArrowLeft className="w-5 h-5" />
            </Link>
            <h1 className="text-xl font-semibold text-gray-900">
              Mapa de Conexões
            </h1>
          </div>

          {/* Search Form */}
          <form onSubmit={handleSearch} className="flex items-center gap-2">
            <div className="relative">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Nome do parlamentar ou empresa..."
                className="w-80 pl-9 pr-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500 text-sm"
              />
            </div>
            <select
              value={depth}
              onChange={(e) => setDepth(Number(e.target.value))}
              className="px-3 py-2 border border-gray-300 rounded-lg text-sm"
            >
              <option value={1}>1 nível</option>
              <option value={2}>2 níveis</option>
              <option value={3}>3 níveis</option>
            </select>
            <button
              type="submit"
              disabled={loading}
              className="px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50 text-sm font-medium"
            >
              {loading ? 'Carregando...' : 'Buscar'}
            </button>
          </form>

          {/* Zoom Controls */}
          <div className="flex items-center gap-1">
            <button
              onClick={zoomIn}
              className="p-2 text-gray-600 hover:bg-gray-100 rounded"
              title="Zoom in"
            >
              <ZoomIn className="w-5 h-5" />
            </button>
            <button
              onClick={zoomOut}
              className="p-2 text-gray-600 hover:bg-gray-100 rounded"
              title="Zoom out"
            >
              <ZoomOut className="w-5 h-5" />
            </button>
            <button
              onClick={fitGraph}
              className="p-2 text-gray-600 hover:bg-gray-100 rounded"
              title="Fit graph"
            >
              <Maximize2 className="w-5 h-5" />
            </button>
          </div>
        </div>
      </div>

      {/* Main Content */}
      <div className="flex-1 relative bg-gray-50">
        {loading && (
          <div className="absolute inset-0 flex items-center justify-center bg-white/80 z-10">
            <div className="text-center">
              <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-primary-600 mx-auto mb-4"></div>
              <p className="text-gray-600">Carregando conexões...</p>
            </div>
          </div>
        )}

        {!graphData ? (
          <div className="absolute inset-0 flex items-center justify-center">
            <div className="text-center max-w-md">
              <Info className="w-12 h-12 text-gray-300 mx-auto mb-4" />
              <h2 className="text-xl font-semibold text-gray-700 mb-2">
                Visualize Conexões
              </h2>
              <p className="text-gray-500 mb-4">
                Digite o nome de um parlamentar ou empresa para visualizar suas conexões com fornecedores, doadores e outras entidades.
              </p>
              <p className="text-sm text-gray-400">
                Dica: Clique duplo em um nó para expandir suas conexões.
              </p>
            </div>
          </div>
        ) : graphData.nodes.length === 0 ? (
          <div className="absolute inset-0 flex items-center justify-center">
            <div className="text-center">
              <AlertTriangle className="w-12 h-12 text-gray-300 mx-auto mb-4" />
              <p className="text-gray-500">
                Nenhuma conexão encontrada para &quot;{centerEntity}&quot;
              </p>
            </div>
          </div>
        ) : (
          <ForceGraph2D
            ref={graphRef as React.MutableRefObject<never>}
            graphData={graphData}
            nodeId="id"
            nodeLabel="label"
            nodeColor="color"
            nodeRelSize={6}
            nodeCanvasObject={nodeCanvasObject as never}
            nodePointerAreaPaint={(node, color, ctx) => {
              const n = node as GraphNodeDisplay & { x?: number; y?: number }
              ctx.fillStyle = color
              ctx.beginPath()
              ctx.arc(n.x || 0, n.y || 0, n.size || 10, 0, 2 * Math.PI)
              ctx.fill()
            }}
            linkColor="color"
            linkWidth="width"
            linkDirectionalArrowLength={6}
            linkDirectionalArrowRelPos={1}
            linkLabel="relationship"
            onNodeClick={handleNodeClick as never}
            onNodeRightClick={handleNodeDoubleClick as never}
            cooldownTicks={100}
            d3VelocityDecay={0.3}
          />
        )}

        {/* Legend */}
        <div className="absolute bottom-4 left-4 bg-white rounded-lg shadow-lg p-4 text-sm">
          <h4 className="font-medium text-gray-700 mb-2">Legenda</h4>
          <div className="space-y-1">
            {Object.entries(NODE_COLORS).filter(([k]) => k !== 'default').map(([type, color]) => (
              <div key={type} className="flex items-center gap-2">
                <div className="w-3 h-3 rounded-full" style={{ backgroundColor: color }} />
                <span className="text-gray-600">{type}</span>
              </div>
            ))}
          </div>
          <hr className="my-2" />
          <p className="text-xs text-gray-400">
            Clique duplo para expandir
          </p>
        </div>

        {/* Selected Node Details */}
        {selectedNode && (
          <div className="absolute top-4 right-4 bg-white rounded-lg shadow-lg p-4 w-80">
            <div className="flex items-center justify-between mb-3">
              <div className="flex items-center gap-2">
                <div
                  className="w-4 h-4 rounded-full"
                  style={{ backgroundColor: selectedNode.color }}
                />
                <span className="text-sm font-medium text-gray-500">
                  {selectedNode.type}
                </span>
              </div>
              <button
                onClick={() => setSelectedNode(null)}
                className="text-gray-400 hover:text-gray-600"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <h3 className="font-semibold text-gray-900 mb-2">
              {selectedNode.label}
            </h3>

            <NodeDataDetails data={selectedNode.data} />

            <div className="flex gap-2">
              {getNodeLink(selectedNode) && (
                <Link
                  href={getNodeLink(selectedNode) || '#'}
                  className="flex-1 px-3 py-2 bg-primary-600 text-white rounded text-sm font-medium text-center hover:bg-primary-700"
                >
                  Ver Detalhes
                </Link>
              )}
              <button
                onClick={() => loadGraph(selectedNode.id, depth)}
                className="px-3 py-2 border border-gray-300 rounded text-sm font-medium hover:bg-gray-50"
              >
                Expandir
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}

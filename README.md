# Tatu - Sistema de Análise de Gastos Parlamentares

Sistema inteligente para análise de gastos parlamentares, emendas, doações de campanha e detecção de padrões suspeitos através de dados públicos do governo brasileiro.

---

## Visão Geral

O Tatu é uma plataforma de transparência e fiscalização que:
- **Coleta e integra** dados públicos de múltiplas fontes (Câmara, Senado, TSE, Portal da Transparência, CGU)
- **Analisa automaticamente** despesas parlamentares, emendas orçamentárias e doações de campanha
- **Detecta anomalias** através de algoritmos de análise estatística e machine learning
- **Mapeia conexões** construindo grafos de relacionamentos entre parlamentares, empresas e beneficiários
- **Identifica padrões suspeitos** como superfaturamento, nepotismo, conflitos de interesse e concentração de recursos
- **Disponibiliza visualizações** interativas através de um dashboard web moderno e intuitivo

### Por que "Tatu"?

O tatu é um animal brasileiro conhecido por cavar e desenterrar coisas escondidas sob a terra. Assim como o tatu, este sistema "escava" dados públicos para trazer à superfície informações ocultas e padrões suspeitos no uso de recursos públicos. O nome representa a missão de transparência e fiscalização cidadã.

---

## Arquitetura do Projeto

```
tatu/
├── scripts/          # Scripts Python para coleta, processamento e análise
├── frontend/         # Interface web Next.js/React
├── data/             # Dados coletados e processados
├── etl/              # Módulos ETL para deploy em nuvem (AWS Lambda)
│   └── layers/common/python/tatu/  # Biblioteca Python compartilhada
├── api/              # Handlers da API (para deploy em nuvem)
└── infra/            # Infraestrutura como código (AWS CDK)
```

---

## Scripts (`/scripts`)

### Scripts Principais (use estes)

| Script | Descrição | Uso |
|--------|-----------|-----|
| `dashboard_v2.py` | **API principal** - Servidor HTTP que expõe todos os dados e análises via REST. Inicia na porta 8080. | `python dashboard_v2.py --port 8080` |
| `ingest_simple.py` | **Coleta de dados básicos** - Baixa dados de deputados, senadores, despesas e emendas das APIs oficiais. | `python ingest_simple.py` |
| `ingest_tse.py` | **Coleta doações TSE** - Baixa doações de campanha do TSE (eleições 2022). | `python ingest_tse.py` |
| `ingest_funcionarios.py` | **Coleta funcionários** - Baixa dados dos secretários parlamentares (gabinetes). | `python ingest_funcionarios.py` |
| `ingest_sancoes.py` | **Coleta sanções CGU** - Baixa CEIS, CNEP, CEPIM (empresas punidas). | `python ingest_sancoes.py` |

### Scripts de Análise

| Script | Descrição | Dependências |
|--------|-----------|--------------|
| `price_analysis.py` | Análise de superfaturamento comparando preços com médias de mercado. Identifica parlamentares com gastos acima da média. | Requer dados de despesas |
| `analyze_funcionarios.py` | Detecta possíveis casos de nepotismo no gabinete baseado em sobrenomes. | Requer dados de funcionários |
| `geographic_analysis.py` | Analisa padrões geográficos de gastos (passagens aéreas vs distância de Brasília). | Requer dados de despesas |
| `network_analysis.py` | Constrói grafos de conexões entre parlamentares, fornecedores e doadores. | Requer todos os dados |
| `cross_reference.py` | Cruza fornecedores com doadores de campanha (conflito de interesses). | Requer despesas + doações |
| `analyze_suspicious.py` | Identifica os casos mais suspeitos combinando todas as análises. | Requer todas as análises |

### Scripts de Enriquecimento (Portal da Transparência)

| Script | Descrição | Uso |
|--------|-----------|-----|
| `fetch_transparencia.py` | Baixa dados detalhados de emendas do Tesouro Transparente (CKAN) e Portal da Transparência. | `python fetch_transparencia.py` |
| `scrape_emenda_docs.py` | Extrai documentos detalhados de uma emenda específica (empenhos, pagamentos, favorecidos). | `python scrape_emenda_docs.py <codigo_emenda>` |

### Scripts Auxiliares

| Script | Descrição |
|--------|-----------|
| `explainability_module.py` | Módulo de funções auxiliares para explicabilidade (consulta CNPJ, comparações por UF, análise de salários). |
| `social_analysis.py` | **[PAUSADO]** Módulo para análise de redes sociais (aguardando acesso a dados reais). |

### Scripts Legados (podem ser removidos)

| Script | Motivo |
|--------|--------|
| `web_dashboard.py` | Substituído por `dashboard_v2.py` |
| `local_api.py` | Substituído por `dashboard_v2.py` |
| `run_local.py` | Funcionalidade incorporada em outros scripts |
| `process_simple.py` | Processamento agora feito diretamente no dashboard |

---

## Frontend (`/frontend`)

Interface web construída com Next.js 14, React e TypeScript.

### Estrutura

```
frontend/
├── src/
│   ├── app/                    # Páginas (App Router)
│   │   ├── page.tsx            # Dashboard principal
│   │   ├── parlamentar/[id]/   # Detalhe do parlamentar
│   │   ├── empresa/[cnpj]/     # Detalhe da empresa
│   │   └── ranking/            # Rankings de risco
│   ├── components/
│   │   ├── charts/             # Visualizações
│   │   │   ├── MoneyFlowSankey.tsx    # Diagrama de fluxo de dinheiro
│   │   │   ├── RiskGauge.tsx          # Gauge de score de risco
│   │   │   ├── RiskDistribution.tsx   # Histograma de distribuição
│   │   │   ├── ComparisonChart.tsx    # Comparação com médias
│   │   │   └── ExpenseBreakdown.tsx   # Detalhamento de gastos
│   │   └── ui/                 # Componentes de interface
│   │       ├── Header.tsx
│   │       ├── SearchBar.tsx
│   │       ├── RiskBadge.tsx
│   │       └── StatsCard.tsx
│   └── lib/
│       ├── api.ts              # Cliente da API
│       └── types.ts            # Definições de tipos TypeScript
├── package.json
└── next.config.js
```

### Como Executar

```bash
cd frontend
npm install
npm run dev     # Desenvolvimento (porta 3000)
npm run build   # Build de produção
```

---

## Dados (`/data`)

### Estrutura de Diretórios

```
data/
├── raw/                    # Dados brutos das APIs
│   ├── camara/
│   │   ├── deputados/      # Lista de deputados
│   │   ├── despesas/       # Gastos da cota parlamentar
│   │   └── funcionarios/   # Secretários parlamentares
│   ├── senado/
│   │   └── senadores/      # Lista de senadores
│   ├── transparencia/
│   │   └── emendas/        # Emendas parlamentares
│   ├── tse/
│   │   └── doacoes/        # Doações de campanha 2022
│   ├── cgu/
│   │   └── sancoes/        # CEIS, CNEP, CEPIM
│   └── ibge/
│       ├── estados/        # Lista de estados
│       └── municipios/     # Lista de municípios
├── processed/              # Dados normalizados
├── curated/                # Análises e estatísticas
├── graph/                  # Dados do grafo de conexões
└── cache/                  # Cache de consultas (CNPJ)
```

### Fontes de Dados

| Fonte | API | Descrição |
|-------|-----|-----------|
| Câmara dos Deputados | `dadosabertos.camara.leg.br` | Deputados, despesas (CEAP), funcionários |
| Senado Federal | `legis.senado.leg.br` | Senadores |
| Portal da Transparência | `portaldatransparencia.gov.br` | Emendas parlamentares |
| TSE | Arquivos públicos | Doações de campanha |
| CGU | API de sanções | Empresas punidas |
| IBGE | `servicodados.ibge.gov.br` | Municípios e estados |

---

## API REST (`dashboard_v2.py`)

### Endpoints Principais

#### Estatísticas
- `GET /api/stats` - Resumo geral (totais de despesas, emendas, doações)
- `GET /api/stats/distribuicao-risco` - Distribuição de parlamentares por faixa de risco

#### Rankings
- `GET /api/ranking` - Top parlamentares e empresas suspeitos
- `GET /api/ranking/parlamentares?partido=PT&uf=SP&limit=50` - Ranking com filtros
- `GET /api/ranking/empresas?limit=50` - Ranking de fornecedores por valor

#### Parlamentares
- `GET /api/parlamentares/{id}/analise` - Análise completa do parlamentar
- `GET /api/parlamentares/{id}/emendas` - Emendas do parlamentar
- `GET /api/parlamentares/{id}/doacoes` - Doadores de campanha
- `GET /api/parlamentares/{id}/comparacao-uf` - Comparação com média do estado
- `GET /api/parlamentares/{id}/gabinete` - Funcionários do gabinete
- `GET /api/parlamentares/{id}/grafo` - Conexões no grafo

#### Empresas
- `GET /api/empresas/{cnpj}` - Dados da empresa
- `GET /api/empresas/{cnpj}/grafo` - Conexões da empresa

#### Emendas (detalhadas)
- `GET /api/emendas/{codigo}/detalhe` - Detalhes da emenda (documentos, favorecidos)
- `GET /api/emendas/suspeitos` - Beneficiários suspeitos de emendas
- `GET /api/emendas/fluxo?autor=NOME` - Fluxo de dinheiro para Sankey

#### Busca
- `GET /api/search?q=termo&limit=20` - Busca em parlamentares e empresas

---

## Fluxo de Execução Típico

### 1. Coleta Inicial de Dados
```bash
# Executar em ordem:
python scripts/ingest_simple.py       # Deputados, senadores, despesas
python scripts/ingest_tse.py          # Doações de campanha
python scripts/ingest_funcionarios.py # Gabinetes
python scripts/ingest_sancoes.py      # Empresas punidas
```

### 2. Análises
```bash
python scripts/price_analysis.py       # Superfaturamento
python scripts/analyze_funcionarios.py # Nepotismo
python scripts/network_analysis.py     # Grafo de conexões
python scripts/cross_reference.py      # Cruzamento fornecedor/doador
```

### 3. Iniciar Dashboard
```bash
python scripts/dashboard_v2.py --port 8080
```

### 4. Iniciar Frontend
```bash
cd frontend
npm run dev
```

Acesse: http://localhost:3000

---

## Tipos de Análises

### 1. Superfaturamento
Compara gastos de cada parlamentar com a média da Câmara por tipo de despesa.
- **Método**: Z-score e percentual acima da média
- **Saída**: Score de 0-100, lista de tipos com maior desvio

### 2. Nepotismo
Detecta funcionários com sobrenomes iguais ao do parlamentar.
- **Método**: Comparação de sobrenomes + análise de frequência
- **Saída**: Lista de casos com grau de confiança

### 3. Conflito de Interesses
Identifica fornecedores que também são doadores de campanha.
- **Método**: Cruzamento de CNPJ/CPF
- **Saída**: Lista de entidades com dupla relação

### 4. Análise Geográfica
Normaliza gastos com passagens aéreas pela distância de Brasília.
- **Método**: Ajuste por distância do estado
- **Saída**: Desvios ajustados geograficamente

### 5. Análise de Rede
Constrói grafo de conexões entre entidades.
- **Nós**: Parlamentares, empresas, municípios
- **Arestas**: Pagamentos, doações, emendas

---

## Configuração

### Variáveis de Ambiente

```bash
# Frontend (next.config.js)
NEXT_PUBLIC_API_URL=http://localhost:8080/api

# API do Portal da Transparência (opcional)
TRANSPARENCIA_API_KEY=sua_chave_aqui
```

### Obter Chave da API do Portal da Transparência
1. Acesse: http://portaldatransparencia.gov.br/api-de-dados/cadastrar-email
2. Cadastre seu email
3. Receba a chave por email
4. Use nas requisições: `headers={'chave-api-dados': 'SUA_CHAVE'}`

---

## Tecnologias

- **Backend**: Python 3.10+, HTTP server nativo
- **Frontend**: Next.js 14, React 18, TypeScript, Tailwind CSS
- **Visualizações**: Nivo (Sankey, Bar charts), Framer Motion
- **Infra (opcional)**: AWS CDK, Lambda, S3, DynamoDB

---

## Próximos Passos

1. [ ] Registrar chave da API do Portal da Transparência
2. [ ] Baixar dados detalhados de emendas (documentos, favorecidos)
3. [ ] Integrar análise de redes sociais (quando disponível)
4. [ ] Adicionar mais fontes de dados (TCU, MPF)

---

## Licença

Este projeto utiliza dados públicos do governo brasileiro disponibilizados sob a Lei de Acesso à Informação (LAI - Lei 12.527/2011).

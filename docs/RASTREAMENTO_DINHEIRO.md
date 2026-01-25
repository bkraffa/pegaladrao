# Rastreamento do Fluxo do Dinheiro das Emendas Parlamentares

## 📋 Visão Geral

Este sistema rastreia o **fluxo completo do dinheiro** desde a emenda parlamentar até os beneficiários finais, detectando padrões suspeitos de corrupção, superfaturamento e retorno de investimento político.

## 🔍 Como Funciona

### Cadeia Completa de Rastreamento

```
┌─────────────────┐
│  Parlamentar    │
│  (Autor)        │
└────────┬────────┘
         │ Direciona Emenda
         ↓
┌─────────────────┐
│  Município /    │
│  Fundo Municipal│  ← FASE 1: Dados das Emendas ✅
└────────┬────────┘
         │ Realiza Licitação/Contratação
         ↓
┌─────────────────┐
│  Empresa        │
│  Fornecedora    │  ← FASE 2: Despesas dos Municípios 🚧
└────────┬────────┘
         │ Pertence a
         ↓
┌─────────────────┐
│  Sócios /       │
│  Beneficiários  │  ← FASE 3: Dados da Receita Federal 📋
└────────┬────────┘
         │ Fazem doações para
         ↓
┌─────────────────┐
│  Parlamentar    │  ← FASE 4: Cruzamento com TSE 📋
│  (Fecha o Ciclo)│
└─────────────────┘
```

## 📊 Dados Coletados

### FASE 1: Emendas → Municípios ✅ (IMPLEMENTADO)

**Fonte:** Portal da Transparência - Detalhes de Emendas

**Script:** `scrape_emendas.py` + `scrape_batch.py`

**Dados extraídos de cada emenda:**
- Código da emenda (ex: `202443590001`)
- Autor (parlamentar)
- Tipo de emenda
- Localidade beneficiada
- Programa/Ação orçamentária
- **Valores financeiros:**
  - Empenhado
  - Liquidado
  - Pago
  - Restos a pagar
- **Documentos relacionados:** Lista completa de transferências com:
  - Data
  - Fase (Empenho/Liquidação/Pagamento)
  - Número do documento
  - **CNPJ + Nome do Favorecido** (município/fundo)
  - Valor transferido

**Exemplo de dados extraídos:**
```json
{
  "codigo_emenda": "202443590001",
  "info_basica": {
    "Valor da Emenda Empenhado": "R$ 10.467.897,00",
    "Valor da Emenda Pago": "R$ 8.467.897,00"
  },
  "documentos": [
    {
      "Data": "16/04/2024",
      "Fase": "Empenho",
      "Favorecido": "11.513.052/0001-88 - FUNDO MUNICIPAL DE SAUDE",
      "Valor (R$)": "1.000.000,00"
    }
  ]
}
```

**Localização dos dados:**
- Local: `data/raw/transparencia/emendas_detalhes/emenda_*.json`
- S3: `s3://tatu-data-*/scraped/emendas/json/`

**Status atual:**
- 🟢 Scraper rodando na EC2
- Processando ~12.000 emendas
- Tempo estimado: 8-12 horas

---

### FASE 2: Municípios → Fornecedores 🚧 (EM DESENVOLVIMENTO)

**Fonte:** Portal da Transparência - Despesas por Favorecido

**Script:** `scrape_despesas_favorecido.py` ✅ (criado)

**Objetivo:** Para cada município que recebeu dinheiro de emendas, buscar **para quem ele pagou**.

**URL:** `https://portaldatransparencia.gov.br/despesas/favorecido?favorecido={CNPJ}`

**Dados a coletar:**
- **Fornecedor contratado** (CNPJ + Nome)
- Valor pago
- Data do pagamento
- Tipo de contratação (licitação, dispensa, inexigibilidade)
- Descrição da despesa
- Número do documento (Nota de Empenho)

**Como executar:**
```bash
# Extrair CNPJs das emendas e fazer scrape dos top 10 municípios
python scripts/scrape_despesas_favorecido.py --from-emendas

# Ou CNPJ específico
python scripts/scrape_despesas_favorecido.py 11.513.052/0001-88
```

**Padrões suspeitos detectáveis:**
- ✅ **Concentração:** 1 fornecedor recebe >70% do valor
- ⏳ Licitações sempre com o mesmo vencedor
- ⏳ Dispensa/inexigibilidade acima de limites legais
- ⏳ Valores fracionados para evitar licitação

---

### FASE 3: Fornecedores → Sócios 📋 (PLANEJADO)

**Fonte:** Receita Federal / Brasil API

**Script:** `enriquecer_fornecedores.py` (a criar)

**API:** `https://brasilapi.com.br/api/cnpj/v1/{cnpj}`

**Dados a extrair:**
- Razão social e nome fantasia
- **Data de abertura** (detectar empresas recém-criadas)
- Capital social
- **Sócios (CPF/Nome)** ← Chave para cruzar com doações
- Atividade principal (CNAE)
- Endereço completo (detectar endereços residenciais)
- Situação cadastral

**Análises automáticas:**
- 🚨 Empresa criada <6 meses antes da contratação
- 🚨 Capital social muito baixo (<R$ 10.000)
- 🚨 Endereço residencial
- 🚨 Mesmo endereço de múltiplas empresas (laranjas)
- 🚨 Sócio em comum entre várias empresas contratadas

**Cruzamento com sanções (dados já disponíveis):**
- CEIS: Empresas Inidôneas e Suspensas
- CNEP: Empresas Punidas
- CEPIM: Entidades Impedidas

Dados em: `data/raw/cgu/sancoes/`

---

### FASE 4: Sócios → Doações Políticas 📋 (PLANEJADO)

**Fonte:** TSE - Doações Eleitorais

**Dados disponíveis em:** `data/raw/tse/doacoes/doacoes_2022.json`

**Script:** `cruzar_doacoes.py` (a criar)

**Cruzamento a fazer:**
1. Extrair CPF dos sócios das empresas fornecedoras
2. Buscar se esses CPFs fizeram doações eleitorais
3. Verificar se doaram para o parlamentar autor da emenda
4. Calcular **timeline** suspeita:
   ```
   2022: Sócio X doa R$ 50.000 → Parlamentar A
   2024: Parlamentar A direciona emenda de R$ 1M → Município Y
   2024: Município Y contrata Empresa Z (sócio: X) por R$ 800.000

   ⚠️ ALERTA CRÍTICO: Possível retorno de investimento!
   ```

**Métricas de suspeita:**
- Doação → Emenda → Contratação no mesmo ciclo eleitoral
- Valor da contratação >> valor da doação (ROI político)
- Múltiplas empresas do mesmo sócio recebendo da mesma emenda

---

## 🚨 Sistema de Alertas

### Níveis de Severidade

#### 🔴 CRÍTICO (Score: 90-100)
**Risco extremo de irregularidade**

1. **Retorno de Investimento Comprovado**
   - Sócio de fornecedor doou para o parlamentar autor
   - Timeline suspeita (<12 meses entre doação e contratação)
   - Valor do contrato >10x valor da doação

2. **Empresa Laranja + Contratação Direta**
   - CNPJ criado <3 meses antes da contratação
   - Dispensa/inexigibilidade indevida
   - Valor alto (>R$ 100.000)

3. **Superfaturamento Evidente**
   - Preço >50% acima da média de mercado
   - Comparado com tabelas oficiais (SINAPI/SICRO)

#### 🟠 ALTO (Score: 70-89)
**Padrão suspeito, merece investigação**

1. **Concentração Extrema**
   - 1 único fornecedor recebe >70% do valor total
   - Múltiplas contratações da mesma empresa

2. **Empresa sem Estrutura**
   - Capital social <R$ 10.000
   - Endereço residencial
   - Sem funcionários registrados

3. **Rede de Empresas**
   - Mesmo sócio em 3+ empresas contratadas pela mesma emenda
   - Empresas com mesmo endereço

#### 🟡 MÉDIO (Score: 50-69)
**Requer atenção**

1. **Dispensa/Inexigibilidade Frequente**
   - >50% das contratações sem licitação
   - Valores fracionados para evitar processo licitatório

2. **Histórico de Sanções**
   - Empresa consta em CEIS/CNEP/CEPIM
   - Sócio tem outras empresas sancionadas

3. **Licitação Deserta**
   - Sempre apenas 1 participante
   - Editais muito específicos (direcionados)

---

## 🛠️ Scripts Disponíveis

### 1. Scraping de Emendas (Rodando)
```bash
# Scrape de todas as emendas (EC2)
python scripts/scrape_batch.py --all

# Top 10 parlamentares
python scripts/scrape_batch.py --top 10

# Parlamentar específico
python scripts/scrape_batch.py --parlamentar "NOME" --max 50
```

### 2. Scraping de Despesas dos Municípios
```bash
# Extrai CNPJs das emendas e processa top 10
python scripts/scrape_despesas_favorecido.py --from-emendas

# CNPJ específico
python scripts/scrape_despesas_favorecido.py 11.513.052/0001-88 "Nome do Município"
```

### 3. Análise de Padrões Suspeitos
```bash
# Executa todas as análises
python scripts/analise_seguir_dinheiro.py

# Gera relatório em: data/curated/alertas_rastreamento.json
```

**Análises implementadas:**
- ✅ Concentração de fornecedores
- ⏳ Empresas laranja (requer enriquecimento RF)
- ⏳ Retorno de investimento político (requer dados TSE)

---

## 📈 Exemplo de Caso Real

### Emenda 202443590001 - R$ 10,4 milhões

**Autor:** [Parlamentar X]

**Fluxo do dinheiro:**
```
Emenda (R$ 10.467.897)
│
├─→ Fundo Municipal A (R$ 1.000.000)
│   └─→ Empresa ABC Ltda (R$ 800.000) ← 80% concentração! 🟠
│       └─→ Sócio: João Silva (CPF xxx)
│           └─→ Doou R$ 50.000 para Parlamentar X em 2022 🔴
│
├─→ Fundo Municipal B (R$ 1.000.000)
│   └─→ Empresa XYZ SA (R$ 950.000) ← 95% concentração! 🔴
│       └─→ Empresa criada em 01/2024 🔴
│           └─→ Contrato em 03/2024 (2 meses depois!)
│
└─→ Fundo Municipal C (R$ 500.000)
    └─→ Diversos fornecedores ✅ (distribuído)
```

**Alertas gerados:**
- 🔴 CRÍTICO: Possível retorno de investimento (Município A)
- 🔴 CRÍTICO: Empresa laranja + concentração (Município B)
- 🟢 Normal: Distribuição adequada (Município C)

---

## 📊 Estrutura de Dados

### Formato JSON dos Alertas
```json
{
  "tipo": "retorno_investimento",
  "severidade": "CRÍTICA",
  "score": 95,
  "emenda": "202443590001",
  "parlamentar": "NOME DO PARLAMENTAR",
  "municipio": {
    "cnpj": "11.513.052/0001-88",
    "nome": "Fundo Municipal de Saúde"
  },
  "fornecedor": {
    "cnpj": "12.345.678/0001-99",
    "razao_social": "Empresa ABC Ltda"
  },
  "socio_doador": {
    "nome": "João Silva",
    "cpf": "xxx.xxx.xxx-xx",
    "doacao": {
      "valor": 50000,
      "data": "2022-08-15",
      "candidato": "NOME DO PARLAMENTAR"
    }
  },
  "contrato": {
    "valor": 800000,
    "data": "2024-04-16",
    "tipo": "Dispensa de Licitação"
  },
  "timeline_dias": 610,
  "roi_politico": 16.0,
  "evidencias": [
    "Sócio doou para parlamentar autor",
    "Contrato dentro do mesmo ciclo eleitoral",
    "ROI de 16x (R$ 800k / R$ 50k)",
    "Contratação por dispensa (suspeito para esse valor)"
  ]
}
```

---

## 🎯 Próximos Passos

### Curto Prazo (Esta Semana)
1. ✅ Completar scraping de todas as emendas (em andamento)
2. [ ] Testar script de despesas com 10 municípios
3. [ ] Implementar análise de concentração de fornecedores
4. [ ] Gerar primeiro relatório de alertas

### Médio Prazo (Próximas 2 Semanas)
1. [ ] Scraping completo de despesas dos municípios
2. [ ] Enriquecimento com dados da Receita Federal
3. [ ] Implementar detecção de empresas laranja
4. [ ] Verificação de sanções (CEIS/CNEP)

### Longo Prazo (Próximo Mês)
1. [ ] Cruzamento completo com doações do TSE
2. [ ] Análise de retorno de investimento político
3. [ ] Geração de rede de conexões (grafo)
4. [ ] Dashboard interativo para visualização

---

## 💡 Como Contribuir

### Melhorias Necessárias

**Detecção de Padrões:**
- [ ] Algoritmo de detecção de superfaturamento
- [ ] Comparação de preços com tabelas SINAPI/SICRO
- [ ] Análise de séries temporais (padrões ao longo do tempo)

**Enriquecimento de Dados:**
- [ ] Scraping de portais de transparência municipais
- [ ] Integração com TCE (Tribunais de Contas)
- [ ] Busca automatizada de notícias relacionadas

**Visualização:**
- [ ] Dashboard interativo (Plotly/D3.js)
- [ ] Mapa de calor geográfico
- [ ] Grafo de rede de relacionamentos
- [ ] Timeline interativa

---

## 🔒 Considerações Éticas e Legais

### Dados Públicos
Todos os dados utilizados são **públicos** e disponibilizados pelos próprios órgãos governamentais:
- Portal da Transparência
- TSE (Doações Eleitorais)
- Receita Federal (CNPJs)
- CGU (Sanções)

### Disclaimer Importante
> **⚠️ A presença de um alerta NÃO significa comprovação de irregularidade.**
>
> Os alertas indicam **padrões que merecem atenção** das autoridades competentes
> (MPF, TCU, CGU, Polícia Federal). Investigações aprofundadas são necessárias
> para confirmar ou descartar suspeitas.

### Privacidade
- CPFs são tratados de forma agregada/anonimizada em visualizações públicas
- Endereços residenciais completos não são exibidos
- Foco em **padrões** e não em pessoas específicas

---

## 📚 Referências

### Metodologia
- **Serenata de Amor:** Pioneiro em análise automatizada de gastos públicos
- **Brasil.IO:** Transparência de dados governamentais
- **OCCRP:** Metodologias de jornalismo investigativo de dados

### Fontes de Dados
- Portal da Transparência: https://portaldatransparencia.gov.br
- TSE Dados Abertos: https://dadosabertos.tse.jus.br
- Brasil API: https://brasilapi.com.br
- CGU Sanções: https://portaldatransparencia.gov.br/sancoes

### Papers e Estudos
- Análise de redes de corrupção em contratos públicos
- Detecção de superfaturamento via machine learning
- Padrões de retorno de investimento em doações políticas

---

**Última atualização:** 2026-01-25
**Versão:** 1.0-beta
**Status do Scraper:** 🟢 Ativo (EC2 i-0db3850aada5a9313)

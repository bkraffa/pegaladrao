# PegaLadrão - Follow the Money das Emendas Parlamentares

Sistema de rastreamento e análise de emendas parlamentares brasileiras para identificar indícios de fraude e corrupção.

## Visão Geral

O PegaLadrão é uma plataforma open source que:
- Coleta dados públicos de emendas parlamentares, empresas e doações de campanha
- Constrói um grafo de relacionamentos entre parlamentares, empresas e pessoas
- Aplica algoritmos de detecção de anomalias para identificar padrões suspeitos
- Disponibiliza um frontend público para consulta por eleitores

## Fontes de Dados

- **Portal da Transparência**: Emendas, pagamentos, contratos
- **Receita Federal (CNPJ)**: Empresas, sócios, CNAEs
- **TSE**: Candidatos, doações de campanha
- **Câmara e Senado**: Parlamentares, votações
- **IBGE**: Dados de municípios

## Stack Tecnológica

- **Backend/ETL**: Python
- **Infraestrutura**: AWS CDK (TypeScript)
- **Banco de Dados**: DynamoDB (grafo via adjacency list)
- **Data Lake**: S3 + Athena
- **Frontend**: Next.js + TypeScript + Tailwind CSS

## Estrutura do Projeto

```
pegaladrao/
├── infra/           # AWS CDK (TypeScript)
├── etl/             # Lambdas Python (ingestores, processadores, analisadores)
├── api/             # API Lambda (Python)
├── frontend/        # Next.js (TypeScript)
├── notebooks/       # Jupyter para exploração
├── scripts/         # Utilitários
├── tests/           # Testes
└── docs/            # Documentação
```

## Começando

### Pré-requisitos

- Node.js 18+
- Python 3.11+
- AWS CLI configurado
- Poetry (gerenciador de deps Python)

### Instalação

```bash
# Clonar o repositório
git clone https://github.com/seu-usuario/pegaladrao.git
cd pegaladrao

# Instalar dependências Python
poetry install

# Instalar dependências do CDK
cd infra && npm install

# Instalar dependências do frontend
cd ../frontend && npm install
```

### Deploy

```bash
# Deploy da infraestrutura
cd infra && cdk deploy --all

# Build e deploy do frontend
cd ../frontend && npm run build
```

## Documentação

- [Arquitetura](docs/architecture.md)
- [Fontes de Dados](docs/data-sources.md)
- [Metodologia](docs/methodology.md)
- [Contribuindo](docs/contributing.md)

## Licença

MIT License - veja [LICENSE](LICENSE) para detalhes.

## Contribuindo

Contribuições são bem-vindas! Por favor, leia o [guia de contribuição](docs/contributing.md) antes de enviar PRs.

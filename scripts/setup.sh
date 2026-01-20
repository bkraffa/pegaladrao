#!/bin/bash
# Setup script for PegaLadrão local development

set -e

echo "=== PegaLadrão Setup ==="

# Check Python version
PYTHON_VERSION=$(python3 --version 2>&1 | cut -d' ' -f2 | cut -d'.' -f1,2)
echo "Python version: $PYTHON_VERSION"

if [[ "$PYTHON_VERSION" != "3.11" && "$PYTHON_VERSION" != "3.12" ]]; then
    echo "Warning: Python 3.11+ recommended. Found: $PYTHON_VERSION"
fi

# Check if poetry is installed
if ! command -v poetry &> /dev/null; then
    echo "Poetry not found. Installing..."
    curl -sSL https://install.python-poetry.org | python3 -
fi

# Create data directories
echo "Creating data directories..."
mkdir -p data/{raw/{transparencia,camara,senado,tse,ibge,receita},processed,curated,graph}
mkdir -p data/raw/transparencia/{emendas,pagamentos}
mkdir -p data/raw/camara/deputados
mkdir -p data/raw/senado/senadores
mkdir -p data/raw/tse/{candidatos,doacoes}
mkdir -p data/raw/ibge/{municipios,estados}
mkdir -p data/raw/receita/{estabelecimentos,socios,cnaes,municipios}

# Install Python dependencies
echo "Installing Python dependencies..."
cd "$(dirname "$0")/.."
poetry install

# Create .env file if not exists
if [ ! -f .env ]; then
    echo "Creating .env file..."
    cat > .env << 'EOF'
# PegaLadrão Environment Configuration

# Portal da Transparência API Key (get from: https://api.portaldatransparencia.gov.br/)
TRANSPARENCIA_API_KEY=

# Log level
LOG_LEVEL=INFO

# Local data directory (optional, defaults to ./data)
# PEGALADRAO_DATA_DIR=/path/to/data
EOF
    echo ".env file created. Please add your TRANSPARENCIA_API_KEY."
fi

echo ""
echo "=== Setup Complete ==="
echo ""
echo "Next steps:"
echo "1. Edit .env and add your TRANSPARENCIA_API_KEY (optional, for emendas data)"
echo "2. Run: poetry run python scripts/run_local.py --help"
echo "3. Start with: poetry run python scripts/run_local.py ingest --sources camara,ibge"

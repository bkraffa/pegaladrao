#!/usr/bin/env python3
"""
Download and process bulk despesas (expenses) data from Portal da Transparência.

This script downloads:
- Empenhos (commitments)
- Liquidações (settlements)
- Pagamentos (payments)
- Favorecidos Finais (final beneficiaries)

And links them to Emendas Parlamentares to build a complete money flow.

Data source: https://portaldatransparencia.gov.br/download-de-dados/despesas

Usage:
    python ingest_despesas.py --ano 2024 --mes 12
    python ingest_despesas.py --anos 2023,2024
"""

import argparse
import csv
import gzip
import json
import os
import re
import sys
import zipfile
from collections import defaultdict
from datetime import datetime
from io import BytesIO, StringIO
from pathlib import Path
from typing import Dict, List, Optional, Tuple

try:
    import requests
except ImportError:
    os.system(f"{sys.executable} -m pip install requests")
    import requests

# Configuration
SCRIPT_DIR = Path(__file__).parent
PROJECT_DIR = SCRIPT_DIR.parent
DATA_DIR = PROJECT_DIR / "data"
RAW_DIR = DATA_DIR / "raw" / "transparencia"
DESPESAS_DIR = RAW_DIR / "despesas"
DESPESAS_DIR.mkdir(parents=True, exist_ok=True)

# Portal da Transparência download base URL
DOWNLOAD_BASE = "https://portaldatransparencia.gov.br/download-de-dados"

# Session
SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36",
    "Accept": "*/*",
})


def log(msg: str):
    """Print timestamped log message."""
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] {msg}")


def download_despesas_file(ano: int, mes: int, tipo: str) -> Optional[Path]:
    """
    Download a despesas file for a specific month.

    Tipos: Empenho, ItemEmpenho, Liquidacao, Pagamento,
           Pagamento_FavorecidosFinais, Pagamento_EmpenhosImpactados
    """
    # Try to find the file - the date part varies
    url = f"{DOWNLOAD_BASE}/despesas"
    params = {"ano": ano, "mes": mes}

    output_file = DESPESAS_DIR / f"{ano}{mes:02d}_Despesas_{tipo}.csv"

    if output_file.exists():
        log(f"File exists: {output_file.name}")
        return output_file

    log(f"Downloading {tipo} for {ano}/{mes:02d}...")

    # The portal returns a ZIP file when you request download
    # The actual URL pattern is different - let's try fetching the ZIP
    try:
        # First, try the direct download endpoint
        download_url = f"{DOWNLOAD_BASE}/despesas/download?ano={ano}&mes={mes}"
        response = SESSION.get(download_url, timeout=120, stream=True)

        if response.status_code == 200:
            # Check if it's a ZIP file
            content_type = response.headers.get('content-type', '')

            if 'zip' in content_type or response.content[:4] == b'PK\x03\x04':
                # It's a ZIP file
                zip_path = DESPESAS_DIR / f"{ano}{mes:02d}_despesas.zip"
                with open(zip_path, 'wb') as f:
                    for chunk in response.iter_content(chunk_size=8192):
                        f.write(chunk)

                log(f"Downloaded ZIP: {zip_path.name}")

                # Extract the specific file we need
                with zipfile.ZipFile(zip_path, 'r') as zf:
                    for name in zf.namelist():
                        if tipo in name and name.endswith('.csv'):
                            zf.extract(name, DESPESAS_DIR)
                            extracted = DESPESAS_DIR / name
                            if extracted.exists():
                                extracted.rename(output_file)
                                log(f"Extracted: {output_file.name}")
                                return output_file

                return None
            else:
                log(f"Unexpected content type: {content_type}")
                return None
        else:
            log(f"Download failed: {response.status_code}")
            return None

    except Exception as e:
        log(f"Error downloading {tipo}: {e}")
        return None


def parse_currency(value: str) -> float:
    """Parse Brazilian currency format."""
    if not value:
        return 0.0
    # Remove R$, spaces, handle thousands/decimals
    value = re.sub(r'[R$\s]', '', str(value))
    value = value.replace('.', '').replace(',', '.')
    try:
        return float(value)
    except:
        return 0.0


def load_csv_file(filepath: Path, encoding: str = 'latin-1') -> List[Dict]:
    """Load CSV file with proper encoding."""
    if not filepath.exists():
        return []

    log(f"Loading {filepath.name}...")
    rows = []

    try:
        with open(filepath, 'r', encoding=encoding, errors='replace') as f:
            # Try to detect delimiter
            sample = f.read(4096)
            f.seek(0)

            delimiter = ';' if ';' in sample else ','

            reader = csv.DictReader(f, delimiter=delimiter)
            for row in reader:
                rows.append(row)

    except Exception as e:
        log(f"Error loading {filepath.name}: {e}")

    log(f"Loaded {len(rows)} rows from {filepath.name}")
    return rows


def extract_emenda_codigo(row: Dict) -> Optional[str]:
    """Extract emenda code from a despesa row if it's related to emendas."""
    # Check various fields that might indicate emenda
    fields_to_check = [
        'codigoEmenda',
        'codigo_emenda',
        'emenda',
        'codigoAcaoOrcamentaria',
        'codigo_acao',
        'observacao',
    ]

    for field in fields_to_check:
        value = row.get(field, '')
        if value:
            # Look for emenda pattern (year + number)
            match = re.search(r'(\d{4}\d{8,})', str(value))
            if match:
                return match.group(1)

    # Check if ação orçamentária indicates emenda (código começa com certos padrões)
    acao = row.get('codigoAcaoOrcamentaria', row.get('codigo_acao', ''))
    # Emendas typically have specific action codes

    return None


def link_despesas_to_emendas(
    empenhos: List[Dict],
    liquidacoes: List[Dict],
    pagamentos: List[Dict],
    favorecidos: List[Dict],
    emendas: List[Dict]
) -> Dict:
    """
    Link despesas documents to emendas parlamentares.

    Returns structure:
    {
        'emenda_codigo': {
            'empenhos': [...],
            'liquidacoes': [...],
            'pagamentos': [...],
            'favorecidos': [...],
            'fluxo_dinheiro': [...],
        }
    }
    """
    # Build index of emendas by code
    emendas_by_codigo = {}
    for e in emendas:
        codigo = e.get('codigoEmenda', e.get('codigo_emenda', ''))
        if codigo:
            emendas_by_codigo[codigo] = e

    # Build index of empenhos by número
    empenhos_by_num = {}
    for emp in empenhos:
        num = emp.get('numeroEmpenho', emp.get('numero_empenho', ''))
        if num:
            empenhos_by_num[num] = emp

    # Group by emenda
    result = defaultdict(lambda: {
        'empenhos': [],
        'liquidacoes': [],
        'pagamentos': [],
        'favorecidos': [],
        'fluxo_dinheiro': [],
    })

    # Process empenhos
    for emp in empenhos:
        emenda_codigo = extract_emenda_codigo(emp)
        if emenda_codigo and emenda_codigo in emendas_by_codigo:
            result[emenda_codigo]['empenhos'].append(emp)

    # Process liquidações - link via empenho
    for liq in liquidacoes:
        num_emp = liq.get('numeroEmpenho', liq.get('numero_empenho', ''))
        if num_emp and num_emp in empenhos_by_num:
            emp = empenhos_by_num[num_emp]
            emenda_codigo = extract_emenda_codigo(emp)
            if emenda_codigo:
                result[emenda_codigo]['liquidacoes'].append(liq)

    # Process pagamentos - link via empenho
    for pag in pagamentos:
        num_emp = pag.get('numeroEmpenho', pag.get('numero_empenho', ''))
        if num_emp and num_emp in empenhos_by_num:
            emp = empenhos_by_num[num_emp]
            emenda_codigo = extract_emenda_codigo(emp)
            if emenda_codigo:
                result[emenda_codigo]['pagamentos'].append(pag)

                # Extract favorecido
                fav_cpf = pag.get('cpfCnpjCredor', pag.get('cpf_cnpj_credor', ''))
                fav_nome = pag.get('nomeCredor', pag.get('nome_credor', ''))
                valor = parse_currency(pag.get('valor', pag.get('valorPago', 0)))

                if fav_cpf:
                    result[emenda_codigo]['favorecidos'].append({
                        'cpf_cnpj': re.sub(r'\D', '', fav_cpf),
                        'nome': fav_nome,
                        'valor': valor,
                        'data': pag.get('dataPagamento', pag.get('data_pagamento', '')),
                        'tipo_documento': 'PAGAMENTO',
                        'numero_documento': pag.get('numeroPagamento', pag.get('numero_pagamento', '')),
                    })

    # Process favorecidos finais
    for fav in favorecidos:
        # Try to link via empenho or pagamento
        num_pag = fav.get('numeroPagamento', fav.get('numero_pagamento', ''))
        # Additional processing would go here

    # Build money flow for each emenda
    for emenda_codigo, data in result.items():
        emenda_info = emendas_by_codigo.get(emenda_codigo, {})
        autor = emenda_info.get('nomeAutor', emenda_info.get('autor', ''))

        data['fluxo_dinheiro'] = build_money_flow(
            emenda_codigo,
            autor,
            data['empenhos'],
            data['liquidacoes'],
            data['pagamentos'],
            data['favorecidos']
        )

    return dict(result)


def build_money_flow(
    emenda_codigo: str,
    autor: str,
    empenhos: List[Dict],
    liquidacoes: List[Dict],
    pagamentos: List[Dict],
    favorecidos: List[Dict]
) -> List[Dict]:
    """
    Build detailed money flow graph.

    Flow structure:
    PARLAMENTAR -> EMENDA -> [tipo_despesa] -> FAVORECIDO

    This separates the flow by tipo de despesa to avoid mixing them with fornecedores.
    """
    flows = []

    # Calculate total values
    total_empenhado = sum(parse_currency(e.get('valor', e.get('valorEmpenho', 0))) for e in empenhos)
    total_liquidado = sum(parse_currency(l.get('valor', l.get('valorLiquidado', 0))) for l in liquidacoes)
    total_pago = sum(parse_currency(p.get('valor', p.get('valorPago', 0))) for p in pagamentos)

    # Flow 1: Parlamentar -> Emenda (autoria)
    if autor:
        flows.append({
            'de': f"PARLAMENTAR#{autor}",
            'para': f"EMENDA#{emenda_codigo}",
            'valor': total_empenhado,
            'tipo': 'AUTORIA',
            'etapa': 'autoria',
        })

    # Group empenhos by tipo/natureza de despesa
    por_tipo = defaultdict(lambda: {'empenhos': [], 'pagamentos': [], 'valor': 0})

    for emp in empenhos:
        tipo = emp.get('naturezaDespesa', emp.get('natureza_despesa', ''))
        tipo_nome = emp.get('nomeTipoDespesa', emp.get('descricaoNaturezaDespesa', tipo))
        if not tipo_nome:
            tipo_nome = 'OUTROS'

        por_tipo[tipo_nome]['empenhos'].append(emp)
        por_tipo[tipo_nome]['valor'] += parse_currency(emp.get('valor', emp.get('valorEmpenho', 0)))

    # Flow 2: Emenda -> Tipo de Despesa
    for tipo_nome, dados in por_tipo.items():
        if dados['valor'] > 0:
            flows.append({
                'de': f"EMENDA#{emenda_codigo}",
                'para': f"TIPO_DESPESA#{tipo_nome}",
                'valor': dados['valor'],
                'tipo': 'EMPENHO',
                'etapa': 'classificacao',
                'num_empenhos': len(dados['empenhos']),
            })

    # Flow 3: Tipo de Despesa -> Favorecido (pagamentos)
    # Group favorecidos by tipo de despesa
    fav_por_tipo = defaultdict(lambda: defaultdict(lambda: {'valor': 0, 'nome': '', 'pagamentos': []}))

    for pag in pagamentos:
        # Find which empenho this payment is linked to
        num_emp = pag.get('numeroEmpenho', pag.get('numero_empenho', ''))

        # Get tipo from the empenho
        tipo_nome = 'OUTROS'
        for emp in empenhos:
            if emp.get('numeroEmpenho', emp.get('numero_empenho', '')) == num_emp:
                tipo_nome = emp.get('nomeTipoDespesa', emp.get('descricaoNaturezaDespesa',
                            emp.get('naturezaDespesa', 'OUTROS')))
                break

        # Get favorecido info
        fav_cpf = re.sub(r'\D', '', pag.get('cpfCnpjCredor', pag.get('cpf_cnpj_credor', '')))
        fav_nome = pag.get('nomeCredor', pag.get('nome_credor', ''))
        valor = parse_currency(pag.get('valor', pag.get('valorPago', 0)))

        if fav_cpf and valor > 0:
            fav_por_tipo[tipo_nome][fav_cpf]['valor'] += valor
            fav_por_tipo[tipo_nome][fav_cpf]['nome'] = fav_nome
            fav_por_tipo[tipo_nome][fav_cpf]['pagamentos'].append({
                'numero': pag.get('numeroPagamento', ''),
                'data': pag.get('dataPagamento', ''),
                'valor': valor,
            })

    # Create flows from tipo to favorecido
    for tipo_nome, favorecidos_tipo in fav_por_tipo.items():
        for cpf_cnpj, dados in favorecidos_tipo.items():
            if dados['valor'] > 0:
                flows.append({
                    'de': f"TIPO_DESPESA#{tipo_nome}",
                    'para': f"FAVORECIDO#{cpf_cnpj}",
                    'valor': dados['valor'],
                    'tipo': 'PAGAMENTO',
                    'etapa': 'execucao',
                    'nome_favorecido': dados['nome'],
                    'num_pagamentos': len(dados['pagamentos']),
                })

    return flows


def save_linked_data(linked_data: Dict, output_path: Path):
    """Save linked data to JSON."""
    log(f"Saving linked data to {output_path.name}")

    # Convert to serializable format
    output = {
        'data_processamento': datetime.now().isoformat(),
        'total_emendas': len(linked_data),
        'emendas': {}
    }

    for codigo, data in linked_data.items():
        output['emendas'][codigo] = {
            'num_empenhos': len(data['empenhos']),
            'num_liquidacoes': len(data['liquidacoes']),
            'num_pagamentos': len(data['pagamentos']),
            'num_favorecidos': len(data['favorecidos']),
            'num_fluxos': len(data['fluxo_dinheiro']),
            'favorecidos': data['favorecidos'][:50],  # Limit for file size
            'fluxo_dinheiro': data['fluxo_dinheiro'],
        }

    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    log(f"Saved {len(linked_data)} emendas with detailed documents")


def load_emendas() -> List[Dict]:
    """Load existing emendas data."""
    emendas_dir = RAW_DIR / "emendas"
    emendas = []

    if emendas_dir.exists():
        for f in sorted(emendas_dir.glob("*.json")):
            try:
                with open(f, 'r', encoding='utf-8') as fp:
                    data = json.load(fp)
                    if isinstance(data, list):
                        emendas.extend(data)
                    elif isinstance(data, dict):
                        emendas.append(data)
            except:
                pass

    log(f"Loaded {len(emendas)} emendas")
    return emendas


def process_alternative_api_approach():
    """
    Alternative approach: use the API to get documents for specific emendas.

    This requires an API key from:
    http://portaldatransparencia.gov.br/api-de-dados/cadastrar-email
    """
    log("Alternative approach: API-based extraction")
    log("To use the API, you need to:")
    log("1. Register at http://portaldatransparencia.gov.br/api-de-dados/cadastrar-email")
    log("2. Get your API key via email")
    log("3. Run: python ingest_despesas.py --api-key YOUR_KEY")
    log("")
    log("Available API endpoints:")
    log("  - /api-de-dados/emendas?codigoEmenda=XXXX")
    log("  - /api-de-dados/despesas/por-emenda?codigoEmenda=XXXX")
    log("  - /api-de-dados/despesas/empenhos?codigoEmenda=XXXX")


def main():
    parser = argparse.ArgumentParser(description='Download and process despesas data')
    parser.add_argument('--ano', type=int, help='Year to download')
    parser.add_argument('--mes', type=int, help='Month to download')
    parser.add_argument('--anos', help='Comma-separated years (e.g., 2023,2024)')
    parser.add_argument('--api-key', help='API key for Portal da Transparência')
    parser.add_argument('--emenda', help='Process specific emenda code')
    args = parser.parse_args()

    if args.api_key:
        # API-based approach
        log(f"Using API key: {args.api_key[:10]}...")
        SESSION.headers['chave-api-dados'] = args.api_key

        if args.emenda:
            # Fetch specific emenda documents via API
            log(f"Fetching documents for emenda {args.emenda}")

            endpoints = [
                f"emendas?codigoEmenda={args.emenda}",
                f"despesas/por-emenda?codigoEmenda={args.emenda}",
            ]

            for endpoint in endpoints:
                url = f"https://api.portaldatransparencia.gov.br/api-de-dados/{endpoint}"
                try:
                    response = SESSION.get(url, timeout=60)
                    if response.status_code == 200:
                        data = response.json()
                        log(f"Got {len(data) if isinstance(data, list) else 1} records from {endpoint}")

                        # Save
                        output_file = DESPESAS_DIR / f"emenda_{args.emenda}_{endpoint.replace('/', '_')}.json"
                        with open(output_file, 'w', encoding='utf-8') as f:
                            json.dump(data, f, ensure_ascii=False, indent=2)
                        log(f"Saved to {output_file.name}")
                    else:
                        log(f"API error {response.status_code}: {response.text[:200]}")
                except Exception as e:
                    log(f"Error: {e}")
        else:
            log("Use --emenda CODIGO to fetch specific emenda documents")

    else:
        # Bulk download approach
        log("Bulk download approach")
        log("Note: This downloads large files. For specific emendas, use --api-key")

        years = []
        if args.anos:
            years = [int(y.strip()) for y in args.anos.split(',')]
        elif args.ano:
            years = [args.ano]
        else:
            years = [2024]  # Default to current year

        months = [args.mes] if args.mes else list(range(1, 13))

        for year in years:
            for month in months:
                log(f"\nProcessing {year}/{month:02d}")

                # Download files
                tipos = ['Empenho', 'Liquidacao', 'Pagamento', 'Pagamento_FavorecidosFinais']
                files = {}

                for tipo in tipos:
                    filepath = download_despesas_file(year, month, tipo)
                    if filepath:
                        files[tipo] = filepath

                if files:
                    # Load and process
                    empenhos = load_csv_file(files.get('Empenho', Path()))
                    liquidacoes = load_csv_file(files.get('Liquidacao', Path()))
                    pagamentos = load_csv_file(files.get('Pagamento', Path()))
                    favorecidos = load_csv_file(files.get('Pagamento_FavorecidosFinais', Path()))

                    # Load emendas
                    emendas = load_emendas()

                    if emendas:
                        # Link despesas to emendas
                        linked = link_despesas_to_emendas(
                            empenhos, liquidacoes, pagamentos, favorecidos, emendas
                        )

                        # Save
                        output_path = DATA_DIR / "curated" / f"emendas_documentos_{year}{month:02d}.json"
                        output_path.parent.mkdir(parents=True, exist_ok=True)
                        save_linked_data(linked, output_path)
                else:
                    log(f"No files downloaded for {year}/{month:02d}")
                    process_alternative_api_approach()

    log("\nDone!")


if __name__ == "__main__":
    main()

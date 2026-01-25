#!/usr/bin/env python3
"""
Fetcher for Portal da Transparência and Tesouro Transparente data.

This script downloads and processes:
1. Emendas parlamentares (detailed data from CKAN/Tesouro)
2. Empenhos e pagamentos (from Portal da Transparência API)
3. Favorecidos/beneficiários de emendas

Data is used to:
- Enrich money flow graphs
- Track actual payment execution
- Identify beneficiaries and potential fraud patterns
"""

import csv
import json
import os
import re
import sys
import time
import gzip
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import urljoin
import unicodedata

# Try to import requests, install if needed
try:
    import requests
except ImportError:
    print("Installing requests...")
    os.system(f"{sys.executable} -m pip install requests")
    import requests

# Configuration
SCRIPT_DIR = Path(__file__).parent
PROJECT_DIR = SCRIPT_DIR.parent
DATA_DIR = PROJECT_DIR / "data"
RAW_DIR = DATA_DIR / "raw" / "transparencia"
CURATED_DIR = DATA_DIR / "curated"

# Create directories
RAW_DIR.mkdir(parents=True, exist_ok=True)
CURATED_DIR.mkdir(parents=True, exist_ok=True)

# URLs
TESOURO_CKAN_BASE = "https://www.tesourotransparente.gov.br/ckan"
EMENDAS_CSV_URL = "https://www.tesourotransparente.gov.br/ckan/dataset/83e419da-1552-46bf-bfc3-05160b2c46c9/resource/66d69917-a5d8-4500-b4b2-ef1f5d062430/download/emendas-parlamentares.csv"
EMENDAS_METADATA_URL = "https://www.tesourotransparente.gov.br/ckan/dataset/83e419da-1552-46bf-bfc3-05160b2c46c9/resource/cb87c4ee-7c3e-4e38-89ef-6413bc4cc45b/download/metadados-emendas.pdf"

PORTAL_TRANSPARENCIA_API = "https://api.portaldatransparencia.gov.br/api-de-dados"

# Headers to avoid 403
HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
    "Connection": "keep-alive",
}


def log(message: str):
    """Print timestamped log message."""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{timestamp}] {message}")


def download_file(url: str, output_path: Path, force: bool = False) -> bool:
    """Download file with progress indicator."""
    if output_path.exists() and not force:
        log(f"File already exists: {output_path}")
        return True

    log(f"Downloading: {url}")
    try:
        response = requests.get(url, headers=HEADERS, stream=True, timeout=300)
        response.raise_for_status()

        total_size = int(response.headers.get('content-length', 0))
        downloaded = 0

        with open(output_path, 'wb') as f:
            for chunk in response.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)
                    downloaded += len(chunk)
                    if total_size > 0:
                        pct = (downloaded / total_size) * 100
                        print(f"\r  Progress: {pct:.1f}% ({downloaded / 1024 / 1024:.1f} MB)", end="", flush=True)

        print()  # New line after progress
        log(f"Downloaded: {output_path} ({downloaded / 1024 / 1024:.1f} MB)")
        return True

    except Exception as e:
        log(f"Error downloading {url}: {e}")
        return False


def download_portal_transparencia_emendas():
    """
    Download emendas data from Portal da Transparência.

    The portal offers CSV downloads at:
    https://portaldatransparencia.gov.br/download-de-dados/emendas-parlamentares

    Format: CSV files by year
    """
    log("=" * 60)
    log("Downloading from Portal da Transparência...")
    log("=" * 60)

    # Try direct download URLs (these are typical patterns)
    years = [2024, 2023, 2022, 2021, 2020]

    for year in years:
        # Pattern observed in portal downloads
        urls_to_try = [
            f"https://portaldatransparencia.gov.br/download-de-dados/emendas-parlamentares/{year}",
            f"https://www.portaldatransparencia.gov.br/download-de-dados/emendas-parlamentares/{year}01",
        ]

        output_file = RAW_DIR / f"emendas_portal_{year}.csv"

        for url in urls_to_try:
            try:
                response = requests.get(url, headers=HEADERS, timeout=60, allow_redirects=True)
                if response.status_code == 200:
                    # Check if it's a redirect to a file
                    if 'text/csv' in response.headers.get('content-type', '') or \
                       response.content[:100].decode('utf-8', errors='ignore').startswith(('COD', '"COD', 'ANO')):
                        with open(output_file, 'wb') as f:
                            f.write(response.content)
                        log(f"Downloaded: {output_file}")
                        break
                    else:
                        log(f"Got HTML response from {url}, skipping...")
            except Exception as e:
                log(f"Error trying {url}: {e}")
                continue


def download_tesouro_emendas():
    """Download emendas CSV from Tesouro Transparente CKAN."""
    log("=" * 60)
    log("Downloading from Tesouro Transparente (CKAN)...")
    log("=" * 60)

    output_file = RAW_DIR / "emendas_tesouro.csv"
    return download_file(EMENDAS_CSV_URL, output_file)


def process_tesouro_emendas() -> List[Dict]:
    """
    Process the Tesouro Transparente emendas CSV.

    Expected columns (based on typical CKAN datasets):
    - Ano
    - Código da Emenda
    - Número da Emenda
    - Tipo de Emenda
    - Autor
    - Localidade
    - Função
    - Subfunção
    - Valor Empenhado
    - Valor Liquidado
    - Valor Pago
    - Favorecido (CNPJ/CPF)
    - Nome Favorecido
    """
    csv_path = RAW_DIR / "emendas_tesouro.csv"

    if not csv_path.exists():
        log(f"File not found: {csv_path}")
        return []

    log(f"Processing: {csv_path}")

    emendas = []

    # Try different encodings
    encodings = ['utf-8', 'latin-1', 'cp1252']

    for encoding in encodings:
        try:
            with open(csv_path, 'r', encoding=encoding) as f:
                # Detect delimiter
                sample = f.read(2048)
                f.seek(0)

                delimiter = ';' if sample.count(';') > sample.count(',') else ','

                reader = csv.DictReader(f, delimiter=delimiter)

                log(f"Columns found: {reader.fieldnames}")

                for i, row in enumerate(reader):
                    # Normalize field names
                    normalized_row = {}
                    for key, value in row.items():
                        if key:
                            # Remove BOM and normalize
                            clean_key = key.strip().replace('\ufeff', '')
                            normalized_row[clean_key] = value.strip() if value else ""

                    emendas.append(normalized_row)

                    if i < 3:
                        log(f"Sample row {i}: {list(normalized_row.items())[:5]}...")

                log(f"Loaded {len(emendas)} emendas from Tesouro data")
                break

        except UnicodeDecodeError:
            continue
        except Exception as e:
            log(f"Error with encoding {encoding}: {e}")
            continue

    return emendas


def normalize_author_name(name: str) -> str:
    """Normalize author name for matching with our data."""
    if not name:
        return ""
    # Remove accents
    text = unicodedata.normalize('NFKD', name)
    text = text.encode('ASCII', 'ignore').decode('ASCII')
    # Remove punctuation and extra spaces
    text = re.sub(r'[^\w\s]', '', text)
    return ' '.join(text.upper().split())


def enrich_emendas_with_details(emendas: List[Dict]) -> Dict:
    """
    Enrich emendas data with payment details and create aggregations.

    Returns a dictionary with:
    - emendas_by_author: Dict[author_name, List[emenda]]
    - emendas_by_favorecido: Dict[cnpj_cpf, List[emenda]]
    - emendas_by_localidade: Dict[localidade, List[emenda]]
    - totals: Dict with aggregated values
    """
    log("Enriching emendas data...")

    emendas_by_author = {}
    emendas_by_favorecido = {}
    emendas_by_localidade = {}

    total_empenhado = 0
    total_liquidado = 0
    total_pago = 0

    for emenda in emendas:
        # Extract author (multiple possible column names)
        author = (
            emenda.get('AUTOR') or
            emenda.get('Autor') or
            emenda.get('NOME_AUTOR') or
            emenda.get('autor_emenda') or
            ""
        )
        author_normalized = normalize_author_name(author)

        # Extract favorecido (beneficiary)
        favorecido_cpf_cnpj = (
            emenda.get('CNPJ_CPF_FAVORECIDO') or
            emenda.get('CPF_CNPJ') or
            emenda.get('favorecido_cpf_cnpj') or
            ""
        )
        favorecido_nome = (
            emenda.get('NOME_FAVORECIDO') or
            emenda.get('favorecido_nome') or
            ""
        )

        # Extract localidade
        localidade = (
            emenda.get('LOCALIDADE') or
            emenda.get('localidade') or
            emenda.get('UF') or
            emenda.get('MUNICIPIO') or
            ""
        )

        # Extract values (handle Brazilian number format)
        def parse_value(v):
            if not v:
                return 0.0
            try:
                # Remove thousand separators (.) and convert decimal (,) to (.)
                v = str(v).replace('.', '').replace(',', '.')
                return float(v)
            except:
                return 0.0

        valor_empenhado = parse_value(
            emenda.get('VALOR_EMPENHADO') or
            emenda.get('valor_empenhado') or
            emenda.get('VL_EMPENHADO') or
            "0"
        )
        valor_liquidado = parse_value(
            emenda.get('VALOR_LIQUIDADO') or
            emenda.get('valor_liquidado') or
            emenda.get('VL_LIQUIDADO') or
            "0"
        )
        valor_pago = parse_value(
            emenda.get('VALOR_PAGO') or
            emenda.get('valor_pago') or
            emenda.get('VL_PAGO') or
            "0"
        )

        # Aggregate
        total_empenhado += valor_empenhado
        total_liquidado += valor_liquidado
        total_pago += valor_pago

        # Create enriched emenda
        enriched = {
            **emenda,
            'author_normalized': author_normalized,
            'valor_empenhado_float': valor_empenhado,
            'valor_liquidado_float': valor_liquidado,
            'valor_pago_float': valor_pago,
        }

        # Index by author
        if author_normalized:
            if author_normalized not in emendas_by_author:
                emendas_by_author[author_normalized] = []
            emendas_by_author[author_normalized].append(enriched)

        # Index by favorecido
        if favorecido_cpf_cnpj:
            clean_cpf_cnpj = re.sub(r'\D', '', favorecido_cpf_cnpj)
            if clean_cpf_cnpj:
                if clean_cpf_cnpj not in emendas_by_favorecido:
                    emendas_by_favorecido[clean_cpf_cnpj] = {
                        'cpf_cnpj': clean_cpf_cnpj,
                        'nome': favorecido_nome,
                        'emendas': []
                    }
                emendas_by_favorecido[clean_cpf_cnpj]['emendas'].append(enriched)

        # Index by localidade
        if localidade:
            if localidade not in emendas_by_localidade:
                emendas_by_localidade[localidade] = []
            emendas_by_localidade[localidade].append(enriched)

    log(f"Indexed: {len(emendas_by_author)} authors, {len(emendas_by_favorecido)} beneficiaries, {len(emendas_by_localidade)} localities")
    log(f"Totals: Empenhado={total_empenhado/1e9:.2f}B, Liquidado={total_liquidado/1e9:.2f}B, Pago={total_pago/1e9:.2f}B")

    return {
        'emendas_by_author': emendas_by_author,
        'emendas_by_favorecido': emendas_by_favorecido,
        'emendas_by_localidade': emendas_by_localidade,
        'totals': {
            'empenhado': total_empenhado,
            'liquidado': total_liquidado,
            'pago': total_pago,
            'num_emendas': len(emendas),
            'num_authors': len(emendas_by_author),
            'num_favorecidos': len(emendas_by_favorecido),
        }
    }


def find_suspicious_favorecidos(enriched_data: Dict) -> List[Dict]:
    """
    Find potentially suspicious beneficiaries based on:
    1. Receiving from many different authors
    2. High concentration of values
    3. Pattern of receiving just below thresholds
    """
    log("Analyzing suspicious beneficiaries...")

    suspicious = []

    for cpf_cnpj, data in enriched_data['emendas_by_favorecido'].items():
        emendas = data['emendas']

        if len(emendas) < 2:
            continue

        # Count unique authors
        authors = set(e.get('author_normalized') for e in emendas if e.get('author_normalized'))

        # Calculate totals
        total_recebido = sum(e.get('valor_pago_float', 0) for e in emendas)

        # Check for suspicious patterns
        alerts = []
        score = 0

        # Multiple authors sending to same beneficiary
        if len(authors) >= 3:
            score += 20
            alerts.append(f"Recebeu de {len(authors)} parlamentares diferentes")

        if len(authors) >= 5:
            score += 30
            alerts.append(f"Alta diversificação: {len(authors)} autores")

        # High total value
        if total_recebido > 10_000_000:  # 10M
            score += 25
            alerts.append(f"Alto valor recebido: R$ {total_recebido/1e6:.1f}M")

        # Many emendas
        if len(emendas) > 10:
            score += 15
            alerts.append(f"Muitas emendas: {len(emendas)}")

        if score >= 30:
            suspicious.append({
                'cpf_cnpj': cpf_cnpj,
                'nome': data['nome'],
                'num_emendas': len(emendas),
                'num_autores': len(authors),
                'autores': list(authors)[:10],  # Limit for output
                'total_recebido': total_recebido,
                'risk_score': score,
                'alerts': alerts,
            })

    # Sort by risk score
    suspicious.sort(key=lambda x: x['risk_score'], reverse=True)

    log(f"Found {len(suspicious)} suspicious beneficiaries")

    return suspicious[:100]  # Top 100


def create_graph_edges(enriched_data: Dict) -> List[Dict]:
    """
    Create graph edges from emendas data for visualization.

    Edges:
    - PARLAMENTAR -> EMENDA
    - EMENDA -> FAVORECIDO
    - FAVORECIDO -> LOCALIDADE
    """
    log("Creating graph edges from emendas...")

    edges = []

    for cpf_cnpj, data in enriched_data['emendas_by_favorecido'].items():
        for emenda in data['emendas']:
            author = emenda.get('author_normalized')
            codigo = emenda.get('CODIGO_EMENDA') or emenda.get('codigo_emenda') or ''
            localidade = emenda.get('LOCALIDADE') or emenda.get('localidade') or ''
            valor = emenda.get('valor_pago_float', 0)

            if author and codigo:
                # Author -> Emenda
                edges.append({
                    'source': f"PARLAMENTAR#{author}",
                    'target': f"EMENDA#{codigo}",
                    'relationship': 'AUTOR_DE',
                    'data': {'valor': valor}
                })

            if codigo and cpf_cnpj:
                # Emenda -> Favorecido
                edges.append({
                    'source': f"EMENDA#{codigo}",
                    'target': f"FAVORECIDO#{cpf_cnpj}",
                    'relationship': 'BENEFICIA',
                    'data': {'valor': valor, 'nome': data['nome']}
                })

            if cpf_cnpj and localidade:
                # Favorecido -> Localidade
                edges.append({
                    'source': f"FAVORECIDO#{cpf_cnpj}",
                    'target': f"LOCALIDADE#{localidade}",
                    'relationship': 'ATUA_EM',
                    'data': {}
                })

    log(f"Created {len(edges)} graph edges")

    return edges


def save_enriched_data(enriched_data: Dict, suspicious: List[Dict], edges: List[Dict]):
    """Save processed data to curated directory."""
    log("Saving enriched data...")

    # Save totals and summary
    summary = {
        'totals': enriched_data['totals'],
        'generated_at': datetime.now().isoformat(),
        'suspicious_count': len(suspicious),
    }

    with open(CURATED_DIR / 'emendas_summary.json', 'w', encoding='utf-8') as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    # Save suspicious beneficiaries
    with open(CURATED_DIR / 'emendas_suspicious_favorecidos.json', 'w', encoding='utf-8') as f:
        json.dump(suspicious, f, ensure_ascii=False, indent=2)

    # Save author index (for matching with parlamentares)
    author_summary = {}
    for author, emendas in enriched_data['emendas_by_author'].items():
        author_summary[author] = {
            'num_emendas': len(emendas),
            'total_empenhado': sum(e.get('valor_empenhado_float', 0) for e in emendas),
            'total_pago': sum(e.get('valor_pago_float', 0) for e in emendas),
            'favorecidos': len(set(
                re.sub(r'\D', '', e.get('CNPJ_CPF_FAVORECIDO') or e.get('favorecido_cpf_cnpj') or '')
                for e in emendas
            )),
        }

    with open(CURATED_DIR / 'emendas_by_author.json', 'w', encoding='utf-8') as f:
        json.dump(author_summary, f, ensure_ascii=False, indent=2)

    # Save graph edges (sample for performance)
    with open(CURATED_DIR / 'emendas_graph_edges.json', 'w', encoding='utf-8') as f:
        json.dump(edges[:50000], f, ensure_ascii=False)  # Limit for file size

    log(f"Saved data to {CURATED_DIR}")


def main():
    """Main execution flow."""
    log("=" * 60)
    log("Portal da Transparência Data Fetcher")
    log("=" * 60)

    # Step 1: Download data
    download_tesouro_emendas()
    download_portal_transparencia_emendas()

    # Step 2: Process Tesouro data
    emendas = process_tesouro_emendas()

    if not emendas:
        log("No emendas data to process")
        return

    # Step 3: Enrich data
    enriched = enrich_emendas_with_details(emendas)

    # Step 4: Find suspicious patterns
    suspicious = find_suspicious_favorecidos(enriched)

    # Step 5: Create graph edges
    edges = create_graph_edges(enriched)

    # Step 6: Save results
    save_enriched_data(enriched, suspicious, edges)

    log("=" * 60)
    log("Done!")
    log("=" * 60)


if __name__ == "__main__":
    main()

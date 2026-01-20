#!/usr/bin/env python3
"""
Ingestor especializado para emendas parlamentares do Portal da Transparência.

Busca todas as emendas com paginação completa.
"""

import json
import os
import time
from datetime import datetime
from pathlib import Path

import requests

# Paths
SCRIPT_DIR = Path(__file__).parent
PROJECT_DIR = SCRIPT_DIR.parent
DATA_DIR = PROJECT_DIR / "data"

# API Configuration
API_BASE_URL = "https://api.portaldatransparencia.gov.br/api-de-dados"
API_KEY = os.environ.get("TRANSPARENCIA_API_KEY", "")


def log(message: str, level: str = "INFO"):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{timestamp}] [{level}] {message}")


def save_json(data, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    log(f"Saved {len(data)} records to {path}")


def fetch_emendas(ano: int, pagina: int = 1) -> list:
    """Fetch emendas for a specific year and page."""
    url = f"{API_BASE_URL}/emendas"
    params = {
        "ano": ano,
        "pagina": pagina,
    }
    headers = {
        "Accept": "application/json",
        "chave-api-dados": API_KEY,
    }

    response = requests.get(url, params=params, headers=headers, timeout=60)
    response.raise_for_status()
    return response.json()


def fetch_all_emendas_year(ano: int) -> list:
    """Fetch all emendas for a year with pagination."""
    log(f"Fetching all emendas for {ano}...")

    all_emendas = []
    pagina = 1
    page_size = 15  # API returns max 15 per page

    while True:
        try:
            emendas = fetch_emendas(ano, pagina)

            if not emendas:
                log(f"  Year {ano}: no more data at page {pagina}")
                break

            all_emendas.extend(emendas)

            if pagina % 20 == 0:  # Log every 20 pages
                log(f"  Year {ano}, page {pagina}: total {len(all_emendas)} emendas so far...")

            # If we got less than page_size, we're done
            if len(emendas) < page_size:
                break

            pagina += 1

            # Rate limiting: 30 requests/min = 1 request per 2 seconds
            time.sleep(2.1)

        except requests.exceptions.HTTPError as e:
            if e.response.status_code == 404:
                log(f"  No more data at page {pagina}")
                break
            elif e.response.status_code == 429:
                log("  Rate limited, waiting 60 seconds...", "WARN")
                time.sleep(60)
                continue
            else:
                log(f"  HTTP Error: {e}", "ERROR")
                break
        except Exception as e:
            log(f"  Error: {e}", "ERROR")
            break

    log(f"  Year {ano}: completed with {len(all_emendas)} emendas ({pagina} pages)")
    return all_emendas


def fetch_emendas_detalhes(codigo_emenda: str) -> dict:
    """Fetch detailed info for a specific emenda."""
    url = f"{API_BASE_URL}/emendas/{codigo_emenda}"
    headers = {
        "Accept": "application/json",
        "chave-api-dados": API_KEY,
    }

    response = requests.get(url, headers=headers, timeout=60)
    response.raise_for_status()
    return response.json()


def fetch_documentos_emenda(codigo_emenda: str) -> list:
    """Fetch payment documents for a specific emenda."""
    url = f"{API_BASE_URL}/emendas/{codigo_emenda}/documentos"
    headers = {
        "Accept": "application/json",
        "chave-api-dados": API_KEY,
    }

    all_docs = []
    pagina = 1

    while True:
        try:
            params = {"pagina": pagina}
            response = requests.get(url, params=params, headers=headers, timeout=60)
            response.raise_for_status()
            docs = response.json()

            if not docs:
                break

            all_docs.extend(docs)

            if len(docs) < 15:  # Default page size
                break

            pagina += 1
            time.sleep(1)

        except Exception as e:
            break

    return all_docs


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Ingest emendas parlamentares")
    parser.add_argument("--anos", default="2024,2023,2022,2021,2020",
                        help="Anos para buscar (comma-separated)")
    parser.add_argument("--with-documentos", action="store_true",
                        help="Also fetch payment documents (slower)")
    parser.add_argument("--api-key", help="API key (or set TRANSPARENCIA_API_KEY)")

    args = parser.parse_args()

    global API_KEY
    if args.api_key:
        API_KEY = args.api_key

    if not API_KEY:
        log("ERROR: API key required. Set TRANSPARENCIA_API_KEY or use --api-key", "ERROR")
        return

    anos = [int(a.strip()) for a in args.anos.split(",")]
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    results = {"emendas": {}, "documentos": {}}

    for ano in anos:
        emendas = fetch_all_emendas_year(ano)

        if emendas:
            path = DATA_DIR / "raw" / "transparencia" / "emendas" / f"emendas_{ano}_{timestamp}.json"
            save_json(emendas, path)
            results["emendas"][ano] = len(emendas)

            # Optionally fetch payment documents
            if args.with_documentos:
                log(f"Fetching documents for {ano} emendas...")
                all_docs = []
                for i, emenda in enumerate(emendas[:100]):  # Limit to avoid rate limits
                    codigo = emenda.get("codigoEmenda")
                    if codigo:
                        docs = fetch_documentos_emenda(codigo)
                        for doc in docs:
                            doc["codigoEmenda"] = codigo
                        all_docs.extend(docs)

                        if (i + 1) % 10 == 0:
                            log(f"  Fetched documents for {i + 1}/{len(emendas)} emendas")

                        time.sleep(2)

                if all_docs:
                    docs_path = DATA_DIR / "raw" / "transparencia" / "documentos" / f"documentos_{ano}_{timestamp}.json"
                    save_json(all_docs, docs_path)
                    results["documentos"][ano] = len(all_docs)

    log("=" * 60)
    log("INGESTION COMPLETE")
    log("=" * 60)
    print(json.dumps(results, indent=2))

    # Summary
    total_emendas = sum(results["emendas"].values())
    log(f"Total emendas: {total_emendas}")


if __name__ == "__main__":
    main()

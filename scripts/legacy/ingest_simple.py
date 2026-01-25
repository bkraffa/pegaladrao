#!/usr/bin/env python3
"""
Simplified data ingestor for PegaLadrão.

This version uses only standard library + requests to work without
pandas/pydantic/networkx. It downloads raw data from public APIs.
"""

import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import requests

# Configure paths
SCRIPT_DIR = Path(__file__).parent
PROJECT_DIR = SCRIPT_DIR.parent
DATA_DIR = PROJECT_DIR / "data"

# Configure logging
def log(message: str, level: str = "INFO"):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{timestamp}] [{level}] {message}")


def save_json(data: Any, path: Path) -> None:
    """Save data as JSON file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, default=str)
    log(f"Saved {len(data) if isinstance(data, list) else 1} records to {path}")


def fetch_json(url: str, params: dict = None, headers: dict = None, timeout: int = 60) -> Any:
    """Fetch JSON from URL."""
    log(f"Fetching: {url}")
    response = requests.get(url, params=params, headers=headers, timeout=timeout)
    response.raise_for_status()
    return response.json()


# ============================================================================
# CÂMARA DOS DEPUTADOS
# ============================================================================

def ingest_camara() -> dict:
    """Ingest data from Câmara dos Deputados API."""
    log("Starting Câmara dos Deputados ingestion...")

    base_url = "https://dadosabertos.camara.leg.br/api/v2"
    headers = {"Accept": "application/json"}

    results = {"deputados": 0, "senadores": 0}

    # Fetch deputados
    log("Fetching deputados...")
    all_deputados = []

    for legislatura in [57, 56]:  # Current and previous
        pagina = 1
        while True:
            try:
                url = f"{base_url}/deputados"
                params = {
                    "idLegislatura": legislatura,
                    "pagina": pagina,
                    "itens": 100,
                    "ordem": "ASC",
                    "ordenarPor": "nome",
                }
                data = fetch_json(url, params=params, headers=headers)
                deputados = data.get("dados", [])

                if not deputados:
                    break

                for dep in deputados:
                    dep["legislatura"] = legislatura
                all_deputados.extend(deputados)

                log(f"  Legislature {legislatura}, page {pagina}: {len(deputados)} deputados")

                # Check if there are more pages
                links = data.get("links", [])
                has_next = any(link.get("rel") == "next" for link in links)
                if not has_next:
                    break

                pagina += 1

            except Exception as e:
                log(f"Error fetching deputados: {e}", "ERROR")
                break

    # Deduplicate by ID
    seen = set()
    unique_deputados = []
    for dep in all_deputados:
        dep_id = dep.get("id")
        if dep_id not in seen:
            seen.add(dep_id)
            unique_deputados.append(dep)

    # Save deputados
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = DATA_DIR / "raw" / "camara" / "deputados" / f"deputados_{timestamp}.json"
    save_json(unique_deputados, path)
    results["deputados"] = len(unique_deputados)

    # Fetch senadores from Senado API
    log("Fetching senadores...")
    try:
        url = "https://legis.senado.leg.br/dadosabertos/senador/lista/atual"
        headers_senado = {"Accept": "application/json"}
        data = fetch_json(url, headers=headers_senado)

        parlamentares = (
            data.get("ListaParlamentarEmExercicio", {})
            .get("Parlamentares", {})
            .get("Parlamentar", [])
        )

        senadores = []
        for sen in parlamentares:
            identificacao = sen.get("IdentificacaoParlamentar", {})
            mandato = sen.get("Mandato", {})

            senadores.append({
                "id": identificacao.get("CodigoParlamentar"),
                "nome": identificacao.get("NomeParlamentar"),
                "nome_completo": identificacao.get("NomeCompletoParlamentar"),
                "partido": identificacao.get("SiglaPartidoParlamentar"),
                "uf": identificacao.get("UfParlamentar"),
                "email": identificacao.get("EmailParlamentar"),
                "foto_url": identificacao.get("UrlFotoParlamentar"),
                "cargo": "senador",
            })

        path = DATA_DIR / "raw" / "senado" / "senadores" / f"senadores_{timestamp}.json"
        save_json(senadores, path)
        results["senadores"] = len(senadores)

    except Exception as e:
        log(f"Error fetching senadores: {e}", "ERROR")

    log(f"Câmara ingestion complete: {results}")
    return results


# ============================================================================
# IBGE
# ============================================================================

def ingest_ibge() -> dict:
    """Ingest data from IBGE API."""
    log("Starting IBGE ingestion...")

    results = {"municipios": 0, "estados": 0}
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    # Fetch municípios
    log("Fetching municípios...")
    try:
        url = "https://servicodados.ibge.gov.br/api/v1/localidades/municipios"
        params = {"view": "nivelado"}
        municipios_raw = fetch_json(url, params=params)

        municipios = []
        for mun in municipios_raw:
            municipios.append({
                "ibge_code": str(mun.get("municipio-id", mun.get("id", ""))),
                "nome": mun.get("municipio-nome", mun.get("nome", "")),
                "uf": mun.get("UF-sigla", ""),
                "uf_nome": mun.get("UF-nome", ""),
                "mesorregiao": mun.get("mesorregiao-nome", ""),
                "microrregiao": mun.get("microrregiao-nome", ""),
                "regiao": mun.get("regiao-nome", ""),
            })

        path = DATA_DIR / "raw" / "ibge" / "municipios" / f"municipios_{timestamp}.json"
        save_json(municipios, path)
        results["municipios"] = len(municipios)

    except Exception as e:
        log(f"Error fetching municípios: {e}", "ERROR")

    # Fetch estados
    log("Fetching estados...")
    try:
        url = "https://servicodados.ibge.gov.br/api/v1/localidades/estados"
        estados = fetch_json(url)

        path = DATA_DIR / "raw" / "ibge" / "estados" / f"estados_{timestamp}.json"
        save_json(estados, path)
        results["estados"] = len(estados)

    except Exception as e:
        log(f"Error fetching estados: {e}", "ERROR")

    log(f"IBGE ingestion complete: {results}")
    return results


# ============================================================================
# TSE - Electoral Data
# ============================================================================

def ingest_tse() -> dict:
    """
    Ingest TSE data.

    Note: TSE data requires downloading large ZIP files and parsing CSV.
    This simplified version just reports what would be downloaded.
    """
    log("TSE ingestion requires pandas for CSV parsing.")
    log("Please install pandas: pip install pandas")

    # URLs for reference
    urls = {
        "candidatos_2022": "https://cdn.tse.jus.br/estatistica/sead/odsele/consulta_cand/consulta_cand_2022.zip",
        "receitas_2022": "https://cdn.tse.jus.br/estatistica/sead/odsele/prestacao_contas/prestacao_de_contas_eleitorais_candidatos_2022.zip",
    }

    log(f"TSE data URLs: {json.dumps(urls, indent=2)}")
    return {"status": "requires_pandas", "urls": urls}


# ============================================================================
# PORTAL DA TRANSPARÊNCIA
# ============================================================================

def ingest_transparencia(api_key: str = None) -> dict:
    """
    Ingest data from Portal da Transparência.

    Requires API key from: https://api.portaldatransparencia.gov.br/
    """
    if not api_key:
        api_key = os.environ.get("TRANSPARENCIA_API_KEY", "")

    if not api_key:
        log("TRANSPARENCIA_API_KEY not set. Skipping Portal da Transparência.", "WARN")
        return {"status": "skipped", "reason": "no_api_key"}

    log("Starting Portal da Transparência ingestion...")

    base_url = "https://api.portaldatransparencia.gov.br/api-de-dados"
    headers = {
        "Accept": "application/json",
        "chave-api-dados": api_key,
    }

    results = {"emendas": {}}
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    # Fetch emendas for recent years
    for ano in [2024, 2023, 2022]:
        log(f"Fetching emendas for {ano}...")
        all_emendas = []
        pagina = 1

        while True:
            try:
                url = f"{base_url}/emendas"
                params = {
                    "ano": ano,
                    "pagina": pagina,
                    "quantidade": 500,
                }
                data = fetch_json(url, params=params, headers=headers)

                if isinstance(data, list):
                    emendas = data
                else:
                    emendas = data.get("dados", data.get("emendas", []))

                if not emendas:
                    break

                all_emendas.extend(emendas)
                log(f"  Year {ano}, page {pagina}: {len(emendas)} emendas")

                if len(emendas) < 500:
                    break

                pagina += 1

            except requests.exceptions.HTTPError as e:
                if e.response.status_code == 404:
                    break
                raise
            except Exception as e:
                log(f"Error fetching emendas: {e}", "ERROR")
                break

        if all_emendas:
            path = DATA_DIR / "raw" / "transparencia" / "emendas" / f"emendas_{ano}_{timestamp}.json"
            save_json(all_emendas, path)
            results["emendas"][ano] = len(all_emendas)

    log(f"Portal da Transparência ingestion complete: {results}")
    return results


# ============================================================================
# MAIN
# ============================================================================

def main():
    """Main entry point."""
    import argparse

    parser = argparse.ArgumentParser(
        description="PegaLadrão Simple Data Ingestor",
        epilog="""
Examples:
  python ingest_simple.py --all          # Ingest all available sources
  python ingest_simple.py --camara       # Ingest only Câmara/Senado
  python ingest_simple.py --ibge         # Ingest only IBGE data
  python ingest_simple.py --transparencia # Ingest Portal da Transparência (needs API key)
        """,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    parser.add_argument("--all", action="store_true", help="Ingest all sources")
    parser.add_argument("--camara", action="store_true", help="Ingest Câmara/Senado data")
    parser.add_argument("--ibge", action="store_true", help="Ingest IBGE data")
    parser.add_argument("--tse", action="store_true", help="Ingest TSE data")
    parser.add_argument("--transparencia", action="store_true", help="Ingest Portal da Transparência")
    parser.add_argument("--api-key", help="API key for Portal da Transparência")

    args = parser.parse_args()

    # Default to camara + ibge if nothing specified
    if not any([args.all, args.camara, args.ibge, args.tse, args.transparencia]):
        args.camara = True
        args.ibge = True

    results = {}

    if args.all or args.camara:
        results["camara"] = ingest_camara()

    if args.all or args.ibge:
        results["ibge"] = ingest_ibge()

    if args.all or args.tse:
        results["tse"] = ingest_tse()

    if args.all or args.transparencia:
        results["transparencia"] = ingest_transparencia(args.api_key)

    log("=" * 60)
    log("INGESTION SUMMARY")
    log("=" * 60)
    log(json.dumps(results, indent=2))

    return results


if __name__ == "__main__":
    main()

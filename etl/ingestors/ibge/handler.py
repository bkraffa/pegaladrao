"""
Ingestor for IBGE (Instituto Brasileiro de Geografia e Estatística) data.

Fetches:
- Municípios
- População
- PIB municipal
- IDH

API: https://servicodados.ibge.gov.br/api/docs
"""

import logging
import os
from datetime import datetime
from typing import Any

import requests

from pegaladrao.utils import get_env, upload_to_s3

logger = logging.getLogger()
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO"))

# API Configuration
IBGE_API_BASE = "https://servicodados.ibge.gov.br/api/v1"
IBGE_API_V3 = "https://servicodados.ibge.gov.br/api/v3"


def fetch_municipios() -> list[dict]:
    """
    Fetch all Brazilian municipalities.

    Returns:
        List of municipality objects
    """
    url = f"{IBGE_API_BASE}/localidades/municipios"
    params = {"view": "nivelado"}

    response = requests.get(url, params=params, timeout=60)
    response.raise_for_status()

    return response.json()


def fetch_estados() -> list[dict]:
    """
    Fetch all Brazilian states.

    Returns:
        List of state objects
    """
    url = f"{IBGE_API_BASE}/localidades/estados"

    response = requests.get(url, timeout=60)
    response.raise_for_status()

    return response.json()


def fetch_populacao(municipio_ids: list[int]) -> dict:
    """
    Fetch population data for municipalities.

    Args:
        municipio_ids: List of IBGE municipality codes

    Returns:
        Dict mapping municipality ID to population
    """
    # Population indicator ID: 25207 (estimated population)
    indicator_id = "25207"

    # IBGE API has limits, so we batch requests
    populacao = {}
    batch_size = 50

    for i in range(0, len(municipio_ids), batch_size):
        batch = municipio_ids[i:i + batch_size]
        ids_str = "|".join(str(id) for id in batch)

        url = f"{IBGE_API_V3}/agregados/{indicator_id}/periodos/-6/variaveis?localidades=N6[{ids_str}]"

        try:
            response = requests.get(url, timeout=120)
            response.raise_for_status()
            data = response.json()

            # Parse response
            for item in data:
                resultados = item.get("resultados", [])
                for resultado in resultados:
                    series = resultado.get("series", [])
                    for serie in series:
                        loc_id = serie.get("localidade", {}).get("id")
                        # Get most recent value
                        serie_data = serie.get("serie", {})
                        if serie_data:
                            # Get last year's data
                            last_year = max(serie_data.keys())
                            value = serie_data.get(last_year)
                            if value and value != "-":
                                populacao[loc_id] = int(value)

        except Exception as e:
            logger.warning(f"Error fetching population for batch: {e}")
            continue

    return populacao


def fetch_pib_municipal() -> dict:
    """
    Fetch PIB (GDP) data for municipalities.

    Returns:
        Dict mapping municipality ID to PIB value
    """
    # PIB municipal indicator
    url = f"{IBGE_API_V3}/agregados/5938/periodos/-1/variaveis/37?localidades=N6[all]"

    try:
        response = requests.get(url, timeout=300)
        response.raise_for_status()
        data = response.json()

        pib = {}
        for item in data:
            resultados = item.get("resultados", [])
            for resultado in resultados:
                series = resultado.get("series", [])
                for serie in series:
                    loc_id = serie.get("localidade", {}).get("id")
                    serie_data = serie.get("serie", {})
                    if serie_data:
                        last_year = max(serie_data.keys())
                        value = serie_data.get(last_year)
                        if value and value != "-":
                            # Value is in thousands of BRL
                            pib[loc_id] = float(value) * 1000

        return pib

    except Exception as e:
        logger.error(f"Error fetching PIB data: {e}")
        return {}


def process_municipios(municipios: list[dict], populacao: dict, pib: dict) -> list[dict]:
    """
    Process and enrich municipality data.

    Args:
        municipios: List of raw municipality objects from IBGE
        populacao: Dict mapping municipality ID to population
        pib: Dict mapping municipality ID to PIB

    Returns:
        List of processed municipality records
    """
    processed = []

    for mun in municipios:
        ibge_code = str(mun.get("municipio-id", mun.get("id", "")))

        record = {
            "ibge_code": ibge_code,
            "nome": mun.get("municipio-nome", mun.get("nome", "")),
            "uf": mun.get("UF-sigla", ""),
            "uf_nome": mun.get("UF-nome", ""),
            "mesorregiao": mun.get("mesorregiao-nome", ""),
            "microrregiao": mun.get("microrregiao-nome", ""),
            "regiao": mun.get("regiao-nome", ""),
            "populacao": populacao.get(ibge_code),
            "pib": pib.get(ibge_code),
        }

        processed.append(record)

    logger.info(f"Processed {len(processed)} municipalities")
    return processed


def lambda_handler(event: dict, context: Any) -> dict:
    """
    Lambda handler for IBGE data ingestion.

    Event parameters:
        - include_populacao: Whether to fetch population data (default: True)
        - include_pib: Whether to fetch PIB data (default: True)

    Returns:
        Summary of ingestion results
    """
    logger.info(f"Starting IBGE ingestion with event: {event}")

    bucket = get_env("DATA_LAKE_BUCKET")

    include_populacao = event.get("include_populacao", True)
    include_pib = event.get("include_pib", True)

    results = {
        "source": "ibge",
        "timestamp": datetime.utcnow().isoformat(),
        "municipios": None,
        "estados": None,
    }

    try:
        # Fetch base municipality data
        logger.info("Fetching municipalities from IBGE")
        municipios_raw = fetch_municipios()
        logger.info(f"Fetched {len(municipios_raw)} municipalities")

        # Extract municipality IDs for enrichment
        municipio_ids = [
            mun.get("municipio-id", mun.get("id"))
            for mun in municipios_raw
        ]

        # Fetch population data
        populacao = {}
        if include_populacao:
            logger.info("Fetching population data")
            populacao = fetch_populacao(municipio_ids)
            logger.info(f"Fetched population for {len(populacao)} municipalities")

        # Fetch PIB data
        pib = {}
        if include_pib:
            logger.info("Fetching PIB data")
            pib = fetch_pib_municipal()
            logger.info(f"Fetched PIB for {len(pib)} municipalities")

        # Process and enrich data
        municipios = process_municipios(municipios_raw, populacao, pib)

        # Save to S3
        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        key = f"raw/ibge/municipios/municipios_{timestamp}.json"

        upload_to_s3(municipios, bucket, key)

        results["municipios"] = {
            "total": len(municipios),
            "with_populacao": len([m for m in municipios if m.get("populacao")]),
            "with_pib": len([m for m in municipios if m.get("pib")]),
            "s3_key": key,
        }

        # Fetch and save states
        logger.info("Fetching states from IBGE")
        estados = fetch_estados()

        estados_key = f"raw/ibge/estados/estados_{timestamp}.json"
        upload_to_s3(estados, bucket, estados_key)

        results["estados"] = {
            "total": len(estados),
            "s3_key": estados_key,
        }

    except Exception as e:
        logger.error(f"Error ingesting IBGE data: {e}")
        results["error"] = str(e)

    logger.info(f"IBGE ingestion completed: {results}")
    return results

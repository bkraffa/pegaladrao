"""
Ingestor for Câmara dos Deputados data.

Fetches:
- Deputados (current and historical)
- Proposições
- Votações

API: https://dadosabertos.camara.leg.br/api/v2
Docs: https://dadosabertos.camara.leg.br/swagger/api.html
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
API_BASE_URL = "https://dadosabertos.camara.leg.br/api/v2"
HEADERS = {
    "Accept": "application/json",
}


def fetch_deputados(legislatura: int = None, pagina: int = 1, itens: int = 100) -> dict:
    """
    Fetch list of deputados.

    Args:
        legislatura: Legislature number (optional, defaults to current)
        pagina: Page number
        itens: Items per page

    Returns:
        API response as dict
    """
    url = f"{API_BASE_URL}/deputados"
    params = {
        "pagina": pagina,
        "itens": itens,
        "ordem": "ASC",
        "ordenarPor": "nome",
    }

    if legislatura:
        params["idLegislatura"] = legislatura

    response = requests.get(url, params=params, headers=HEADERS, timeout=60)
    response.raise_for_status()

    return response.json()


def fetch_deputado_detalhe(deputado_id: int) -> dict:
    """
    Fetch detailed information for a specific deputado.

    Args:
        deputado_id: Deputado ID

    Returns:
        API response as dict
    """
    url = f"{API_BASE_URL}/deputados/{deputado_id}"

    response = requests.get(url, headers=HEADERS, timeout=60)
    response.raise_for_status()

    return response.json()


def fetch_legislaturas() -> list:
    """
    Fetch list of all legislatures.

    Returns:
        List of legislature objects
    """
    url = f"{API_BASE_URL}/legislaturas"
    params = {
        "itens": 100,
        "ordem": "DESC",
        "ordenarPor": "id",
    }

    response = requests.get(url, params=params, headers=HEADERS, timeout=60)
    response.raise_for_status()

    return response.json().get("dados", [])


def fetch_all_deputados(legislatura: int = None) -> list:
    """
    Fetch all deputados for a given legislature (handles pagination).

    Args:
        legislatura: Legislature number

    Returns:
        List of all deputado objects
    """
    all_deputados = []
    pagina = 1

    while True:
        data = fetch_deputados(legislatura=legislatura, pagina=pagina)
        deputados = data.get("dados", [])

        if not deputados:
            break

        all_deputados.extend(deputados)
        logger.info(f"Fetched page {pagina}, got {len(deputados)} deputados")

        # Check pagination links
        links = data.get("links", [])
        has_next = any(link.get("rel") == "next" for link in links)

        if not has_next or len(deputados) < 100:
            break

        pagina += 1

    return all_deputados


def enrich_deputados(deputados: list) -> list:
    """
    Enrich deputado data with details.

    Args:
        deputados: List of basic deputado objects

    Returns:
        List of enriched deputado objects
    """
    enriched = []

    for dep in deputados:
        dep_id = dep.get("id")
        try:
            detalhe = fetch_deputado_detalhe(dep_id)
            dados = detalhe.get("dados", {})
            # Merge basic info with details
            dep.update(dados)
            enriched.append(dep)
        except Exception as e:
            logger.warning(f"Error fetching details for deputado {dep_id}: {e}")
            enriched.append(dep)

    return enriched


def ingest_deputados(legislaturas: list, bucket: str, enrich: bool = True) -> dict:
    """
    Ingest deputados for given legislatures.

    Args:
        legislaturas: List of legislature numbers
        bucket: S3 bucket name
        enrich: Whether to fetch detailed info

    Returns:
        Summary of ingestion
    """
    logger.info(f"Ingesting deputados for legislatures: {legislaturas}")

    all_deputados = []

    for leg in legislaturas:
        logger.info(f"Fetching deputados for legislature {leg}")
        deputados = fetch_all_deputados(legislatura=leg)

        if enrich:
            logger.info(f"Enriching {len(deputados)} deputados")
            deputados = enrich_deputados(deputados)

        # Add legislature info
        for dep in deputados:
            dep["legislatura"] = leg

        all_deputados.extend(deputados)

    # Deduplicate by ID (a deputado may appear in multiple legislatures)
    seen = set()
    unique_deputados = []
    for dep in all_deputados:
        dep_id = dep.get("id")
        if dep_id not in seen:
            seen.add(dep_id)
            unique_deputados.append(dep)

    # Save to S3
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    key = f"raw/camara/deputados/deputados_{timestamp}.json"

    upload_to_s3(unique_deputados, bucket, key)

    return {
        "total_deputados": len(unique_deputados),
        "legislaturas": legislaturas,
        "s3_key": key,
    }


def ingest_senadores(bucket: str) -> dict:
    """
    Ingest senadores from Senado API.

    Args:
        bucket: S3 bucket name

    Returns:
        Summary of ingestion
    """
    logger.info("Ingesting senadores from Senado API")

    url = "https://legis.senado.leg.br/dadosabertos/senador/lista/atual"
    headers = {"Accept": "application/json"}

    response = requests.get(url, headers=headers, timeout=60)
    response.raise_for_status()

    data = response.json()
    senadores = (
        data.get("ListaParlamentarEmExercicio", {})
        .get("Parlamentares", {})
        .get("Parlamentar", [])
    )

    # Normalize structure
    normalized = []
    for sen in senadores:
        identificacao = sen.get("IdentificacaoParlamentar", {})
        mandato = sen.get("Mandato", {})

        normalized.append({
            "id": identificacao.get("CodigoParlamentar"),
            "nome": identificacao.get("NomeParlamentar"),
            "nome_completo": identificacao.get("NomeCompletoParlamentar"),
            "partido": identificacao.get("SiglaPartidoParlamentar"),
            "uf": identificacao.get("UfParlamentar"),
            "email": identificacao.get("EmailParlamentar"),
            "foto_url": identificacao.get("UrlFotoParlamentar"),
            "cargo": "senador",
            "legislatura_inicio": mandato.get("PrimeiraLegislaturaDoMandato", {}).get("NumeroLegislatura"),
            "legislatura_fim": mandato.get("SegundaLegislaturaDoMandato", {}).get("NumeroLegislatura"),
        })

    # Save to S3
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    key = f"raw/senado/senadores/senadores_{timestamp}.json"

    upload_to_s3(normalized, bucket, key)

    return {
        "total_senadores": len(normalized),
        "s3_key": key,
    }


def lambda_handler(event: dict, context: Any) -> dict:
    """
    Lambda handler for Câmara/Senado ingestion.

    Event parameters:
        - legislaturas: List of legislature numbers (default: current and previous)
        - include_senado: Whether to fetch senadores (default: True)
        - enrich: Whether to fetch detailed info (default: True)

    Returns:
        Summary of ingestion results
    """
    logger.info(f"Starting Câmara ingestion with event: {event}")

    bucket = get_env("DATA_LAKE_BUCKET")

    # Get parameters
    # Current legislature (2023-2027) is 57
    default_legislaturas = [57, 56]
    legislaturas = event.get("legislaturas", default_legislaturas)
    include_senado = event.get("include_senado", True)
    enrich = event.get("enrich", True)

    results = {
        "source": "camara",
        "timestamp": datetime.utcnow().isoformat(),
        "deputados": None,
        "senadores": None,
    }

    # Ingest deputados
    try:
        results["deputados"] = ingest_deputados(legislaturas, bucket, enrich=enrich)
    except Exception as e:
        logger.error(f"Error ingesting deputados: {e}")
        results["deputados"] = {"error": str(e)}

    # Ingest senadores
    if include_senado:
        try:
            results["senadores"] = ingest_senadores(bucket)
        except Exception as e:
            logger.error(f"Error ingesting senadores: {e}")
            results["senadores"] = {"error": str(e)}

    logger.info(f"Câmara ingestion completed: {results}")
    return results

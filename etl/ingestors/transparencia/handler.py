"""
Ingestor for Portal da Transparência data.

Fetches:
- Emendas parlamentares
- Pagamentos
- Convênios

API: https://api.portaldatransparencia.gov.br/
Docs: https://api.portaldatransparencia.gov.br/swagger-ui.html
"""

import json
import logging
import os
from datetime import datetime
from typing import Any

import requests

from pegaladrao.utils import get_env, upload_to_s3, chunked

logger = logging.getLogger()
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO"))

# API Configuration
API_BASE_URL = "https://api.portaldatransparencia.gov.br/api-de-dados"
HEADERS = {
    "Accept": "application/json",
    "chave-api-dados": "",  # Will be set from environment
}

# Endpoints
ENDPOINTS = {
    "emendas": "/emendas",
    "emendas_detalhe": "/emendas/{codigo}",
    "pagamentos": "/despesas/documentos",
}


def get_api_key() -> str:
    """Get API key from environment or Secrets Manager."""
    api_key = os.environ.get("TRANSPARENCIA_API_KEY")
    if api_key:
        return api_key

    # Try to get from Secrets Manager
    try:
        import boto3

        client = boto3.client("secretsmanager")
        response = client.get_secret_value(SecretId="pegaladrao/transparencia-api-key")
        return response["SecretString"]
    except Exception as e:
        logger.warning(f"Could not get API key from Secrets Manager: {e}")
        return ""


def fetch_emendas(ano: int, pagina: int = 1, quantidade: int = 500) -> dict:
    """
    Fetch emendas parlamentares for a given year.

    Args:
        ano: Year to fetch
        pagina: Page number
        quantidade: Items per page

    Returns:
        API response as dict
    """
    url = f"{API_BASE_URL}/emendas"
    params = {
        "ano": ano,
        "pagina": pagina,
        "quantidade": quantidade,
    }

    headers = HEADERS.copy()
    headers["chave-api-dados"] = get_api_key()

    response = requests.get(url, params=params, headers=headers, timeout=60)
    response.raise_for_status()

    return response.json()


def fetch_emenda_detalhe(codigo: str) -> dict:
    """
    Fetch detailed information for a specific emenda.

    Args:
        codigo: Emenda code

    Returns:
        API response as dict
    """
    url = f"{API_BASE_URL}/emendas/{codigo}"

    headers = HEADERS.copy()
    headers["chave-api-dados"] = get_api_key()

    response = requests.get(url, headers=headers, timeout=60)
    response.raise_for_status()

    return response.json()


def fetch_pagamentos_emenda(emenda_codigo: str, pagina: int = 1) -> dict:
    """
    Fetch payments related to an emenda.

    Args:
        emenda_codigo: Emenda code
        pagina: Page number

    Returns:
        API response as dict
    """
    url = f"{API_BASE_URL}/emendas/{emenda_codigo}/documentos"
    params = {
        "pagina": pagina,
    }

    headers = HEADERS.copy()
    headers["chave-api-dados"] = get_api_key()

    response = requests.get(url, params=params, headers=headers, timeout=60)
    response.raise_for_status()

    return response.json()


def ingest_emendas_year(ano: int, bucket: str) -> dict:
    """
    Ingest all emendas for a given year.

    Args:
        ano: Year to ingest
        bucket: S3 bucket name

    Returns:
        Summary of ingestion
    """
    logger.info(f"Ingesting emendas for year {ano}")

    all_emendas = []
    pagina = 1
    total_pages = 1

    while pagina <= total_pages:
        try:
            data = fetch_emendas(ano, pagina)

            if isinstance(data, list):
                emendas = data
            else:
                emendas = data.get("dados", data.get("emendas", []))

            if not emendas:
                break

            all_emendas.extend(emendas)
            logger.info(f"Fetched page {pagina}, got {len(emendas)} emendas")

            # Check if there are more pages
            if len(emendas) < 500:
                break

            pagina += 1

        except requests.exceptions.HTTPError as e:
            if e.response.status_code == 404:
                logger.info(f"No more data at page {pagina}")
                break
            raise

    # Save to S3
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    key = f"raw/transparencia/emendas/ano={ano}/emendas_{timestamp}.json"

    upload_to_s3(all_emendas, bucket, key)

    return {
        "ano": ano,
        "total_emendas": len(all_emendas),
        "s3_key": key,
    }


def ingest_pagamentos(emendas: list, bucket: str) -> dict:
    """
    Ingest payments for a list of emendas.

    Args:
        emendas: List of emenda objects with 'codigo' field
        bucket: S3 bucket name

    Returns:
        Summary of ingestion
    """
    logger.info(f"Ingesting payments for {len(emendas)} emendas")

    all_pagamentos = []
    errors = []

    for emenda in emendas:
        codigo = emenda.get("codigo") or emenda.get("codigoEmenda")
        if not codigo:
            continue

        try:
            pagamentos = fetch_pagamentos_emenda(codigo)
            if pagamentos:
                for pag in pagamentos:
                    pag["emenda_codigo"] = codigo
                all_pagamentos.extend(pagamentos)
        except Exception as e:
            errors.append({"codigo": codigo, "error": str(e)})
            logger.warning(f"Error fetching payments for emenda {codigo}: {e}")

    # Save to S3
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    key = f"raw/transparencia/pagamentos/pagamentos_{timestamp}.json"

    upload_to_s3(all_pagamentos, bucket, key)

    return {
        "total_pagamentos": len(all_pagamentos),
        "errors": len(errors),
        "s3_key": key,
    }


def lambda_handler(event: dict, context: Any) -> dict:
    """
    Lambda handler for Portal da Transparência ingestion.

    Event parameters:
        - anos: List of years to fetch (default: current year)
        - include_pagamentos: Whether to fetch payments (default: False)

    Returns:
        Summary of ingestion results
    """
    logger.info(f"Starting Transparência ingestion with event: {event}")

    bucket = get_env("DATA_LAKE_BUCKET")

    # Get years to process
    current_year = datetime.now().year
    anos = event.get("anos", [current_year])
    if isinstance(anos, int):
        anos = [anos]

    include_pagamentos = event.get("include_pagamentos", False)

    results = {
        "source": "transparencia",
        "timestamp": datetime.utcnow().isoformat(),
        "emendas": [],
        "pagamentos": None,
    }

    all_emendas = []

    # Ingest emendas for each year
    for ano in anos:
        try:
            result = ingest_emendas_year(ano, bucket)
            results["emendas"].append(result)
            all_emendas.extend(result.get("emendas_data", []))
        except Exception as e:
            logger.error(f"Error ingesting emendas for year {ano}: {e}")
            results["emendas"].append({
                "ano": ano,
                "error": str(e),
            })

    # Optionally ingest payments
    if include_pagamentos and all_emendas:
        try:
            results["pagamentos"] = ingest_pagamentos(all_emendas, bucket)
        except Exception as e:
            logger.error(f"Error ingesting payments: {e}")
            results["pagamentos"] = {"error": str(e)}

    logger.info(f"Transparência ingestion completed: {results}")
    return results

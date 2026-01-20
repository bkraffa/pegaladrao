"""
Ingestor for Receita Federal CNPJ data.

Fetches:
- Empresas (estabelecimentos)
- Sócios (QSA - Quadro Societário e Administrativo)
- CNAEs
- Municípios
- Naturezas jurídicas

Data: https://dados.gov.br/dados/conjuntos-dados/cadastro-nacional-da-pessoa-juridica---cnpj

Note: The full CNPJ dataset is very large (~100GB compressed).
This ingestor can be configured to:
1. Download full dataset (for initial load)
2. Process specific files (for incremental updates)
3. Filter by UF/CNPJ list (for targeted queries)
"""

import io
import logging
import os
import zipfile
from datetime import datetime
from typing import Any, Iterator

import pandas as pd
import requests

from pegaladrao.utils import get_env, upload_to_s3, get_s3_client, chunked

logger = logging.getLogger()
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO"))

# Receita Federal data URLs
RECEITA_BASE_URL = "https://dadosabertos.rfb.gov.br/CNPJ"

# File patterns
FILE_PATTERNS = {
    "empresas": "Empresas{n}.zip",  # n = 0-9
    "estabelecimentos": "Estabelecimentos{n}.zip",  # n = 0-9
    "socios": "Socios{n}.zip",  # n = 0-9
    "cnaes": "Cnaes.zip",
    "municipios": "Municipios.zip",
    "naturezas": "Naturezas.zip",
    "qualificacoes": "Qualificacoes.zip",
    "paises": "Paises.zip",
}

# Column names for each file type
COLUMNS = {
    "empresas": [
        "cnpj_basico",
        "razao_social",
        "natureza_juridica",
        "qualificacao_responsavel",
        "capital_social",
        "porte_empresa",
        "ente_federativo_responsavel",
    ],
    "estabelecimentos": [
        "cnpj_basico",
        "cnpj_ordem",
        "cnpj_dv",
        "identificador_matriz_filial",
        "nome_fantasia",
        "situacao_cadastral",
        "data_situacao_cadastral",
        "motivo_situacao_cadastral",
        "nome_cidade_exterior",
        "pais",
        "data_inicio_atividade",
        "cnae_fiscal_principal",
        "cnae_fiscal_secundaria",
        "tipo_logradouro",
        "logradouro",
        "numero",
        "complemento",
        "bairro",
        "cep",
        "uf",
        "municipio",
        "ddd1",
        "telefone1",
        "ddd2",
        "telefone2",
        "ddd_fax",
        "fax",
        "correio_eletronico",
        "situacao_especial",
        "data_situacao_especial",
    ],
    "socios": [
        "cnpj_basico",
        "identificador_socio",
        "nome_socio_razao_social",
        "cpf_cnpj_socio",
        "qualificacao_socio",
        "data_entrada_sociedade",
        "pais",
        "representante_legal",
        "nome_representante",
        "qualificacao_representante",
        "faixa_etaria",
    ],
    "cnaes": [
        "codigo",
        "descricao",
    ],
    "municipios": [
        "codigo",
        "descricao",
    ],
    "naturezas": [
        "codigo",
        "descricao",
    ],
    "qualificacoes": [
        "codigo",
        "descricao",
    ],
}


def get_file_url(file_type: str, number: int = None) -> str:
    """
    Get URL for a specific file type.

    Args:
        file_type: Type of file (empresas, estabelecimentos, socios, etc.)
        number: File number for split files (0-9)

    Returns:
        Full URL to download
    """
    pattern = FILE_PATTERNS.get(file_type)
    if not pattern:
        raise ValueError(f"Unknown file type: {file_type}")

    if "{n}" in pattern:
        if number is None:
            raise ValueError(f"File type {file_type} requires a number")
        filename = pattern.format(n=number)
    else:
        filename = pattern

    return f"{RECEITA_BASE_URL}/{filename}"


def download_file(url: str, timeout: int = 600) -> bytes:
    """
    Download a file from URL.

    Args:
        url: URL to download
        timeout: Request timeout in seconds

    Returns:
        File content as bytes
    """
    logger.info(f"Downloading: {url}")
    response = requests.get(url, timeout=timeout, stream=True)
    response.raise_for_status()

    # Read in chunks to handle large files
    chunks = []
    for chunk in response.iter_content(chunk_size=8192):
        chunks.append(chunk)

    return b"".join(chunks)


def read_csv_from_zip(
    zip_content: bytes,
    columns: list[str],
    encoding: str = "latin-1",
    chunksize: int = 100000,
) -> Iterator[pd.DataFrame]:
    """
    Read CSV files from a ZIP archive in chunks.

    Args:
        zip_content: ZIP file content
        columns: Column names
        encoding: File encoding
        chunksize: Number of rows per chunk

    Yields:
        DataFrame chunks
    """
    with zipfile.ZipFile(io.BytesIO(zip_content)) as zf:
        for name in zf.namelist():
            if name.endswith((".csv", ".CSV")) or "." not in name:
                logger.info(f"Reading {name}")
                with zf.open(name) as f:
                    for chunk in pd.read_csv(
                        f,
                        encoding=encoding,
                        sep=";",
                        header=None,
                        names=columns,
                        dtype=str,
                        chunksize=chunksize,
                        low_memory=False,
                    ):
                        yield chunk


def process_estabelecimentos(df: pd.DataFrame) -> pd.DataFrame:
    """
    Process estabelecimentos data.

    Args:
        df: Raw estabelecimentos DataFrame

    Returns:
        Processed DataFrame
    """
    # Build full CNPJ
    df["cnpj"] = df["cnpj_basico"] + df["cnpj_ordem"] + df["cnpj_dv"]

    # Convert dates
    df["data_abertura"] = pd.to_datetime(df["data_inicio_atividade"], format="%Y%m%d", errors="coerce")
    df["data_situacao"] = pd.to_datetime(df["data_situacao_cadastral"], format="%Y%m%d", errors="coerce")

    # Map situacao cadastral
    situacao_map = {
        "01": "NULA",
        "02": "ATIVA",
        "03": "SUSPENSA",
        "04": "INAPTA",
        "08": "BAIXADA",
    }
    df["situacao"] = df["situacao_cadastral"].map(situacao_map).fillna("DESCONHECIDA")

    return df


def process_socios(df: pd.DataFrame) -> pd.DataFrame:
    """
    Process sócios data.

    Args:
        df: Raw sócios DataFrame

    Returns:
        Processed DataFrame
    """
    # Mask CPF for privacy (keep only middle digits)
    def mask_cpf(cpf):
        if pd.isna(cpf) or len(str(cpf)) != 11:
            return None
        cpf = str(cpf).zfill(11)
        return f"***{cpf[3:9]}**"

    df["cpf_masked"] = df["cpf_cnpj_socio"].apply(
        lambda x: mask_cpf(x) if str(x).isdigit() and len(str(x)) <= 11 else x
    )

    # Convert date
    df["data_entrada"] = pd.to_datetime(df["data_entrada_sociedade"], format="%Y%m%d", errors="coerce")

    return df


def ingest_reference_tables(bucket: str) -> dict:
    """
    Ingest reference tables (CNAEs, municípios, naturezas, qualificações).

    Args:
        bucket: S3 bucket name

    Returns:
        Summary of ingestion
    """
    results = {}
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")

    for file_type in ["cnaes", "municipios", "naturezas", "qualificacoes"]:
        try:
            url = get_file_url(file_type)
            content = download_file(url)

            all_records = []
            for chunk in read_csv_from_zip(content, COLUMNS[file_type]):
                records = chunk.to_dict(orient="records")
                all_records.extend(records)

            key = f"raw/receita/{file_type}/{file_type}_{timestamp}.json"
            upload_to_s3(all_records, bucket, key)

            results[file_type] = {
                "total": len(all_records),
                "s3_key": key,
            }
            logger.info(f"Ingested {len(all_records)} {file_type}")

        except Exception as e:
            logger.error(f"Error ingesting {file_type}: {e}")
            results[file_type] = {"error": str(e)}

    return results


def ingest_estabelecimentos(bucket: str, file_numbers: list[int] = None) -> dict:
    """
    Ingest estabelecimentos (companies) data.

    Args:
        bucket: S3 bucket name
        file_numbers: List of file numbers to process (0-9), or None for all

    Returns:
        Summary of ingestion
    """
    if file_numbers is None:
        file_numbers = list(range(10))

    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    total_records = 0
    results = {"files": []}

    for num in file_numbers:
        try:
            url = get_file_url("estabelecimentos", num)
            content = download_file(url)

            file_records = []
            for chunk in read_csv_from_zip(content, COLUMNS["estabelecimentos"]):
                processed = process_estabelecimentos(chunk)
                # Select only needed columns for storage
                selected = processed[[
                    "cnpj", "cnpj_basico", "razao_social" if "razao_social" in processed.columns else "nome_fantasia",
                    "nome_fantasia", "situacao", "data_abertura",
                    "cnae_fiscal_principal", "uf", "municipio", "cep"
                ]].copy()
                if "razao_social" not in selected.columns:
                    selected["razao_social"] = selected["nome_fantasia"]
                file_records.extend(selected.to_dict(orient="records"))

            key = f"raw/receita/estabelecimentos/estabelecimentos_{num}_{timestamp}.json"
            upload_to_s3(file_records, bucket, key)

            results["files"].append({
                "number": num,
                "total": len(file_records),
                "s3_key": key,
            })
            total_records += len(file_records)
            logger.info(f"Ingested {len(file_records)} estabelecimentos from file {num}")

        except Exception as e:
            logger.error(f"Error ingesting estabelecimentos file {num}: {e}")
            results["files"].append({
                "number": num,
                "error": str(e),
            })

    results["total"] = total_records
    return results


def ingest_socios(bucket: str, file_numbers: list[int] = None) -> dict:
    """
    Ingest sócios (partners/shareholders) data.

    Args:
        bucket: S3 bucket name
        file_numbers: List of file numbers to process (0-9), or None for all

    Returns:
        Summary of ingestion
    """
    if file_numbers is None:
        file_numbers = list(range(10))

    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    total_records = 0
    results = {"files": []}

    for num in file_numbers:
        try:
            url = get_file_url("socios", num)
            content = download_file(url)

            file_records = []
            for chunk in read_csv_from_zip(content, COLUMNS["socios"]):
                processed = process_socios(chunk)
                # Select only needed columns
                selected = processed[[
                    "cnpj_basico", "identificador_socio", "nome_socio_razao_social",
                    "cpf_masked", "qualificacao_socio", "data_entrada"
                ]].copy()
                file_records.extend(selected.to_dict(orient="records"))

            key = f"raw/receita/socios/socios_{num}_{timestamp}.json"
            upload_to_s3(file_records, bucket, key)

            results["files"].append({
                "number": num,
                "total": len(file_records),
                "s3_key": key,
            })
            total_records += len(file_records)
            logger.info(f"Ingested {len(file_records)} socios from file {num}")

        except Exception as e:
            logger.error(f"Error ingesting socios file {num}: {e}")
            results["files"].append({
                "number": num,
                "error": str(e),
            })

    results["total"] = total_records
    return results


def lambda_handler(event: dict, context: Any) -> dict:
    """
    Lambda handler for Receita Federal CNPJ data ingestion.

    Event parameters:
        - mode: "full", "reference", "estabelecimentos", "socios"
        - file_numbers: List of file numbers (0-9) for split files

    Returns:
        Summary of ingestion results
    """
    logger.info(f"Starting Receita Federal ingestion with event: {event}")

    bucket = get_env("DATA_LAKE_BUCKET")

    mode = event.get("mode", "reference")
    file_numbers = event.get("file_numbers")

    results = {
        "source": "receita",
        "timestamp": datetime.utcnow().isoformat(),
        "mode": mode,
    }

    if mode == "reference":
        # Only ingest reference tables (small files)
        results["reference"] = ingest_reference_tables(bucket)

    elif mode == "estabelecimentos":
        # Ingest estabelecimentos (can be run in parallel per file)
        results["estabelecimentos"] = ingest_estabelecimentos(bucket, file_numbers)

    elif mode == "socios":
        # Ingest sócios (can be run in parallel per file)
        results["socios"] = ingest_socios(bucket, file_numbers)

    elif mode == "full":
        # Full ingestion (reference + all data files)
        # Warning: This is very resource-intensive
        results["reference"] = ingest_reference_tables(bucket)
        results["estabelecimentos"] = ingest_estabelecimentos(bucket)
        results["socios"] = ingest_socios(bucket)

    else:
        results["error"] = f"Unknown mode: {mode}"

    logger.info(f"Receita Federal ingestion completed")
    return results

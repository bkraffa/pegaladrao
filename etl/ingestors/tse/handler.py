"""
Ingestor for TSE (Tribunal Superior Eleitoral) data.

Fetches:
- Candidatos
- Doações de campanha
- Receitas e despesas eleitorais

Data: https://dadosabertos.tse.jus.br/
"""

import io
import logging
import os
import zipfile
from datetime import datetime
from typing import Any

import pandas as pd
import requests

from pegaladrao.utils import get_env, upload_to_s3

logger = logging.getLogger()
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO"))

# TSE Data URLs
TSE_BASE_URL = "https://cdn.tse.jus.br/estatistica/sead/odsele"

# File patterns by election year
FILE_PATTERNS = {
    "candidatos": "consulta_cand/consulta_cand_{ano}.zip",
    "receitas": "prestacao_contas/prestacao_de_contas_eleitorais_candidatos_{ano}.zip",
    "doacoes": "prestacao_contas/receitas_candidatos_{ano}.zip",
}


def download_tse_file(ano: int, tipo: str) -> bytes:
    """
    Download a TSE data file.

    Args:
        ano: Election year
        tipo: Type of data (candidatos, receitas, doacoes)

    Returns:
        File content as bytes
    """
    pattern = FILE_PATTERNS.get(tipo)
    if not pattern:
        raise ValueError(f"Unknown data type: {tipo}")

    url = f"{TSE_BASE_URL}/{pattern.format(ano=ano)}"
    logger.info(f"Downloading TSE file: {url}")

    response = requests.get(url, timeout=300)
    response.raise_for_status()

    return response.content


def extract_csv_from_zip(zip_content: bytes, encoding: str = "latin-1") -> list[pd.DataFrame]:
    """
    Extract and read CSV files from a ZIP archive.

    Args:
        zip_content: ZIP file content as bytes
        encoding: CSV file encoding

    Returns:
        List of DataFrames
    """
    dfs = []

    with zipfile.ZipFile(io.BytesIO(zip_content)) as zf:
        for name in zf.namelist():
            if name.endswith(".csv"):
                logger.info(f"Extracting {name}")
                with zf.open(name) as f:
                    try:
                        df = pd.read_csv(
                            f,
                            encoding=encoding,
                            sep=";",
                            dtype=str,
                            low_memory=False,
                        )
                        df["_source_file"] = name
                        dfs.append(df)
                    except Exception as e:
                        logger.warning(f"Error reading {name}: {e}")

    return dfs


def process_candidatos(dfs: list[pd.DataFrame], ano: int) -> list[dict]:
    """
    Process candidatos data.

    Args:
        dfs: List of DataFrames with candidato data
        ano: Election year

    Returns:
        List of candidato records
    """
    if not dfs:
        return []

    df = pd.concat(dfs, ignore_index=True)

    # Select relevant columns (column names vary by year)
    columns_map = {
        "SQ_CANDIDATO": "id",
        "NM_CANDIDATO": "nome",
        "NM_URNA_CANDIDATO": "nome_urna",
        "NR_CPF_CANDIDATO": "cpf",
        "SG_PARTIDO": "partido",
        "SG_UF": "uf",
        "DS_CARGO": "cargo",
        "NM_MUNICIPIO_NASCIMENTO": "municipio_nascimento",
        "DS_SITUACAO_CANDIDATURA": "situacao",
        "DS_SIT_TOT_TURNO": "resultado",
    }

    # Find available columns
    available_cols = {k: v for k, v in columns_map.items() if k in df.columns}

    df_selected = df[list(available_cols.keys())].copy()
    df_selected.columns = [available_cols[c] for c in df_selected.columns]

    df_selected["ano_eleicao"] = ano

    # Filter only congressional candidates
    if "cargo" in df_selected.columns:
        cargos_interesse = ["DEPUTADO FEDERAL", "SENADOR", "DEPUTADO ESTADUAL", "DEPUTADO DISTRITAL"]
        df_selected = df_selected[df_selected["cargo"].str.upper().isin(cargos_interesse)]

    records = df_selected.to_dict(orient="records")
    logger.info(f"Processed {len(records)} candidatos for {ano}")

    return records


def process_doacoes(dfs: list[pd.DataFrame], ano: int) -> list[dict]:
    """
    Process campaign donations data.

    Args:
        dfs: List of DataFrames with donation data
        ano: Election year

    Returns:
        List of donation records
    """
    if not dfs:
        return []

    df = pd.concat(dfs, ignore_index=True)

    # Column mapping (varies by year)
    columns_map = {
        "SQ_CANDIDATO": "receptor_id",
        "NM_CANDIDATO": "receptor_nome",
        "SG_PARTIDO": "partido",
        "SG_UF": "uf",
        "DS_CARGO": "cargo",
        "NR_CPF_CNPJ_DOADOR": "doador_cpf_cnpj",
        "NM_DOADOR": "doador_nome",
        "DS_ORIGEM_RECEITA": "origem",
        "DS_FONTE_RECEITA": "fonte",
        "VR_RECEITA": "valor",
        "DT_RECEITA": "data",
    }

    available_cols = {k: v for k, v in columns_map.items() if k in df.columns}

    if not available_cols:
        logger.warning("No matching columns found in donations data")
        return []

    df_selected = df[list(available_cols.keys())].copy()
    df_selected.columns = [available_cols[c] for c in df_selected.columns]

    df_selected["ano_eleicao"] = ano

    # Convert valor to float
    if "valor" in df_selected.columns:
        df_selected["valor"] = (
            df_selected["valor"]
            .str.replace(",", ".")
            .str.replace(r"[^\d.]", "", regex=True)
            .astype(float)
        )

    # Filter only congressional candidates
    if "cargo" in df_selected.columns:
        cargos_interesse = ["DEPUTADO FEDERAL", "SENADOR", "DEPUTADO ESTADUAL", "DEPUTADO DISTRITAL"]
        df_selected = df_selected[df_selected["cargo"].str.upper().isin(cargos_interesse)]

    records = df_selected.to_dict(orient="records")
    logger.info(f"Processed {len(records)} donations for {ano}")

    return records


def ingest_candidatos(anos: list[int], bucket: str) -> dict:
    """
    Ingest candidatos data for given years.

    Args:
        anos: List of election years
        bucket: S3 bucket name

    Returns:
        Summary of ingestion
    """
    all_candidatos = []

    for ano in anos:
        try:
            zip_content = download_tse_file(ano, "candidatos")
            dfs = extract_csv_from_zip(zip_content)
            candidatos = process_candidatos(dfs, ano)
            all_candidatos.extend(candidatos)
        except requests.exceptions.HTTPError as e:
            if e.response.status_code == 404:
                logger.warning(f"No candidatos data found for {ano}")
            else:
                raise
        except Exception as e:
            logger.error(f"Error processing candidatos for {ano}: {e}")

    if not all_candidatos:
        return {"total": 0, "error": "No data found"}

    # Save to S3
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    key = f"raw/tse/candidatos/candidatos_{timestamp}.json"

    upload_to_s3(all_candidatos, bucket, key)

    return {
        "total": len(all_candidatos),
        "anos": anos,
        "s3_key": key,
    }


def ingest_doacoes(anos: list[int], bucket: str) -> dict:
    """
    Ingest campaign donations data for given years.

    Args:
        anos: List of election years
        bucket: S3 bucket name

    Returns:
        Summary of ingestion
    """
    all_doacoes = []

    for ano in anos:
        try:
            zip_content = download_tse_file(ano, "receitas")
            dfs = extract_csv_from_zip(zip_content)
            doacoes = process_doacoes(dfs, ano)
            all_doacoes.extend(doacoes)
        except requests.exceptions.HTTPError as e:
            if e.response.status_code == 404:
                logger.warning(f"No donations data found for {ano}")
            else:
                raise
        except Exception as e:
            logger.error(f"Error processing donations for {ano}: {e}")

    if not all_doacoes:
        return {"total": 0, "error": "No data found"}

    # Save to S3
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    key = f"raw/tse/doacoes/doacoes_{timestamp}.json"

    upload_to_s3(all_doacoes, bucket, key)

    return {
        "total": len(all_doacoes),
        "anos": anos,
        "s3_key": key,
    }


def lambda_handler(event: dict, context: Any) -> dict:
    """
    Lambda handler for TSE data ingestion.

    Event parameters:
        - anos: List of election years (default: last 3 elections)
        - include_candidatos: Whether to fetch candidatos (default: True)
        - include_doacoes: Whether to fetch donations (default: True)

    Returns:
        Summary of ingestion results
    """
    logger.info(f"Starting TSE ingestion with event: {event}")

    bucket = get_env("DATA_LAKE_BUCKET")

    # Default to last 3 federal elections
    default_anos = [2022, 2018, 2014]
    anos = event.get("anos", default_anos)
    include_candidatos = event.get("include_candidatos", True)
    include_doacoes = event.get("include_doacoes", True)

    results = {
        "source": "tse",
        "timestamp": datetime.utcnow().isoformat(),
        "candidatos": None,
        "doacoes": None,
    }

    if include_candidatos:
        try:
            results["candidatos"] = ingest_candidatos(anos, bucket)
        except Exception as e:
            logger.error(f"Error ingesting candidatos: {e}")
            results["candidatos"] = {"error": str(e)}

    if include_doacoes:
        try:
            results["doacoes"] = ingest_doacoes(anos, bucket)
        except Exception as e:
            logger.error(f"Error ingesting doacoes: {e}")
            results["doacoes"] = {"error": str(e)}

    logger.info(f"TSE ingestion completed: {results}")
    return results

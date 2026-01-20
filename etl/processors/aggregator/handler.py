"""
Aggregator processor - computes aggregations and statistics.

Computes:
- Totals by parlamentar
- Totals by empresa
- Totals by municipio
- Distribution statistics
"""

import json
import logging
import os
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from typing import Any

import pandas as pd

from pegaladrao.utils import (
    get_env,
    get_s3_client,
    download_from_s3,
    list_s3_objects,
    upload_to_s3,
    batch_write_dynamodb,
)

logger = logging.getLogger()
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO"))


def aggregate_by_parlamentar(bucket: str) -> dict:
    """
    Compute aggregations per parlamentar.

    Args:
        bucket: S3 bucket name

    Returns:
        Summary of aggregation
    """
    logger.info("Aggregating by parlamentar")

    # Load emendas
    emendas = []
    for obj in list_s3_objects(bucket, "processed/emendas/"):
        if obj["Key"].endswith(".json"):
            content = download_from_s3(bucket, obj["Key"])
            emendas.extend(json.loads(content))

    if not emendas:
        return {"total": 0}

    df = pd.DataFrame(emendas)

    # Convert values to float for aggregation
    for col in ["valor_empenhado", "valor_liquidado", "valor_pago"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)

    # Aggregate
    agg = df.groupby("autor_id").agg({
        "id": "count",
        "valor_empenhado": "sum",
        "valor_liquidado": "sum",
        "valor_pago": "sum",
        "autor_nome": "first",
        "partido": "first",
        "uf": "first",
    }).reset_index()

    agg.columns = [
        "parlamentar_id", "qtd_emendas", "valor_empenhado_total",
        "valor_liquidado_total", "valor_pago_total", "nome", "partido", "uf"
    ]

    # Add year breakdown
    year_agg = df.groupby(["autor_id", "ano"])["valor_empenhado"].sum().reset_index()
    year_dict = year_agg.groupby("autor_id").apply(
        lambda x: dict(zip(x["ano"].astype(str), x["valor_empenhado"]))
    ).to_dict()
    agg["valores_por_ano"] = agg["parlamentar_id"].map(year_dict)

    # Add tipo breakdown
    tipo_agg = df.groupby(["autor_id", "tipo"])["valor_empenhado"].sum().reset_index()
    tipo_dict = tipo_agg.groupby("autor_id").apply(
        lambda x: dict(zip(x["tipo"], x["valor_empenhado"]))
    ).to_dict()
    agg["valores_por_tipo"] = agg["parlamentar_id"].map(tipo_dict)

    # Compute statistics
    agg["media_emenda"] = agg["valor_empenhado_total"] / agg["qtd_emendas"]
    agg["pct_liquidado"] = (agg["valor_liquidado_total"] / agg["valor_empenhado_total"] * 100).fillna(0)
    agg["pct_pago"] = (agg["valor_pago_total"] / agg["valor_empenhado_total"] * 100).fillna(0)

    # Ranking
    agg["rank_valor"] = agg["valor_empenhado_total"].rank(ascending=False)
    agg["rank_qtd"] = agg["qtd_emendas"].rank(ascending=False)

    records = agg.to_dict(orient="records")

    # Save
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    key = f"curated/agregados/parlamentares/agregado_{timestamp}.json"
    upload_to_s3(records, bucket, key)

    return {
        "total": len(records),
        "s3_key": key,
    }


def aggregate_by_empresa(bucket: str, table_name: str) -> dict:
    """
    Compute aggregations per empresa (beneficiária).

    Args:
        bucket: S3 bucket name
        table_name: DynamoDB table name

    Returns:
        Summary of aggregation
    """
    logger.info("Aggregating by empresa")

    # Load pagamentos (if available) or use emendas
    pagamentos = []
    for obj in list_s3_objects(bucket, "raw/transparencia/pagamentos/"):
        if obj["Key"].endswith(".json"):
            content = download_from_s3(bucket, obj["Key"])
            pagamentos.extend(json.loads(content))

    if not pagamentos:
        logger.info("No pagamentos found, using mock aggregation")
        return {"total": 0, "note": "No pagamento data available"}

    df = pd.DataFrame(pagamentos)

    # Normalize CNPJ
    if "cnpjFavorecido" in df.columns:
        df["cnpj"] = df["cnpjFavorecido"].str.replace(r"\D", "", regex=True).str.zfill(14)
    elif "empresa_cnpj" in df.columns:
        df["cnpj"] = df["empresa_cnpj"].str.replace(r"\D", "", regex=True).str.zfill(14)

    # Convert value
    if "valor" in df.columns:
        df["valor"] = pd.to_numeric(df["valor"], errors="coerce").fillna(0)

    # Aggregate
    agg = df.groupby("cnpj").agg({
        "valor": ["sum", "count", "mean"],
        "emenda_codigo": pd.Series.nunique,
    }).reset_index()
    agg.columns = ["cnpj", "valor_total", "qtd_pagamentos", "valor_medio", "qtd_emendas"]

    # Load empresa info
    empresas = {}
    for obj in list_s3_objects(bucket, "processed/empresas/"):
        if obj["Key"].endswith(".json"):
            content = download_from_s3(bucket, obj["Key"])
            for emp in json.loads(content):
                empresas[emp.get("cnpj", "")] = emp

    # Enrich with empresa info
    agg["razao_social"] = agg["cnpj"].map(lambda x: empresas.get(x, {}).get("razao_social"))
    agg["uf"] = agg["cnpj"].map(lambda x: empresas.get(x, {}).get("uf"))
    agg["data_abertura"] = agg["cnpj"].map(lambda x: empresas.get(x, {}).get("data_abertura"))
    agg["cnae_principal"] = agg["cnpj"].map(lambda x: empresas.get(x, {}).get("cnae_principal"))

    # Ranking
    agg["rank_valor"] = agg["valor_total"].rank(ascending=False)

    records = agg.to_dict(orient="records")

    # Save
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    key = f"curated/agregados/empresas/agregado_{timestamp}.json"
    upload_to_s3(records, bucket, key)

    return {
        "total": len(records),
        "s3_key": key,
    }


def aggregate_by_municipio(bucket: str) -> dict:
    """
    Compute aggregations per municipio.

    Args:
        bucket: S3 bucket name

    Returns:
        Summary of aggregation
    """
    logger.info("Aggregating by municipio")

    # Load emendas
    emendas = []
    for obj in list_s3_objects(bucket, "processed/emendas/"):
        if obj["Key"].endswith(".json"):
            content = download_from_s3(bucket, obj["Key"])
            emendas.extend(json.loads(content))

    if not emendas:
        return {"total": 0}

    df = pd.DataFrame(emendas)

    # Convert values
    df["valor_empenhado"] = pd.to_numeric(df["valor_empenhado"], errors="coerce").fillna(0)

    # Aggregate by municipio
    df_mun = df[df["municipio_ibge"].notna()]

    if df_mun.empty:
        return {"total": 0, "note": "No municipio data in emendas"}

    agg = df_mun.groupby("municipio_ibge").agg({
        "id": "count",
        "valor_empenhado": "sum",
        "municipio_destino": "first",
        "autor_id": pd.Series.nunique,
        "partido": pd.Series.nunique,
    }).reset_index()

    agg.columns = [
        "ibge_code", "qtd_emendas", "valor_total", "municipio_nome",
        "qtd_parlamentares", "qtd_partidos"
    ]

    # Load municipio info for per capita calculation
    municipios = {}
    for obj in list_s3_objects(bucket, "processed/municipios/"):
        if obj["Key"].endswith(".json"):
            content = download_from_s3(bucket, obj["Key"])
            for mun in json.loads(content):
                municipios[mun.get("ibge_code", "")] = mun

    # Enrich
    agg["uf"] = agg["ibge_code"].map(lambda x: municipios.get(str(x), {}).get("uf"))
    agg["populacao"] = agg["ibge_code"].map(lambda x: municipios.get(str(x), {}).get("populacao"))
    agg["valor_per_capita"] = agg.apply(
        lambda x: x["valor_total"] / x["populacao"] if x.get("populacao") else None,
        axis=1
    )

    # Rankings
    agg["rank_valor_total"] = agg["valor_total"].rank(ascending=False)
    agg["rank_valor_per_capita"] = agg["valor_per_capita"].rank(ascending=False, na_option="bottom")

    records = agg.to_dict(orient="records")

    # Save
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    key = f"curated/agregados/municipios/agregado_{timestamp}.json"
    upload_to_s3(records, bucket, key)

    return {
        "total": len(records),
        "s3_key": key,
    }


def compute_global_stats(bucket: str) -> dict:
    """
    Compute global statistics for the dashboard.

    Args:
        bucket: S3 bucket name

    Returns:
        Global stats dict
    """
    logger.info("Computing global statistics")

    stats = {
        "timestamp": datetime.utcnow().isoformat(),
        "emendas": {},
        "parlamentares": {},
        "empresas": {},
        "municipios": {},
    }

    # Emendas stats
    emendas = []
    for obj in list_s3_objects(bucket, "processed/emendas/"):
        if obj["Key"].endswith(".json"):
            content = download_from_s3(bucket, obj["Key"])
            emendas.extend(json.loads(content))

    if emendas:
        df = pd.DataFrame(emendas)
        df["valor_empenhado"] = pd.to_numeric(df["valor_empenhado"], errors="coerce").fillna(0)

        stats["emendas"] = {
            "total": len(emendas),
            "valor_total": float(df["valor_empenhado"].sum()),
            "valor_medio": float(df["valor_empenhado"].mean()),
            "por_ano": df.groupby("ano")["valor_empenhado"].sum().to_dict(),
            "por_tipo": df.groupby("tipo")["valor_empenhado"].sum().to_dict(),
            "por_uf": df.groupby("uf")["valor_empenhado"].sum().to_dict(),
            "por_partido": df.groupby("partido")["valor_empenhado"].sum().to_dict(),
        }

    # Parlamentares stats
    parlamentares = []
    for obj in list_s3_objects(bucket, "processed/parlamentares/"):
        if obj["Key"].endswith(".json"):
            content = download_from_s3(bucket, obj["Key"])
            parlamentares.extend(json.loads(content))

    if parlamentares:
        df_parl = pd.DataFrame(parlamentares)
        stats["parlamentares"] = {
            "total": len(parlamentares),
            "por_partido": df_parl.groupby("partido").size().to_dict(),
            "por_uf": df_parl.groupby("uf").size().to_dict(),
            "por_cargo": df_parl.groupby("cargo").size().to_dict(),
        }

    # Municipios stats
    municipios = []
    for obj in list_s3_objects(bucket, "processed/municipios/"):
        if obj["Key"].endswith(".json"):
            content = download_from_s3(bucket, obj["Key"])
            municipios.extend(json.loads(content))

    if municipios:
        stats["municipios"] = {
            "total": len(municipios),
        }

    # Save
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    key = f"curated/stats/global_stats_{timestamp}.json"
    upload_to_s3(stats, bucket, key)

    return stats


def lambda_handler(event: dict, context: Any) -> dict:
    """
    Lambda handler for aggregation.

    Event parameters:
        - aggregations: List of aggregations to compute (default: all)
                       Options: parlamentares, empresas, municipios, global

    Returns:
        Summary of aggregation results
    """
    logger.info(f"Starting aggregation with event: {event}")

    bucket = get_env("DATA_LAKE_BUCKET")
    table_name = get_env("GRAPH_TABLE")

    aggregations = event.get("aggregations", ["parlamentares", "empresas", "municipios", "global"])

    results = {
        "timestamp": datetime.utcnow().isoformat(),
    }

    aggregators = {
        "parlamentares": lambda: aggregate_by_parlamentar(bucket),
        "empresas": lambda: aggregate_by_empresa(bucket, table_name),
        "municipios": lambda: aggregate_by_municipio(bucket),
        "global": lambda: compute_global_stats(bucket),
    }

    for agg_type in aggregations:
        if agg_type in aggregators:
            try:
                results[agg_type] = aggregators[agg_type]()
            except Exception as e:
                logger.error(f"Error computing {agg_type} aggregation: {e}")
                results[agg_type] = {"error": str(e)}

    logger.info(f"Aggregation completed: {results}")
    return results

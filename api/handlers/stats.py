"""
Stats API handler - get aggregated statistics.
"""

import json
import logging
import os
from typing import Any
from decimal import Decimal

import boto3

logger = logging.getLogger()
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO"))


class DecimalEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, Decimal):
            return float(obj)
        return super().default(obj)


def get_s3_client():
    return boto3.client("s3")


def get_latest_stats(bucket: str) -> dict:
    """
    Get the latest global statistics from S3.

    Args:
        bucket: S3 bucket name

    Returns:
        Statistics dict
    """
    s3 = get_s3_client()

    # List stats files and get the most recent
    prefix = "curated/stats/"
    response = s3.list_objects_v2(Bucket=bucket, Prefix=prefix)

    if "Contents" not in response:
        return {}

    # Get most recent file
    files = sorted(
        [obj for obj in response["Contents"] if obj["Key"].endswith(".json")],
        key=lambda x: x["LastModified"],
        reverse=True,
    )

    if not files:
        return {}

    latest_key = files[0]["Key"]
    response = s3.get_object(Bucket=bucket, Key=latest_key)
    content = response["Body"].read().decode("utf-8")

    return json.loads(content)


def get_dashboard_stats(bucket: str) -> dict:
    """
    Get statistics for the dashboard.

    Args:
        bucket: S3 bucket name

    Returns:
        Dashboard statistics
    """
    stats = get_latest_stats(bucket)

    # Format for dashboard
    emendas = stats.get("emendas", {})
    parlamentares = stats.get("parlamentares", {})

    dashboard = {
        "resumo": {
            "total_emendas": emendas.get("total", 0),
            "valor_total": emendas.get("valor_total", 0),
            "total_parlamentares": parlamentares.get("total", 0),
            "total_municipios": stats.get("municipios", {}).get("total", 0),
        },
        "emendas_por_ano": emendas.get("por_ano", {}),
        "emendas_por_tipo": emendas.get("por_tipo", {}),
        "emendas_por_partido": emendas.get("por_partido", {}),
        "emendas_por_uf": emendas.get("por_uf", {}),
        "parlamentares_por_partido": parlamentares.get("por_partido", {}),
        "parlamentares_por_uf": parlamentares.get("por_uf", {}),
        "timestamp": stats.get("timestamp"),
    }

    return dashboard


def get_stats_by_uf(bucket: str, uf: str) -> dict:
    """
    Get statistics for a specific UF.

    Args:
        bucket: S3 bucket name
        uf: UF code

    Returns:
        UF statistics
    """
    stats = get_latest_stats(bucket)
    emendas = stats.get("emendas", {})

    valor_uf = emendas.get("por_uf", {}).get(uf, 0)
    total_valor = emendas.get("valor_total", 1)

    return {
        "uf": uf,
        "valor_emendas": valor_uf,
        "percentual_total": (valor_uf / total_valor * 100) if total_valor else 0,
    }


def get_stats_by_partido(bucket: str, partido: str) -> dict:
    """
    Get statistics for a specific partido.

    Args:
        bucket: S3 bucket name
        partido: Partido sigla

    Returns:
        Partido statistics
    """
    stats = get_latest_stats(bucket)
    emendas = stats.get("emendas", {})
    parlamentares = stats.get("parlamentares", {})

    valor_partido = emendas.get("por_partido", {}).get(partido, 0)
    qtd_parlamentares = parlamentares.get("por_partido", {}).get(partido, 0)
    total_valor = emendas.get("valor_total", 1)

    return {
        "partido": partido,
        "valor_emendas": valor_partido,
        "percentual_total": (valor_partido / total_valor * 100) if total_valor else 0,
        "quantidade_parlamentares": qtd_parlamentares,
        "media_por_parlamentar": (valor_partido / qtd_parlamentares) if qtd_parlamentares else 0,
    }


def lambda_handler(event: dict, context: Any) -> dict:
    """
    Lambda handler for stats endpoints.

    Endpoints:
        - GET /stats - Get dashboard statistics
        - GET /stats/uf/{uf} - Get UF statistics
        - GET /stats/partido/{partido} - Get partido statistics

    Returns:
        API Gateway response
    """
    logger.info(f"Stats request: {event}")

    try:
        path = event.get("path", "")
        path_params = event.get("pathParameters") or {}

        bucket = os.environ.get("DATA_LAKE_BUCKET", "pegaladrao-data")

        # UF stats
        uf = path_params.get("uf")
        if uf:
            data = get_stats_by_uf(bucket, uf.upper())
            return {
                "statusCode": 200,
                "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
                "body": json.dumps(data, cls=DecimalEncoder),
            }

        # Partido stats
        partido = path_params.get("partido")
        if partido:
            data = get_stats_by_partido(bucket, partido.upper())
            return {
                "statusCode": 200,
                "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
                "body": json.dumps(data, cls=DecimalEncoder),
            }

        # Dashboard stats
        data = get_dashboard_stats(bucket)
        return {
            "statusCode": 200,
            "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
            "body": json.dumps(data, cls=DecimalEncoder),
        }

    except Exception as e:
        logger.error(f"Stats API error: {e}")
        return {
            "statusCode": 500,
            "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
            "body": json.dumps({"error": str(e)}),
        }

"""
Ranking API handler - get risk rankings.
"""

import json
import logging
import os
from typing import Any
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key

logger = logging.getLogger()
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO"))


class DecimalEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, Decimal):
            return float(obj)
        return super().default(obj)


def get_table():
    dynamodb = boto3.resource("dynamodb")
    return dynamodb.Table(os.environ.get("GRAPH_TABLE", "pegaladrao-graph"))


def get_s3_client():
    return boto3.client("s3")


def get_ranking_parlamentares(
    limit: int = 50,
    offset: int = 0,
    partido: str = None,
    uf: str = None,
    risk_level: str = None,
) -> dict:
    """
    Get parlamentar ranking by risk score.

    Args:
        limit: Maximum results
        offset: Pagination offset
        partido: Filter by partido
        uf: Filter by UF
        risk_level: Filter by risk level

    Returns:
        Ranking data
    """
    table = get_table()

    # Query using ScoreIndex for sorted results
    response = table.query(
        IndexName="ScoreIndex",
        KeyConditionExpression=Key("entity_type").eq("PARLAMENTAR"),
        ScanIndexForward=False,  # Descending order
        Limit=limit + offset + 100,  # Extra for filtering
    )

    items = []
    for item in response.get("Items", []):
        # Apply filters
        if partido and item.get("partido") != partido:
            continue
        if uf and item.get("uf") != uf:
            continue
        if risk_level and item.get("risk_level") != risk_level:
            continue

        items.append({
            "id": item.get("PK", "").replace("PARLAMENTAR#", ""),
            "nome": item.get("nome"),
            "partido": item.get("partido"),
            "uf": item.get("uf"),
            "cargo": item.get("cargo"),
            "foto_url": item.get("foto_url"),
            "risk_score": item.get("risk_score"),
            "risk_level": item.get("risk_level"),
            "alerts": item.get("alerts", []),
        })

    # Paginate
    total = len(items)
    items = items[offset:offset + limit]

    return {
        "total": total,
        "offset": offset,
        "limit": limit,
        "ranking": items,
    }


def get_ranking_empresas(
    limit: int = 50,
    offset: int = 0,
    uf: str = None,
    risk_level: str = None,
) -> dict:
    """
    Get empresa ranking by risk score.

    Args:
        limit: Maximum results
        offset: Pagination offset
        uf: Filter by UF
        risk_level: Filter by risk level

    Returns:
        Ranking data
    """
    table = get_table()

    response = table.query(
        IndexName="ScoreIndex",
        KeyConditionExpression=Key("entity_type").eq("EMPRESA"),
        ScanIndexForward=False,
        Limit=limit + offset + 100,
    )

    items = []
    for item in response.get("Items", []):
        # Apply filters
        if uf and item.get("uf") != uf:
            continue
        if risk_level and item.get("risk_level") != risk_level:
            continue

        items.append({
            "cnpj": item.get("cnpj"),
            "razao_social": item.get("razao_social"),
            "nome_fantasia": item.get("nome_fantasia"),
            "uf": item.get("uf"),
            "situacao": item.get("situacao"),
            "risk_score": item.get("risk_score"),
            "risk_level": item.get("risk_level"),
            "alerts": item.get("alerts", []),
        })

    total = len(items)
    items = items[offset:offset + limit]

    return {
        "total": total,
        "offset": offset,
        "limit": limit,
        "ranking": items,
    }


def get_anomalias_recentes(limit: int = 20) -> list:
    """
    Get recent anomalies/alerts.

    Args:
        limit: Maximum results

    Returns:
        List of recent anomalies
    """
    # This would ideally come from a dedicated alerts table/index
    # For now, combine top anomalies from both entity types
    anomalias = []

    parlamentares = get_ranking_parlamentares(limit=limit // 2)
    for p in parlamentares.get("ranking", []):
        if p.get("alerts"):
            anomalias.append({
                "type": "PARLAMENTAR",
                "entity_id": p["id"],
                "entity_name": p.get("nome"),
                "risk_score": p.get("risk_score"),
                "alerts": p.get("alerts"),
            })

    empresas = get_ranking_empresas(limit=limit // 2)
    for e in empresas.get("ranking", []):
        if e.get("alerts"):
            anomalias.append({
                "type": "EMPRESA",
                "entity_id": e.get("cnpj"),
                "entity_name": e.get("razao_social"),
                "risk_score": e.get("risk_score"),
                "alerts": e.get("alerts"),
            })

    # Sort by risk score
    anomalias.sort(key=lambda x: x.get("risk_score") or 0, reverse=True)
    return anomalias[:limit]


def lambda_handler(event: dict, context: Any) -> dict:
    """
    Lambda handler for ranking endpoints.

    Endpoints:
        - GET /ranking - Get overall ranking
        - GET /ranking/parlamentares - Get parlamentar ranking
        - GET /ranking/empresas - Get empresa ranking
        - GET /ranking/anomalias - Get recent anomalies

    Returns:
        API Gateway response
    """
    logger.info(f"Ranking request: {event}")

    try:
        path = event.get("path", "")
        query_params = event.get("queryStringParameters") or {}

        limit = min(int(query_params.get("limit", 50)), 200)
        offset = int(query_params.get("offset", 0))

        if "/parlamentares" in path:
            partido = query_params.get("partido")
            uf = query_params.get("uf")
            risk_level = query_params.get("risk_level")

            data = get_ranking_parlamentares(limit, offset, partido, uf, risk_level)
            return {
                "statusCode": 200,
                "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
                "body": json.dumps(data, cls=DecimalEncoder),
            }

        elif "/empresas" in path:
            uf = query_params.get("uf")
            risk_level = query_params.get("risk_level")

            data = get_ranking_empresas(limit, offset, uf, risk_level)
            return {
                "statusCode": 200,
                "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
                "body": json.dumps(data, cls=DecimalEncoder),
            }

        elif "/anomalias" in path:
            anomalias = get_anomalias_recentes(limit)
            return {
                "statusCode": 200,
                "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
                "body": json.dumps({
                    "total": len(anomalias),
                    "anomalias": anomalias,
                }, cls=DecimalEncoder),
            }

        else:
            # GET /ranking - combined view
            parlamentares = get_ranking_parlamentares(limit=10)
            empresas = get_ranking_empresas(limit=10)
            anomalias = get_anomalias_recentes(limit=10)

            return {
                "statusCode": 200,
                "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
                "body": json.dumps({
                    "top_parlamentares": parlamentares.get("ranking", []),
                    "top_empresas": empresas.get("ranking", []),
                    "anomalias_recentes": anomalias,
                }, cls=DecimalEncoder),
            }

    except Exception as e:
        logger.error(f"Ranking API error: {e}")
        return {
            "statusCode": 500,
            "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
            "body": json.dumps({"error": str(e)}),
        }

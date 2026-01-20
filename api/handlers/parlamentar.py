"""
Parlamentar API handler - get parlamentar details and related data.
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


def get_parlamentar(parlamentar_id: str) -> dict | None:
    """
    Get parlamentar details by ID.

    Args:
        parlamentar_id: Parlamentar ID

    Returns:
        Parlamentar data or None
    """
    table = get_table()

    # Try different ID formats
    prefixes = ["", "DEP_", "SEN_"]
    for prefix in prefixes:
        pk = f"PARLAMENTAR#{prefix}{parlamentar_id}"
        response = table.get_item(Key={"PK": pk, "SK": "METADATA"})
        if "Item" in response:
            item = response["Item"]
            return {
                "id": item.get("PK", "").replace("PARLAMENTAR#", ""),
                "nome": item.get("nome"),
                "nome_civil": item.get("nome_civil"),
                "partido": item.get("partido"),
                "uf": item.get("uf"),
                "cargo": item.get("cargo"),
                "legislatura": item.get("legislatura"),
                "email": item.get("email"),
                "foto_url": item.get("foto_url"),
                "risk_score": item.get("risk_score"),
                "risk_level": item.get("risk_level"),
                "alerts": item.get("alerts", []),
            }

    return None


def get_parlamentar_emendas(parlamentar_id: str, limit: int = 50) -> list:
    """
    Get emendas authored by a parlamentar.

    Args:
        parlamentar_id: Parlamentar ID
        limit: Maximum results

    Returns:
        List of emendas
    """
    table = get_table()
    emendas = []

    # Query edges with AUTOR relationship
    prefixes = ["", "DEP_", "SEN_"]
    for prefix in prefixes:
        pk = f"PARLAMENTAR#{prefix}{parlamentar_id}"
        response = table.query(
            KeyConditionExpression=Key("PK").eq(pk) & Key("SK").begins_with("AUTOR#"),
            Limit=limit,
        )

        for item in response.get("Items", []):
            emendas.append({
                "id": item.get("target_pk", "").replace("EMENDA#", ""),
                "valor": item.get("valor"),
                "ano": item.get("ano"),
                "tipo": item.get("tipo"),
            })

    return emendas


def get_parlamentar_doadores(parlamentar_id: str, limit: int = 50) -> list:
    """
    Get campaign donors to a parlamentar.

    Args:
        parlamentar_id: Parlamentar ID
        limit: Maximum results

    Returns:
        List of donors
    """
    table = get_table()
    doadores = []

    # Use InvertedIndex to find incoming edges
    prefixes = ["", "DEP_", "SEN_"]
    for prefix in prefixes:
        pk = f"PARLAMENTAR#{prefix}{parlamentar_id}"
        response = table.query(
            IndexName="InvertedIndex",
            KeyConditionExpression=Key("SK").eq(pk),
            FilterExpression=Key("relationship").eq("DOOU_CAMPANHA"),
            Limit=limit,
        )

        for item in response.get("Items", []):
            doadores.append({
                "doador_id": item.get("PK"),
                "doador_nome": item.get("doador_nome"),
                "valor": item.get("valor"),
                "ano_eleicao": item.get("ano_eleicao"),
            })

    return doadores


def list_parlamentares(
    partido: str = None,
    uf: str = None,
    cargo: str = None,
    limit: int = 50,
    offset: int = 0,
) -> list:
    """
    List parlamentares with optional filters.

    Args:
        partido: Filter by partido
        uf: Filter by UF
        cargo: Filter by cargo
        limit: Maximum results
        offset: Pagination offset

    Returns:
        List of parlamentares
    """
    table = get_table()

    # Query by type index
    response = table.query(
        IndexName="TypeIndex",
        KeyConditionExpression=Key("entity_type").eq("PARLAMENTAR"),
        Limit=limit + offset,
    )

    items = response.get("Items", [])[offset:offset + limit]
    parlamentares = []

    for item in items:
        # Apply filters
        if partido and item.get("partido") != partido:
            continue
        if uf and item.get("uf") != uf:
            continue
        if cargo and item.get("cargo") != cargo:
            continue

        parlamentares.append({
            "id": item.get("PK", "").replace("PARLAMENTAR#", ""),
            "nome": item.get("nome"),
            "partido": item.get("partido"),
            "uf": item.get("uf"),
            "cargo": item.get("cargo"),
            "foto_url": item.get("foto_url"),
            "risk_score": item.get("risk_score"),
            "risk_level": item.get("risk_level"),
        })

    return parlamentares


def lambda_handler(event: dict, context: Any) -> dict:
    """
    Lambda handler for parlamentar endpoints.

    Endpoints:
        - GET /parlamentares - List parlamentares
        - GET /parlamentares/{id} - Get parlamentar details
        - GET /parlamentares/{id}/emendas - Get parlamentar emendas

    Returns:
        API Gateway response
    """
    logger.info(f"Parlamentar request: {event}")

    try:
        path = event.get("path", "")
        method = event.get("httpMethod", "GET")
        path_params = event.get("pathParameters") or {}
        query_params = event.get("queryStringParameters") or {}

        parlamentar_id = path_params.get("id")

        if parlamentar_id:
            # Specific parlamentar endpoints
            if path.endswith("/emendas"):
                # GET /parlamentares/{id}/emendas
                limit = min(int(query_params.get("limit", 50)), 200)
                emendas = get_parlamentar_emendas(parlamentar_id, limit)
                return {
                    "statusCode": 200,
                    "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
                    "body": json.dumps({
                        "parlamentar_id": parlamentar_id,
                        "total": len(emendas),
                        "emendas": emendas,
                    }, cls=DecimalEncoder),
                }

            elif path.endswith("/doadores"):
                # GET /parlamentares/{id}/doadores
                limit = min(int(query_params.get("limit", 50)), 200)
                doadores = get_parlamentar_doadores(parlamentar_id, limit)
                return {
                    "statusCode": 200,
                    "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
                    "body": json.dumps({
                        "parlamentar_id": parlamentar_id,
                        "total": len(doadores),
                        "doadores": doadores,
                    }, cls=DecimalEncoder),
                }

            else:
                # GET /parlamentares/{id}
                parlamentar = get_parlamentar(parlamentar_id)
                if parlamentar:
                    return {
                        "statusCode": 200,
                        "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
                        "body": json.dumps(parlamentar, cls=DecimalEncoder),
                    }
                else:
                    return {
                        "statusCode": 404,
                        "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
                        "body": json.dumps({"error": "Parlamentar not found"}),
                    }

        else:
            # GET /parlamentares - List
            partido = query_params.get("partido")
            uf = query_params.get("uf")
            cargo = query_params.get("cargo")
            limit = min(int(query_params.get("limit", 50)), 200)
            offset = int(query_params.get("offset", 0))

            parlamentares = list_parlamentares(partido, uf, cargo, limit, offset)

            return {
                "statusCode": 200,
                "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
                "body": json.dumps({
                    "total": len(parlamentares),
                    "offset": offset,
                    "limit": limit,
                    "parlamentares": parlamentares,
                }, cls=DecimalEncoder),
            }

    except Exception as e:
        logger.error(f"Parlamentar API error: {e}")
        return {
            "statusCode": 500,
            "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
            "body": json.dumps({"error": str(e)}),
        }

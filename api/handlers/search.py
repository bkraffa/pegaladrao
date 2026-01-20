"""
Search API handler - unified search across entities.
"""

import json
import logging
import os
from typing import Any
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key, Attr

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


def search_entities(query: str, entity_type: str = None, limit: int = 20) -> list:
    """
    Search entities by name/identifier.

    Args:
        query: Search query
        entity_type: Filter by entity type (PARLAMENTAR, EMPRESA, MUNICIPIO)
        limit: Maximum results

    Returns:
        List of matching entities
    """
    table = get_table()
    results = []

    # Search parlamentares
    if not entity_type or entity_type == "PARLAMENTAR":
        response = table.query(
            IndexName="TypeIndex",
            KeyConditionExpression=Key("entity_type").eq("PARLAMENTAR"),
            FilterExpression=Attr("nome").contains(query.upper()),
            Limit=limit,
        )
        for item in response.get("Items", []):
            results.append({
                "type": "PARLAMENTAR",
                "id": item.get("PK", "").replace("PARLAMENTAR#", ""),
                "nome": item.get("nome"),
                "partido": item.get("partido"),
                "uf": item.get("uf"),
                "cargo": item.get("cargo"),
                "risk_score": item.get("risk_score"),
                "risk_level": item.get("risk_level"),
            })

    # Search empresas
    if not entity_type or entity_type == "EMPRESA":
        # Search by CNPJ
        if query.isdigit() and len(query) >= 8:
            cnpj_query = query.zfill(14)
            response = table.get_item(
                Key={"PK": f"EMPRESA#{cnpj_query}", "SK": "METADATA"}
            )
            if "Item" in response:
                item = response["Item"]
                results.append({
                    "type": "EMPRESA",
                    "cnpj": item.get("cnpj"),
                    "razao_social": item.get("razao_social"),
                    "nome_fantasia": item.get("nome_fantasia"),
                    "uf": item.get("uf"),
                    "situacao": item.get("situacao"),
                    "risk_score": item.get("risk_score"),
                    "risk_level": item.get("risk_level"),
                })

        # Search by name
        response = table.query(
            IndexName="TypeIndex",
            KeyConditionExpression=Key("entity_type").eq("EMPRESA"),
            FilterExpression=Attr("razao_social").contains(query.upper()),
            Limit=limit,
        )
        for item in response.get("Items", []):
            results.append({
                "type": "EMPRESA",
                "cnpj": item.get("cnpj"),
                "razao_social": item.get("razao_social"),
                "nome_fantasia": item.get("nome_fantasia"),
                "uf": item.get("uf"),
                "situacao": item.get("situacao"),
                "risk_score": item.get("risk_score"),
                "risk_level": item.get("risk_level"),
            })

    # Search municípios
    if not entity_type or entity_type == "MUNICIPIO":
        response = table.query(
            IndexName="TypeIndex",
            KeyConditionExpression=Key("entity_type").eq("MUNICIPIO"),
            FilterExpression=Attr("nome").contains(query.upper()),
            Limit=limit,
        )
        for item in response.get("Items", []):
            results.append({
                "type": "MUNICIPIO",
                "ibge_code": item.get("PK", "").replace("MUNICIPIO#", ""),
                "nome": item.get("nome"),
                "uf": item.get("uf"),
                "populacao": item.get("populacao"),
            })

    return results[:limit]


def lambda_handler(event: dict, context: Any) -> dict:
    """
    Lambda handler for search endpoint.

    Query parameters:
        - q: Search query (required)
        - type: Entity type filter (optional)
        - limit: Maximum results (default: 20)

    Returns:
        API Gateway response with search results
    """
    logger.info(f"Search request: {event}")

    try:
        # Parse query parameters
        params = event.get("queryStringParameters") or {}
        query = params.get("q", "").strip()

        if not query or len(query) < 2:
            return {
                "statusCode": 400,
                "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
                "body": json.dumps({"error": "Query parameter 'q' must be at least 2 characters"}),
            }

        entity_type = params.get("type")
        limit = min(int(params.get("limit", 20)), 100)

        # Perform search
        results = search_entities(query, entity_type, limit)

        return {
            "statusCode": 200,
            "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
            "body": json.dumps({
                "query": query,
                "total": len(results),
                "results": results,
            }, cls=DecimalEncoder),
        }

    except Exception as e:
        logger.error(f"Search error: {e}")
        return {
            "statusCode": 500,
            "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
            "body": json.dumps({"error": str(e)}),
        }

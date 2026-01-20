"""
Empresa API handler - get empresa details and related data.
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


def normalize_cnpj(cnpj: str) -> str:
    """Normalize CNPJ to 14 digits."""
    return "".join(filter(str.isdigit, str(cnpj))).zfill(14)


def get_empresa(cnpj: str) -> dict | None:
    """
    Get empresa details by CNPJ.

    Args:
        cnpj: CNPJ (with or without formatting)

    Returns:
        Empresa data or None
    """
    table = get_table()
    cnpj_normalized = normalize_cnpj(cnpj)

    response = table.get_item(
        Key={"PK": f"EMPRESA#{cnpj_normalized}", "SK": "METADATA"}
    )

    if "Item" not in response:
        return None

    item = response["Item"]
    return {
        "cnpj": item.get("cnpj"),
        "razao_social": item.get("razao_social"),
        "nome_fantasia": item.get("nome_fantasia"),
        "situacao": item.get("situacao"),
        "data_abertura": item.get("data_abertura"),
        "cnae_principal": item.get("cnae_principal"),
        "cnae_descricao": item.get("cnae_descricao"),
        "uf": item.get("uf"),
        "municipio": item.get("municipio"),
        "risk_score": item.get("risk_score"),
        "risk_level": item.get("risk_level"),
        "alerts": item.get("alerts", []),
    }


def get_empresa_emendas(cnpj: str, limit: int = 50) -> list:
    """
    Get emendas received by an empresa.

    Args:
        cnpj: CNPJ
        limit: Maximum results

    Returns:
        List of emendas
    """
    table = get_table()
    cnpj_normalized = normalize_cnpj(cnpj)

    # Use InvertedIndex to find incoming edges
    response = table.query(
        IndexName="InvertedIndex",
        KeyConditionExpression=Key("SK").begins_with(f"EMPRESA#{cnpj_normalized}"),
        Limit=limit,
    )

    emendas = []
    for item in response.get("Items", []):
        if "EMENDA#" in item.get("PK", ""):
            emendas.append({
                "emenda_id": item.get("PK", "").replace("EMENDA#", ""),
                "valor": item.get("valor"),
                "data": item.get("data_pagamento"),
            })

    return emendas


def get_empresa_socios(cnpj: str, limit: int = 50) -> list:
    """
    Get sócios of an empresa.

    Args:
        cnpj: CNPJ
        limit: Maximum results

    Returns:
        List of sócios
    """
    table = get_table()
    cnpj_normalized = normalize_cnpj(cnpj)

    # Query edges with TEM_SOCIO relationship
    response = table.query(
        KeyConditionExpression=Key("PK").eq(f"EMPRESA#{cnpj_normalized}") & Key("SK").begins_with("TEM_SOCIO#"),
        Limit=limit,
    )

    socios = []
    for item in response.get("Items", []):
        socios.append({
            "cpf_masked": item.get("target_pk", "").replace("PESSOA#", ""),
            "nome": item.get("nome"),
            "qualificacao": item.get("qualificacao"),
            "data_entrada": item.get("data_entrada"),
        })

    return socios


def get_empresa_parlamentares(cnpj: str, limit: int = 50) -> list:
    """
    Get parlamentares that sent emendas to this empresa.

    Args:
        cnpj: CNPJ
        limit: Maximum results

    Returns:
        List of parlamentares with total values
    """
    table = get_table()
    cnpj_normalized = normalize_cnpj(cnpj)

    # This would require traversing the graph
    # For now, return empty (would be implemented with more complex query)
    return []


def list_empresas(
    uf: str = None,
    situacao: str = None,
    limit: int = 50,
    offset: int = 0,
    order_by: str = "risk_score",
) -> list:
    """
    List empresas with optional filters.

    Args:
        uf: Filter by UF
        situacao: Filter by situacao cadastral
        limit: Maximum results
        offset: Pagination offset
        order_by: Sort field

    Returns:
        List of empresas
    """
    table = get_table()

    # Query by type index
    response = table.query(
        IndexName="TypeIndex",
        KeyConditionExpression=Key("entity_type").eq("EMPRESA"),
        Limit=limit + offset,
    )

    items = response.get("Items", [])[offset:offset + limit]
    empresas = []

    for item in items:
        # Apply filters
        if uf and item.get("uf") != uf:
            continue
        if situacao and item.get("situacao") != situacao:
            continue

        empresas.append({
            "cnpj": item.get("cnpj"),
            "razao_social": item.get("razao_social"),
            "nome_fantasia": item.get("nome_fantasia"),
            "uf": item.get("uf"),
            "situacao": item.get("situacao"),
            "risk_score": item.get("risk_score"),
            "risk_level": item.get("risk_level"),
        })

    # Sort by risk_score if requested
    if order_by == "risk_score":
        empresas.sort(key=lambda x: x.get("risk_score") or 0, reverse=True)

    return empresas


def lambda_handler(event: dict, context: Any) -> dict:
    """
    Lambda handler for empresa endpoints.

    Endpoints:
        - GET /empresas - List empresas
        - GET /empresas/{cnpj} - Get empresa details
        - GET /empresas/{cnpj}/emendas - Get empresa emendas
        - GET /empresas/{cnpj}/socios - Get empresa sócios

    Returns:
        API Gateway response
    """
    logger.info(f"Empresa request: {event}")

    try:
        path = event.get("path", "")
        path_params = event.get("pathParameters") or {}
        query_params = event.get("queryStringParameters") or {}

        cnpj = path_params.get("cnpj")

        if cnpj:
            # Specific empresa endpoints
            if path.endswith("/emendas"):
                limit = min(int(query_params.get("limit", 50)), 200)
                emendas = get_empresa_emendas(cnpj, limit)
                return {
                    "statusCode": 200,
                    "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
                    "body": json.dumps({
                        "cnpj": normalize_cnpj(cnpj),
                        "total": len(emendas),
                        "emendas": emendas,
                    }, cls=DecimalEncoder),
                }

            elif path.endswith("/socios"):
                limit = min(int(query_params.get("limit", 50)), 200)
                socios = get_empresa_socios(cnpj, limit)
                return {
                    "statusCode": 200,
                    "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
                    "body": json.dumps({
                        "cnpj": normalize_cnpj(cnpj),
                        "total": len(socios),
                        "socios": socios,
                    }, cls=DecimalEncoder),
                }

            elif path.endswith("/parlamentares"):
                limit = min(int(query_params.get("limit", 50)), 200)
                parlamentares = get_empresa_parlamentares(cnpj, limit)
                return {
                    "statusCode": 200,
                    "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
                    "body": json.dumps({
                        "cnpj": normalize_cnpj(cnpj),
                        "total": len(parlamentares),
                        "parlamentares": parlamentares,
                    }, cls=DecimalEncoder),
                }

            else:
                # GET /empresas/{cnpj}
                empresa = get_empresa(cnpj)
                if empresa:
                    return {
                        "statusCode": 200,
                        "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
                        "body": json.dumps(empresa, cls=DecimalEncoder),
                    }
                else:
                    return {
                        "statusCode": 404,
                        "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
                        "body": json.dumps({"error": "Empresa not found"}),
                    }

        else:
            # GET /empresas - List
            uf = query_params.get("uf")
            situacao = query_params.get("situacao")
            limit = min(int(query_params.get("limit", 50)), 200)
            offset = int(query_params.get("offset", 0))
            order_by = query_params.get("order_by", "risk_score")

            empresas = list_empresas(uf, situacao, limit, offset, order_by)

            return {
                "statusCode": 200,
                "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
                "body": json.dumps({
                    "total": len(empresas),
                    "offset": offset,
                    "limit": limit,
                    "empresas": empresas,
                }, cls=DecimalEncoder),
            }

    except Exception as e:
        logger.error(f"Empresa API error: {e}")
        return {
            "statusCode": 500,
            "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
            "body": json.dumps({"error": str(e)}),
        }

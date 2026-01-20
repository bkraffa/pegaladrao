"""
Graph API handler - get graph data for visualization.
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


def get_entity_graph(entity_pk: str, depth: int = 1, max_nodes: int = 50) -> dict:
    """
    Get graph centered on an entity.

    Args:
        entity_pk: Entity partition key (e.g., "PARLAMENTAR#123")
        depth: How many hops from center (1 or 2)
        max_nodes: Maximum nodes to return

    Returns:
        Graph with nodes and edges
    """
    table = get_table()

    nodes = {}
    edges = []
    visited = set()
    to_visit = [(entity_pk, 0)]

    while to_visit and len(nodes) < max_nodes:
        current_pk, current_depth = to_visit.pop(0)

        if current_pk in visited:
            continue
        visited.add(current_pk)

        if current_depth > depth:
            continue

        # Get node metadata
        response = table.get_item(Key={"PK": current_pk, "SK": "METADATA"})
        if "Item" in response:
            item = response["Item"]
            entity_type = item.get("entity_type", current_pk.split("#")[0])
            nodes[current_pk] = {
                "id": current_pk,
                "type": entity_type,
                "label": item.get("nome") or item.get("razao_social") or current_pk.split("#")[1],
                "data": {
                    k: v for k, v in item.items()
                    if k not in ["PK", "SK", "entity_type", "created_at"]
                },
            }

        # Get outgoing edges
        response = table.query(
            KeyConditionExpression=Key("PK").eq(current_pk),
            FilterExpression=Key("entity_type").eq("EDGE"),
            Limit=20,
        )

        for item in response.get("Items", []):
            target_pk = item.get("target_pk", "")
            relationship = item.get("relationship", "")

            edges.append({
                "source": current_pk,
                "target": target_pk,
                "relationship": relationship,
                "data": {
                    k: v for k, v in item.items()
                    if k not in ["PK", "SK", "entity_type", "relationship", "target_pk", "created_at"]
                },
            })

            if current_depth < depth and target_pk not in visited:
                to_visit.append((target_pk, current_depth + 1))

        # Get incoming edges using InvertedIndex
        response = table.query(
            IndexName="InvertedIndex",
            KeyConditionExpression=Key("SK").eq(current_pk),
            Limit=20,
        )

        for item in response.get("Items", []):
            source_pk = item.get("PK", "")
            relationship = item.get("relationship", "")

            if source_pk and relationship:
                edges.append({
                    "source": source_pk,
                    "target": current_pk,
                    "relationship": relationship,
                    "data": {
                        k: v for k, v in item.items()
                        if k not in ["PK", "SK", "entity_type", "relationship", "target_pk", "created_at"]
                    },
                })

                if current_depth < depth and source_pk not in visited:
                    to_visit.append((source_pk, current_depth + 1))

    # Add any missing nodes from edges
    for edge in edges:
        for key in ["source", "target"]:
            pk = edge[key]
            if pk not in nodes and len(nodes) < max_nodes:
                entity_type = pk.split("#")[0]
                nodes[pk] = {
                    "id": pk,
                    "type": entity_type,
                    "label": pk.split("#")[1],
                    "data": {},
                }

    return {
        "center": entity_pk,
        "nodes": list(nodes.values()),
        "edges": edges,
    }


def get_parlamentar_graph(parlamentar_id: str, depth: int = 1) -> dict:
    """
    Get graph centered on a parlamentar.

    Args:
        parlamentar_id: Parlamentar ID
        depth: Graph depth

    Returns:
        Graph data
    """
    # Try different ID formats
    prefixes = ["", "DEP_", "SEN_"]
    for prefix in prefixes:
        pk = f"PARLAMENTAR#{prefix}{parlamentar_id}"
        table = get_table()
        response = table.get_item(Key={"PK": pk, "SK": "METADATA"})
        if "Item" in response:
            return get_entity_graph(pk, depth)

    return {"error": "Parlamentar not found", "nodes": [], "edges": []}


def get_empresa_graph(cnpj: str, depth: int = 1) -> dict:
    """
    Get graph centered on an empresa.

    Args:
        cnpj: CNPJ
        depth: Graph depth

    Returns:
        Graph data
    """
    cnpj_normalized = "".join(filter(str.isdigit, str(cnpj))).zfill(14)
    pk = f"EMPRESA#{cnpj_normalized}"
    return get_entity_graph(pk, depth)


def get_connections_between(entity1_pk: str, entity2_pk: str, max_depth: int = 3) -> dict:
    """
    Find paths between two entities.

    Args:
        entity1_pk: First entity PK
        entity2_pk: Second entity PK
        max_depth: Maximum path length

    Returns:
        Paths found
    """
    # Simple BFS to find paths
    # This is a simplified implementation
    table = get_table()
    paths = []
    queue = [([entity1_pk], set([entity1_pk]))]

    while queue and len(paths) < 5:
        path, visited = queue.pop(0)
        current = path[-1]

        if len(path) > max_depth:
            continue

        # Get connections
        response = table.query(
            KeyConditionExpression=Key("PK").eq(current),
            FilterExpression=Key("entity_type").eq("EDGE"),
            Limit=10,
        )

        for item in response.get("Items", []):
            target = item.get("target_pk", "")
            if target == entity2_pk:
                paths.append(path + [target])
            elif target not in visited and len(path) < max_depth:
                queue.append((path + [target], visited | {target}))

    return {
        "entity1": entity1_pk,
        "entity2": entity2_pk,
        "paths_found": len(paths),
        "paths": paths,
    }


def lambda_handler(event: dict, context: Any) -> dict:
    """
    Lambda handler for graph endpoints.

    Endpoints:
        - GET /grafo?entity={pk}&depth={1|2} - Get entity graph
        - GET /parlamentares/{id}/grafo - Get parlamentar graph
        - GET /empresas/{cnpj}/grafo - Get empresa graph
        - GET /grafo/conexoes?e1={pk}&e2={pk} - Find paths between entities

    Returns:
        API Gateway response
    """
    logger.info(f"Graph request: {event}")

    try:
        path = event.get("path", "")
        path_params = event.get("pathParameters") or {}
        query_params = event.get("queryStringParameters") or {}

        depth = min(int(query_params.get("depth", 1)), 2)
        max_nodes = min(int(query_params.get("max_nodes", 50)), 100)

        # Parlamentar graph
        parlamentar_id = path_params.get("id")
        if parlamentar_id and "/parlamentar" in path:
            graph = get_parlamentar_graph(parlamentar_id, depth)
            return {
                "statusCode": 200,
                "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
                "body": json.dumps(graph, cls=DecimalEncoder),
            }

        # Empresa graph
        cnpj = path_params.get("cnpj")
        if cnpj and "/empresa" in path:
            graph = get_empresa_graph(cnpj, depth)
            return {
                "statusCode": 200,
                "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
                "body": json.dumps(graph, cls=DecimalEncoder),
            }

        # Connections between entities
        if "/conexoes" in path:
            e1 = query_params.get("e1")
            e2 = query_params.get("e2")
            if not e1 or not e2:
                return {
                    "statusCode": 400,
                    "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
                    "body": json.dumps({"error": "Parameters e1 and e2 are required"}),
                }
            connections = get_connections_between(e1, e2)
            return {
                "statusCode": 200,
                "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
                "body": json.dumps(connections, cls=DecimalEncoder),
            }

        # Generic entity graph
        entity = query_params.get("entity")
        if entity:
            graph = get_entity_graph(entity, depth, max_nodes)
            return {
                "statusCode": 200,
                "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
                "body": json.dumps(graph, cls=DecimalEncoder),
            }

        return {
            "statusCode": 400,
            "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
            "body": json.dumps({"error": "Entity parameter required"}),
        }

    except Exception as e:
        logger.error(f"Graph API error: {e}")
        return {
            "statusCode": 500,
            "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
            "body": json.dumps({"error": str(e)}),
        }

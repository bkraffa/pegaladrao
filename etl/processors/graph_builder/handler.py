"""
Graph Builder processor - builds entity graph in DynamoDB.

Creates nodes and edges representing relationships between:
- Parlamentares
- Emendas
- Empresas
- Pessoas (sócios)
- Doações
- Municípios
"""

import json
import logging
import os
from datetime import datetime
from decimal import Decimal
from typing import Any

from pegaladrao.models import GraphNode, GraphEdge
from pegaladrao.utils import (
    get_env,
    get_dynamodb_table,
    download_from_s3,
    list_s3_objects,
    batch_write_dynamodb,
    normalize_cnpj,
    normalize_name,
)

logger = logging.getLogger()
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO"))


def build_parlamentar_nodes(bucket: str, table_name: str) -> dict:
    """
    Build graph nodes for parlamentares.

    Args:
        bucket: S3 bucket name
        table_name: DynamoDB table name

    Returns:
        Summary of nodes created
    """
    logger.info("Building parlamentar nodes")

    items = []

    for obj in list_s3_objects(bucket, "processed/parlamentares/"):
        if not obj["Key"].endswith(".json"):
            continue

        content = download_from_s3(bucket, obj["Key"])
        data = json.loads(content)

        for p in data:
            node = GraphNode(
                pk=f"PARLAMENTAR#{p['id']}",
                sk="METADATA",
                entity_type="PARLAMENTAR",
                data={
                    "nome": p.get("nome"),
                    "partido": p.get("partido"),
                    "uf": p.get("uf"),
                    "cargo": p.get("cargo"),
                    "legislatura": p.get("legislatura"),
                    "foto_url": p.get("foto_url"),
                },
            )
            items.append(node.to_dynamodb_item())

    if items:
        batch_write_dynamodb(table_name, items)

    return {"nodes_created": len(items)}


def build_empresa_nodes(bucket: str, table_name: str) -> dict:
    """
    Build graph nodes for empresas.

    Args:
        bucket: S3 bucket name
        table_name: DynamoDB table name

    Returns:
        Summary of nodes created
    """
    logger.info("Building empresa nodes")

    items = []

    for obj in list_s3_objects(bucket, "processed/empresas/"):
        if not obj["Key"].endswith(".json"):
            continue

        content = download_from_s3(bucket, obj["Key"])
        data = json.loads(content)

        for e in data:
            cnpj = normalize_cnpj(e.get("cnpj", ""))
            if not cnpj:
                continue

            node = GraphNode(
                pk=f"EMPRESA#{cnpj}",
                sk="METADATA",
                entity_type="EMPRESA",
                data={
                    "cnpj": cnpj,
                    "razao_social": e.get("razao_social"),
                    "nome_fantasia": e.get("nome_fantasia"),
                    "situacao": e.get("situacao_cadastral"),
                    "data_abertura": e.get("data_abertura"),
                    "cnae_principal": e.get("cnae_principal"),
                    "cnae_descricao": e.get("cnae_descricao"),
                    "uf": e.get("uf"),
                    "municipio": e.get("municipio"),
                },
            )
            items.append(node.to_dynamodb_item())

    if items:
        batch_write_dynamodb(table_name, items)

    return {"nodes_created": len(items)}


def build_emenda_nodes(bucket: str, table_name: str) -> dict:
    """
    Build graph nodes for emendas.

    Args:
        bucket: S3 bucket name
        table_name: DynamoDB table name

    Returns:
        Summary of nodes created
    """
    logger.info("Building emenda nodes")

    items = []

    for obj in list_s3_objects(bucket, "processed/emendas/"):
        if not obj["Key"].endswith(".json"):
            continue

        content = download_from_s3(bucket, obj["Key"])
        data = json.loads(content)

        for em in data:
            node = GraphNode(
                pk=f"EMENDA#{em['id']}",
                sk="METADATA",
                entity_type="EMENDA",
                data={
                    "tipo": em.get("tipo"),
                    "valor_empenhado": em.get("valor_empenhado"),
                    "valor_pago": em.get("valor_pago"),
                    "ano": em.get("ano"),
                    "objeto": em.get("objeto"),
                    "autor_id": em.get("autor_id"),
                    "autor_nome": em.get("autor_nome"),
                    "partido": em.get("partido"),
                    "uf": em.get("uf"),
                },
            )
            items.append(node.to_dynamodb_item())

    if items:
        batch_write_dynamodb(table_name, items)

    return {"nodes_created": len(items)}


def build_municipio_nodes(bucket: str, table_name: str) -> dict:
    """
    Build graph nodes for municípios.

    Args:
        bucket: S3 bucket name
        table_name: DynamoDB table name

    Returns:
        Summary of nodes created
    """
    logger.info("Building municipio nodes")

    items = []

    for obj in list_s3_objects(bucket, "processed/municipios/"):
        if not obj["Key"].endswith(".json"):
            continue

        content = download_from_s3(bucket, obj["Key"])
        data = json.loads(content)

        for m in data:
            node = GraphNode(
                pk=f"MUNICIPIO#{m['ibge_code']}",
                sk="METADATA",
                entity_type="MUNICIPIO",
                data={
                    "nome": m.get("nome"),
                    "uf": m.get("uf"),
                    "populacao": m.get("populacao"),
                    "pib": m.get("pib"),
                    "idh": m.get("idh"),
                },
            )
            items.append(node.to_dynamodb_item())

    if items:
        batch_write_dynamodb(table_name, items)

    return {"nodes_created": len(items)}


def build_parlamentar_emenda_edges(bucket: str, table_name: str) -> dict:
    """
    Build edges between parlamentares and emendas (AUTOR relationship).

    Args:
        bucket: S3 bucket name
        table_name: DynamoDB table name

    Returns:
        Summary of edges created
    """
    logger.info("Building parlamentar->emenda edges")

    items = []

    for obj in list_s3_objects(bucket, "processed/emendas/"):
        if not obj["Key"].endswith(".json"):
            continue

        content = download_from_s3(bucket, obj["Key"])
        data = json.loads(content)

        for em in data:
            autor_id = em.get("autor_id")
            if not autor_id:
                continue

            # Determine parlamentar PK (could be DEP_ or SEN_)
            parlamentar_pk = f"PARLAMENTAR#{autor_id}"

            edge = GraphEdge(
                source_pk=parlamentar_pk,
                target_pk=f"EMENDA#{em['id']}",
                relationship="AUTOR",
                data={
                    "valor": em.get("valor_empenhado"),
                    "ano": em.get("ano"),
                    "tipo": em.get("tipo"),
                },
            )
            items.append(edge.to_dynamodb_item())

    if items:
        batch_write_dynamodb(table_name, items)

    return {"edges_created": len(items)}


def build_emenda_municipio_edges(bucket: str, table_name: str) -> dict:
    """
    Build edges between emendas and municípios (DESTINO relationship).

    Args:
        bucket: S3 bucket name
        table_name: DynamoDB table name

    Returns:
        Summary of edges created
    """
    logger.info("Building emenda->municipio edges")

    items = []

    for obj in list_s3_objects(bucket, "processed/emendas/"):
        if not obj["Key"].endswith(".json"):
            continue

        content = download_from_s3(bucket, obj["Key"])
        data = json.loads(content)

        for em in data:
            ibge_code = em.get("municipio_ibge")
            if not ibge_code:
                continue

            edge = GraphEdge(
                source_pk=f"EMENDA#{em['id']}",
                target_pk=f"MUNICIPIO#{ibge_code}",
                relationship="DESTINO",
                data={
                    "valor": em.get("valor_empenhado"),
                    "municipio_nome": em.get("municipio_destino"),
                },
            )
            items.append(edge.to_dynamodb_item())

    if items:
        batch_write_dynamodb(table_name, items)

    return {"edges_created": len(items)}


def build_doacao_edges(bucket: str, table_name: str) -> dict:
    """
    Build edges for campaign donations (DOOU_CAMPANHA relationship).

    Args:
        bucket: S3 bucket name
        table_name: DynamoDB table name

    Returns:
        Summary of edges created
    """
    logger.info("Building doacao edges")

    items = []

    for obj in list_s3_objects(bucket, "processed/doacoes/"):
        if not obj["Key"].endswith(".json"):
            continue

        content = download_from_s3(bucket, obj["Key"])
        data = json.loads(content)

        for d in data:
            doador_id = d.get("doador_cpf_cnpj", "")
            receptor_id = d.get("receptor_id", "")

            if not doador_id or not receptor_id:
                continue

            # Determine doador type (pessoa or empresa)
            if len(doador_id) <= 11:
                doador_pk = f"PESSOA#***{doador_id[3:9]}**"  # Masked CPF
            else:
                doador_pk = f"EMPRESA#{normalize_cnpj(doador_id)}"

            edge = GraphEdge(
                source_pk=doador_pk,
                target_pk=f"PARLAMENTAR#{receptor_id}",
                relationship="DOOU_CAMPANHA",
                data={
                    "valor": d.get("valor"),
                    "ano_eleicao": d.get("ano_eleicao"),
                    "doador_nome": d.get("doador_nome"),
                },
            )
            items.append(edge.to_dynamodb_item())

    if items:
        batch_write_dynamodb(table_name, items)

    return {"edges_created": len(items)}


def build_socio_edges(bucket: str, table_name: str) -> dict:
    """
    Build edges between empresas and sócios (TEM_SOCIO relationship).

    Args:
        bucket: S3 bucket name
        table_name: DynamoDB table name

    Returns:
        Summary of edges created
    """
    logger.info("Building socio edges")

    items = []

    for obj in list_s3_objects(bucket, "raw/receita/socios/"):
        if not obj["Key"].endswith(".json"):
            continue

        content = download_from_s3(bucket, obj["Key"])
        data = json.loads(content)

        for s in data:
            cnpj_basico = s.get("cnpj_basico", "")
            cpf_masked = s.get("cpf_masked", "")

            if not cnpj_basico or not cpf_masked:
                continue

            # Create pessoa node
            pessoa_node = GraphNode(
                pk=f"PESSOA#{cpf_masked}",
                sk="METADATA",
                entity_type="PESSOA",
                data={
                    "nome": s.get("nome_socio_razao_social"),
                    "cpf_masked": cpf_masked,
                },
            )
            items.append(pessoa_node.to_dynamodb_item())

            # Create edge
            edge = GraphEdge(
                source_pk=f"EMPRESA#{cnpj_basico.zfill(8)}",  # CNPJ básico only
                target_pk=f"PESSOA#{cpf_masked}",
                relationship="TEM_SOCIO",
                data={
                    "nome": s.get("nome_socio_razao_social"),
                    "qualificacao": s.get("qualificacao_socio"),
                    "data_entrada": s.get("data_entrada"),
                },
            )
            items.append(edge.to_dynamodb_item())

    if items:
        batch_write_dynamodb(table_name, items)

    return {"edges_created": len(items) // 2}  # Half are nodes, half are edges


def lambda_handler(event: dict, context: Any) -> dict:
    """
    Lambda handler for graph building.

    Event parameters:
        - nodes: List of node types to build (default: all)
                 Options: parlamentares, empresas, emendas, municipios
        - edges: List of edge types to build (default: all)
                 Options: parlamentar_emenda, emenda_municipio, doacoes, socios

    Returns:
        Summary of graph building results
    """
    logger.info(f"Starting graph building with event: {event}")

    bucket = get_env("DATA_LAKE_BUCKET")
    table_name = get_env("GRAPH_TABLE")

    nodes = event.get("nodes", ["parlamentares", "empresas", "emendas", "municipios"])
    edges = event.get("edges", ["parlamentar_emenda", "emenda_municipio", "doacoes", "socios"])

    results = {
        "timestamp": datetime.utcnow().isoformat(),
        "nodes": {},
        "edges": {},
    }

    # Build nodes
    node_builders = {
        "parlamentares": build_parlamentar_nodes,
        "empresas": build_empresa_nodes,
        "emendas": build_emenda_nodes,
        "municipios": build_municipio_nodes,
    }

    for node_type in nodes:
        if node_type in node_builders:
            try:
                results["nodes"][node_type] = node_builders[node_type](bucket, table_name)
            except Exception as e:
                logger.error(f"Error building {node_type} nodes: {e}")
                results["nodes"][node_type] = {"error": str(e)}

    # Build edges
    edge_builders = {
        "parlamentar_emenda": build_parlamentar_emenda_edges,
        "emenda_municipio": build_emenda_municipio_edges,
        "doacoes": build_doacao_edges,
        "socios": build_socio_edges,
    }

    for edge_type in edges:
        if edge_type in edge_builders:
            try:
                results["edges"][edge_type] = edge_builders[edge_type](bucket, table_name)
            except Exception as e:
                logger.error(f"Error building {edge_type} edges: {e}")
                results["edges"][edge_type] = {"error": str(e)}

    logger.info(f"Graph building completed: {results}")
    return results

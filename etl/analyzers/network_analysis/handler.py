"""
Network Analysis analyzer - analyzes graph structure and relationships.

Uses:
- PageRank for importance scoring
- Community detection
- Path analysis for indirect connections
"""

import json
import logging
import os
from collections import defaultdict
from datetime import datetime
from typing import Any

import networkx as nx
import numpy as np

from pegaladrao.utils import (
    get_env,
    get_dynamodb_table,
    download_from_s3,
    list_s3_objects,
    upload_to_s3,
    query_dynamodb,
)

logger = logging.getLogger()
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO"))


def build_networkx_graph(bucket: str, table_name: str) -> nx.DiGraph:
    """
    Build NetworkX graph from DynamoDB data.

    Args:
        bucket: S3 bucket name
        table_name: DynamoDB table name

    Returns:
        NetworkX directed graph
    """
    logger.info("Building NetworkX graph")

    G = nx.DiGraph()

    # Load parlamentares
    for obj in list_s3_objects(bucket, "processed/parlamentares/"):
        if obj["Key"].endswith(".json"):
            content = download_from_s3(bucket, obj["Key"])
            for p in json.loads(content):
                node_id = f"PARLAMENTAR#{p['id']}"
                G.add_node(node_id, type="PARLAMENTAR", **p)

    # Load empresas
    for obj in list_s3_objects(bucket, "processed/empresas/"):
        if obj["Key"].endswith(".json"):
            content = download_from_s3(bucket, obj["Key"])
            for e in json.loads(content):
                node_id = f"EMPRESA#{e.get('cnpj', '')}"
                G.add_node(node_id, type="EMPRESA", **e)

    # Load emendas
    for obj in list_s3_objects(bucket, "processed/emendas/"):
        if obj["Key"].endswith(".json"):
            content = download_from_s3(bucket, obj["Key"])
            for em in json.loads(content):
                emenda_id = f"EMENDA#{em['id']}"
                autor_id = f"PARLAMENTAR#{em.get('autor_id', '')}"

                G.add_node(emenda_id, type="EMENDA", **em)

                # Add edge: Parlamentar -> Emenda
                if autor_id in G:
                    G.add_edge(autor_id, emenda_id, relationship="AUTOR",
                               valor=em.get("valor_empenhado", 0))

    # Load doações
    for obj in list_s3_objects(bucket, "processed/doacoes/"):
        if obj["Key"].endswith(".json"):
            content = download_from_s3(bucket, obj["Key"])
            for d in json.loads(content):
                doador_id = d.get("doador_cpf_cnpj", "")
                receptor_id = f"PARLAMENTAR#{d.get('receptor_id', '')}"

                # Determine doador type
                if len(doador_id) <= 11:
                    doador_node = f"PESSOA#***{doador_id[3:9]}**"
                else:
                    doador_node = f"EMPRESA#{doador_id.zfill(14)}"

                if doador_node not in G:
                    G.add_node(doador_node,
                               type="PESSOA" if len(doador_id) <= 11 else "EMPRESA",
                               nome=d.get("doador_nome"))

                # Add edge: Doador -> Parlamentar
                if receptor_id in G:
                    G.add_edge(doador_node, receptor_id, relationship="DOOU_CAMPANHA",
                               valor=d.get("valor", 0),
                               ano=d.get("ano_eleicao"))

    logger.info(f"Built graph with {G.number_of_nodes()} nodes and {G.number_of_edges()} edges")
    return G


def compute_pagerank(G: nx.DiGraph) -> dict:
    """
    Compute PageRank scores for all nodes.

    Args:
        G: NetworkX graph

    Returns:
        Dict of node -> PageRank score
    """
    if G.number_of_nodes() == 0:
        return {}

    try:
        pagerank = nx.pagerank(G, alpha=0.85, max_iter=100)
        return pagerank
    except Exception as e:
        logger.error(f"Error computing PageRank: {e}")
        return {}


def compute_betweenness(G: nx.DiGraph, k: int = 100) -> dict:
    """
    Compute betweenness centrality (approximation for large graphs).

    Args:
        G: NetworkX graph
        k: Number of nodes to sample

    Returns:
        Dict of node -> betweenness score
    """
    if G.number_of_nodes() == 0:
        return {}

    try:
        # Use approximation for large graphs
        if G.number_of_nodes() > 1000:
            betweenness = nx.betweenness_centrality(G, k=min(k, G.number_of_nodes()))
        else:
            betweenness = nx.betweenness_centrality(G)
        return betweenness
    except Exception as e:
        logger.error(f"Error computing betweenness: {e}")
        return {}


def detect_communities(G: nx.DiGraph) -> dict:
    """
    Detect communities in the graph.

    Args:
        G: NetworkX graph

    Returns:
        Dict of node -> community_id
    """
    if G.number_of_nodes() == 0:
        return {}

    try:
        # Convert to undirected for community detection
        G_undirected = G.to_undirected()

        # Use Louvain-like method (greedy modularity)
        communities = nx.community.greedy_modularity_communities(G_undirected)

        node_community = {}
        for i, community in enumerate(communities):
            for node in community:
                node_community[node] = i

        return node_community
    except Exception as e:
        logger.error(f"Error detecting communities: {e}")
        return {}


def find_suspicious_paths(G: nx.DiGraph, max_paths: int = 100) -> list:
    """
    Find suspicious paths connecting parlamentares to their donors via empresas.

    Pattern: Parlamentar -> Emenda -> Empresa <- Doador

    Args:
        G: NetworkX graph
        max_paths: Maximum paths to return

    Returns:
        List of suspicious path descriptions
    """
    suspicious_paths = []

    parlamentares = [n for n, d in G.nodes(data=True) if d.get("type") == "PARLAMENTAR"]

    for parlamentar in parlamentares[:50]:  # Limit for performance
        # Get empresas that received emendas from this parlamentar
        beneficiarios = set()
        for emenda in G.successors(parlamentar):
            if G.nodes[emenda].get("type") == "EMENDA":
                # Find empresas connected to this emenda (would need pagamento data)
                pass

        # Get donors to this parlamentar
        donors = set()
        for node in G.predecessors(parlamentar):
            edge_data = G.edges[node, parlamentar]
            if edge_data.get("relationship") == "DOOU_CAMPANHA":
                donors.add(node)

        # Check for overlap (donor == empresa that received emenda)
        overlap = beneficiarios & donors
        if overlap:
            for entity in overlap:
                suspicious_paths.append({
                    "parlamentar": parlamentar,
                    "entity": entity,
                    "type": "DONOR_BENEFICIARY_OVERLAP",
                    "description": f"Entity {entity} donated to {parlamentar} and received emendas",
                })

        if len(suspicious_paths) >= max_paths:
            break

    return suspicious_paths


def analyze_parlamentar_network(G: nx.DiGraph, parlamentar_id: str) -> dict:
    """
    Analyze network around a specific parlamentar.

    Args:
        G: NetworkX graph
        parlamentar_id: Parlamentar node ID

    Returns:
        Network analysis for this parlamentar
    """
    if parlamentar_id not in G:
        return {"error": "Parlamentar not found"}

    analysis = {
        "parlamentar_id": parlamentar_id,
        "emendas": [],
        "doadores": [],
        "connections": [],
    }

    # Get emendas
    for node in G.successors(parlamentar_id):
        if G.nodes[node].get("type") == "EMENDA":
            analysis["emendas"].append({
                "id": node,
                "valor": G.edges[parlamentar_id, node].get("valor"),
            })

    # Get donors
    for node in G.predecessors(parlamentar_id):
        edge_data = G.edges[node, parlamentar_id]
        if edge_data.get("relationship") == "DOOU_CAMPANHA":
            analysis["doadores"].append({
                "id": node,
                "valor": edge_data.get("valor"),
                "ano": edge_data.get("ano"),
            })

    # Network stats
    analysis["degree_in"] = G.in_degree(parlamentar_id)
    analysis["degree_out"] = G.out_degree(parlamentar_id)

    return analysis


def lambda_handler(event: dict, context: Any) -> dict:
    """
    Lambda handler for network analysis.

    Event parameters:
        - analyses: List of analyses to run (default: all)
                   Options: pagerank, betweenness, communities, suspicious_paths
        - parlamentar_id: Specific parlamentar to analyze (optional)

    Returns:
        Summary of network analysis results
    """
    logger.info(f"Starting network analysis with event: {event}")

    bucket = get_env("DATA_LAKE_BUCKET")
    table_name = get_env("GRAPH_TABLE")

    analyses = event.get("analyses", ["pagerank", "betweenness", "communities"])
    parlamentar_id = event.get("parlamentar_id")

    results = {
        "timestamp": datetime.utcnow().isoformat(),
    }

    # Build graph
    G = build_networkx_graph(bucket, table_name)

    if G.number_of_nodes() == 0:
        return {"error": "No graph data available"}

    results["graph_stats"] = {
        "nodes": G.number_of_nodes(),
        "edges": G.number_of_edges(),
        "density": nx.density(G),
    }

    # Run requested analyses
    if "pagerank" in analyses:
        logger.info("Computing PageRank")
        pagerank = compute_pagerank(G)

        # Get top nodes by PageRank
        top_pagerank = sorted(pagerank.items(), key=lambda x: x[1], reverse=True)[:100]
        results["pagerank"] = {
            "total_computed": len(pagerank),
            "top_100": [{"node": n, "score": s} for n, s in top_pagerank],
        }

        # Save full results
        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        key = f"curated/network/pagerank/pagerank_{timestamp}.json"
        upload_to_s3(dict(top_pagerank), bucket, key)
        results["pagerank"]["s3_key"] = key

    if "betweenness" in analyses:
        logger.info("Computing betweenness centrality")
        betweenness = compute_betweenness(G)

        top_betweenness = sorted(betweenness.items(), key=lambda x: x[1], reverse=True)[:100]
        results["betweenness"] = {
            "total_computed": len(betweenness),
            "top_100": [{"node": n, "score": s} for n, s in top_betweenness],
        }

    if "communities" in analyses:
        logger.info("Detecting communities")
        communities = detect_communities(G)

        # Count nodes per community
        community_sizes = defaultdict(int)
        for node, comm in communities.items():
            community_sizes[comm] += 1

        results["communities"] = {
            "total_communities": len(set(communities.values())),
            "community_sizes": dict(sorted(community_sizes.items(), key=lambda x: x[1], reverse=True)[:20]),
        }

    if "suspicious_paths" in analyses:
        logger.info("Finding suspicious paths")
        paths = find_suspicious_paths(G)
        results["suspicious_paths"] = {
            "total_found": len(paths),
            "paths": paths[:50],
        }

    # Specific parlamentar analysis
    if parlamentar_id:
        results["parlamentar_analysis"] = analyze_parlamentar_network(G, parlamentar_id)

    logger.info(f"Network analysis completed")
    return results

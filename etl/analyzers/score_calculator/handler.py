"""
Score Calculator - combines multiple signals into unified risk scores.

Weights and combines:
- Anomaly detection scores
- Network analysis scores
- Domain-specific rules
- Historical patterns
"""

import json
import logging
import os
from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd

from pegaladrao.models import RiskScore
from pegaladrao.utils import (
    get_env,
    get_dynamodb_table,
    download_from_s3,
    list_s3_objects,
    upload_to_s3,
    batch_write_dynamodb,
)

logger = logging.getLogger()
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO"))

# Score weights
WEIGHTS = {
    "empresa": {
        "anomaly": 0.30,
        "concentracao": 0.20,
        "doador": 0.20,
        "empresa_nova": 0.15,
        "processos": 0.15,
    },
    "parlamentar": {
        "anomaly": 0.30,
        "concentracao_fornecedor": 0.20,
        "recebeu_doacao_fornecedor": 0.25,
        "fornecedores_novos": 0.15,
        "processos_fornecedores": 0.10,
    },
}


def get_latest_file(bucket: str, prefix: str) -> str | None:
    """
    Get the most recent file matching prefix.

    Args:
        bucket: S3 bucket name
        prefix: S3 key prefix

    Returns:
        Key of most recent file, or None
    """
    latest = None
    latest_time = None

    for obj in list_s3_objects(bucket, prefix):
        if obj["Key"].endswith(".json"):
            if latest_time is None or obj["LastModified"] > latest_time:
                latest = obj["Key"]
                latest_time = obj["LastModified"]

    return latest


def calculate_empresa_scores(bucket: str, table_name: str) -> dict:
    """
    Calculate risk scores for empresas.

    Args:
        bucket: S3 bucket name
        table_name: DynamoDB table name

    Returns:
        Summary of score calculation
    """
    logger.info("Calculating empresa risk scores")

    # Load anomaly scores
    anomaly_file = get_latest_file(bucket, "curated/anomalias/empresas/full_scores_")
    anomaly_scores = {}
    if anomaly_file:
        content = download_from_s3(bucket, anomaly_file)
        for item in json.loads(content):
            cnpj = item.get("cnpj", "")
            anomaly_scores[cnpj] = item.get("anomaly_combined", 0)

    # Load network scores (PageRank)
    pagerank_file = get_latest_file(bucket, "curated/network/pagerank/")
    pagerank_scores = {}
    if pagerank_file:
        content = download_from_s3(bucket, pagerank_file)
        data = json.loads(content)
        for node, score in data.items():
            if node.startswith("EMPRESA#"):
                cnpj = node.replace("EMPRESA#", "")
                pagerank_scores[cnpj] = score

    # Load empresa data
    empresas = []
    for obj in list_s3_objects(bucket, "processed/empresas/"):
        if obj["Key"].endswith(".json"):
            content = download_from_s3(bucket, obj["Key"])
            empresas.extend(json.loads(content))

    if not empresas:
        return {"total": 0, "note": "No empresa data"}

    scores = []
    table = get_dynamodb_table(table_name)

    for emp in empresas:
        cnpj = emp.get("cnpj", "")
        if not cnpj:
            continue

        # Get component scores
        score_anomaly = anomaly_scores.get(cnpj, 0)

        # PageRank score (normalize to 0-1)
        pr = pagerank_scores.get(cnpj, 0)
        max_pr = max(pagerank_scores.values()) if pagerank_scores else 1
        score_network = pr / max_pr if max_pr > 0 else 0

        # Rule-based scores
        # Empresa nova (< 2 anos) receiving emendas
        data_abertura = emp.get("data_abertura")
        if data_abertura:
            try:
                abertura = pd.to_datetime(data_abertura)
                age_days = (datetime.now() - abertura).days
                score_empresa_nova = max(0, 1 - (age_days / 730))  # 2 years
            except Exception:
                score_empresa_nova = 0
        else:
            score_empresa_nova = 0

        # Placeholder for other scores (would need more data)
        score_concentracao = 0
        score_doador = 0
        score_processos = 0

        # Calculate weighted total
        weights = WEIGHTS["empresa"]
        score_total = (
            weights["anomaly"] * score_anomaly +
            weights["concentracao"] * score_concentracao +
            weights["doador"] * score_doador +
            weights["empresa_nova"] * score_empresa_nova +
            weights["processos"] * score_processos
        )

        # Generate alerts
        alerts = []
        if score_anomaly > 0.7:
            alerts.append("ANOMALIA_ESTATISTICA_ALTA")
        if score_empresa_nova > 0.7:
            alerts.append("EMPRESA_MUITO_NOVA")
        if score_network > 0.8:
            alerts.append("ALTA_CENTRALIDADE_REDE")

        risk_score = RiskScore(
            entity_pk=f"EMPRESA#{cnpj}",
            entity_type="EMPRESA",
            score_total=score_total,
            score_anomaly=score_anomaly,
            score_concentracao=score_concentracao,
            score_doador=score_doador,
            score_empresa_nova=score_empresa_nova,
            score_processos=score_processos,
            alerts=alerts,
        )

        scores.append({
            "cnpj": cnpj,
            "razao_social": emp.get("razao_social"),
            **risk_score.model_dump(mode="json"),
            "risk_level": risk_score.risk_level,
        })

        # Update DynamoDB
        try:
            table.update_item(
                Key={"PK": f"EMPRESA#{cnpj}", "SK": "METADATA"},
                UpdateExpression="SET risk_score = :score, risk_level = :level, alerts = :alerts",
                ExpressionAttributeValues={
                    ":score": round(score_total, 4),
                    ":level": risk_score.risk_level,
                    ":alerts": alerts,
                },
            )
        except Exception as e:
            logger.warning(f"Error updating DynamoDB for {cnpj}: {e}")

    # Save full scores
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    key = f"curated/scores/empresas/scores_{timestamp}.json"
    upload_to_s3(scores, bucket, key)

    # Save top risk
    top_risk = sorted(scores, key=lambda x: x["score_total"], reverse=True)[:100]
    top_key = f"curated/scores/empresas/top_risk_{timestamp}.json"
    upload_to_s3(top_risk, bucket, top_key)

    return {
        "total_scored": len(scores),
        "high_risk": len([s for s in scores if s["score_total"] >= 0.6]),
        "scores_key": key,
        "top_risk_key": top_key,
    }


def calculate_parlamentar_scores(bucket: str, table_name: str) -> dict:
    """
    Calculate risk scores for parlamentares.

    Args:
        bucket: S3 bucket name
        table_name: DynamoDB table name

    Returns:
        Summary of score calculation
    """
    logger.info("Calculating parlamentar risk scores")

    # Load anomaly scores
    anomaly_file = get_latest_file(bucket, "curated/anomalias/parlamentares/full_scores_")
    anomaly_scores = {}
    if anomaly_file:
        content = download_from_s3(bucket, anomaly_file)
        for item in json.loads(content):
            parl_id = item.get("parlamentar_id", "")
            anomaly_scores[parl_id] = item.get("anomaly_combined", 0)

    # Load network scores
    pagerank_file = get_latest_file(bucket, "curated/network/pagerank/")
    pagerank_scores = {}
    if pagerank_file:
        content = download_from_s3(bucket, pagerank_file)
        data = json.loads(content)
        for node, score in data.items():
            if node.startswith("PARLAMENTAR#"):
                parl_id = node.replace("PARLAMENTAR#", "")
                pagerank_scores[parl_id] = score

    # Load parlamentar data
    parlamentares = []
    for obj in list_s3_objects(bucket, "processed/parlamentares/"):
        if obj["Key"].endswith(".json"):
            content = download_from_s3(bucket, obj["Key"])
            parlamentares.extend(json.loads(content))

    if not parlamentares:
        return {"total": 0, "note": "No parlamentar data"}

    scores = []
    table = get_dynamodb_table(table_name)

    for parl in parlamentares:
        parl_id = parl.get("id", "")
        if not parl_id:
            continue

        # Get component scores
        score_anomaly = anomaly_scores.get(parl_id, 0)

        # PageRank
        pr = pagerank_scores.get(parl_id, 0)
        max_pr = max(pagerank_scores.values()) if pagerank_scores else 1
        score_network = pr / max_pr if max_pr > 0 else 0

        # Placeholder scores (would need more data processing)
        score_concentracao = 0
        score_doador_fornecedor = 0
        score_fornecedores_novos = 0
        score_processos = 0

        # Calculate weighted total
        weights = WEIGHTS["parlamentar"]
        score_total = (
            weights["anomaly"] * score_anomaly +
            weights["concentracao_fornecedor"] * score_concentracao +
            weights["recebeu_doacao_fornecedor"] * score_doador_fornecedor +
            weights["fornecedores_novos"] * score_fornecedores_novos +
            weights["processos_fornecedores"] * score_processos
        )

        # Generate alerts
        alerts = []
        if score_anomaly > 0.7:
            alerts.append("ANOMALIA_ESTATISTICA_ALTA")
        if score_network > 0.9:
            alerts.append("ALTA_CENTRALIDADE_REDE")
        if score_doador_fornecedor > 0.5:
            alerts.append("POSSIVEL_CONFLITO_INTERESSE")

        risk_score = RiskScore(
            entity_pk=f"PARLAMENTAR#{parl_id}",
            entity_type="PARLAMENTAR",
            score_total=score_total,
            score_anomaly=score_anomaly,
            score_concentracao=score_concentracao,
            score_doador=score_doador_fornecedor,
            score_empresa_nova=score_fornecedores_novos,
            score_processos=score_processos,
            alerts=alerts,
        )

        scores.append({
            "parlamentar_id": parl_id,
            "nome": parl.get("nome"),
            "partido": parl.get("partido"),
            "uf": parl.get("uf"),
            **risk_score.model_dump(mode="json"),
            "risk_level": risk_score.risk_level,
        })

        # Update DynamoDB
        try:
            table.update_item(
                Key={"PK": f"PARLAMENTAR#{parl_id}", "SK": "METADATA"},
                UpdateExpression="SET risk_score = :score, risk_level = :level, alerts = :alerts",
                ExpressionAttributeValues={
                    ":score": round(score_total, 4),
                    ":level": risk_score.risk_level,
                    ":alerts": alerts,
                },
            )
        except Exception as e:
            logger.warning(f"Error updating DynamoDB for {parl_id}: {e}")

    # Save full scores
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    key = f"curated/scores/parlamentares/scores_{timestamp}.json"
    upload_to_s3(scores, bucket, key)

    # Save top risk
    top_risk = sorted(scores, key=lambda x: x["score_total"], reverse=True)[:100]
    top_key = f"curated/scores/parlamentares/top_risk_{timestamp}.json"
    upload_to_s3(top_risk, bucket, top_key)

    return {
        "total_scored": len(scores),
        "high_risk": len([s for s in scores if s["score_total"] >= 0.6]),
        "scores_key": key,
        "top_risk_key": top_key,
    }


def lambda_handler(event: dict, context: Any) -> dict:
    """
    Lambda handler for risk score calculation.

    Event parameters:
        - entities: List of entities to score (default: all)
                   Options: empresas, parlamentares

    Returns:
        Summary of score calculation results
    """
    logger.info(f"Starting score calculation with event: {event}")

    bucket = get_env("DATA_LAKE_BUCKET")
    table_name = get_env("GRAPH_TABLE")

    entities = event.get("entities", ["empresas", "parlamentares"])

    results = {
        "timestamp": datetime.utcnow().isoformat(),
    }

    calculators = {
        "empresas": calculate_empresa_scores,
        "parlamentares": calculate_parlamentar_scores,
    }

    for entity in entities:
        if entity in calculators:
            try:
                results[entity] = calculators[entity](bucket, table_name)
            except Exception as e:
                logger.error(f"Error calculating scores for {entity}: {e}")
                results[entity] = {"error": str(e)}

    logger.info(f"Score calculation completed: {results}")
    return results

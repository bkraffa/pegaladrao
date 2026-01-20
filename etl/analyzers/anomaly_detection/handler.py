"""
Anomaly Detection analyzer - identifies outliers and suspicious patterns.

Uses:
- Isolation Forest for multivariate outlier detection
- Statistical methods for univariate analysis
- Domain-specific rules
"""

import json
import logging
import os
from datetime import datetime, date
from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

from pegaladrao.models import FeaturesEmpresa, FeaturesParlamentar
from pegaladrao.utils import (
    get_env,
    download_from_s3,
    list_s3_objects,
    upload_to_s3,
)

logger = logging.getLogger()
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO"))


def compute_empresa_features(bucket: str) -> pd.DataFrame:
    """
    Compute features for empresa anomaly detection.

    Args:
        bucket: S3 bucket name

    Returns:
        DataFrame with empresa features
    """
    logger.info("Computing empresa features")

    # Load aggregated empresa data
    empresas = []
    for obj in list_s3_objects(bucket, "curated/agregados/empresas/"):
        if obj["Key"].endswith(".json"):
            content = download_from_s3(bucket, obj["Key"])
            empresas.extend(json.loads(content))

    if not empresas:
        # Try to build from raw data
        logger.info("No aggregated data, computing from raw data")
        return pd.DataFrame()

    df = pd.DataFrame(empresas)

    # Ensure numeric columns
    numeric_cols = ["valor_total", "qtd_pagamentos", "qtd_emendas", "valor_medio"]
    for col in numeric_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)

    # Compute age in days
    df["idade_empresa_dias"] = df["data_abertura"].apply(
        lambda x: (date.today() - pd.to_datetime(x).date()).days
        if pd.notna(x) else 3650  # Default 10 years if unknown
    )

    # Feature: empresa muito nova recebendo muitos recursos
    df["feature_empresa_nova"] = (df["idade_empresa_dias"] < 730) & (df["valor_total"] > df["valor_total"].median())

    # Feature: concentração de valor
    df["feature_concentracao_valor"] = df["valor_total"] / df["valor_total"].sum()

    # Feature: média de valor por emenda muito alta
    df["valor_por_emenda"] = df["valor_total"] / df["qtd_emendas"].replace(0, 1)
    valor_por_emenda_median = df["valor_por_emenda"].median()
    df["feature_valor_por_emenda_alto"] = df["valor_por_emenda"] > (2 * valor_por_emenda_median)

    logger.info(f"Computed features for {len(df)} empresas")
    return df


def compute_parlamentar_features(bucket: str) -> pd.DataFrame:
    """
    Compute features for parlamentar anomaly detection.

    Args:
        bucket: S3 bucket name

    Returns:
        DataFrame with parlamentar features
    """
    logger.info("Computing parlamentar features")

    # Load aggregated parlamentar data
    parlamentares = []
    for obj in list_s3_objects(bucket, "curated/agregados/parlamentares/"):
        if obj["Key"].endswith(".json"):
            content = download_from_s3(bucket, obj["Key"])
            parlamentares.extend(json.loads(content))

    if not parlamentares:
        return pd.DataFrame()

    df = pd.DataFrame(parlamentares)

    # Ensure numeric
    numeric_cols = ["qtd_emendas", "valor_empenhado_total", "valor_pago_total", "media_emenda"]
    for col in numeric_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)

    # Feature: valor muito acima da média
    df["feature_valor_acima_media"] = df["valor_empenhado_total"] > (2 * df["valor_empenhado_total"].mean())

    # Feature: concentração em poucos tipos
    if "valores_por_tipo" in df.columns:
        def calc_concentracao_tipo(x):
            if isinstance(x, dict) and x:
                valores = list(x.values())
                total = sum(valores)
                if total > 0:
                    return max(valores) / total
            return 0

        df["concentracao_tipo"] = df["valores_por_tipo"].apply(calc_concentracao_tipo)
        df["feature_concentracao_tipo"] = df["concentracao_tipo"] > 0.8

    # Feature: baixa taxa de liquidação
    df["feature_baixa_liquidacao"] = (df["pct_liquidado"] < 50) & (df["valor_empenhado_total"] > 0)

    logger.info(f"Computed features for {len(df)} parlamentares")
    return df


def run_isolation_forest(df: pd.DataFrame, feature_cols: list[str], contamination: float = 0.1) -> np.ndarray:
    """
    Run Isolation Forest for anomaly detection.

    Args:
        df: DataFrame with features
        feature_cols: Columns to use as features
        contamination: Expected proportion of outliers

    Returns:
        Array of anomaly scores (-1 for outliers, 1 for normal)
    """
    if df.empty or not feature_cols:
        return np.array([])

    # Filter to available columns
    available_cols = [c for c in feature_cols if c in df.columns]
    if not available_cols:
        return np.array([])

    X = df[available_cols].copy()

    # Handle missing values
    X = X.fillna(X.median())

    # Scale features
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X)

    # Run Isolation Forest
    clf = IsolationForest(
        contamination=contamination,
        random_state=42,
        n_estimators=100,
        n_jobs=-1,
    )

    predictions = clf.fit_predict(X_scaled)
    scores = clf.decision_function(X_scaled)

    # Normalize scores to 0-1 range (higher = more anomalous)
    anomaly_scores = 1 - (scores - scores.min()) / (scores.max() - scores.min() + 1e-10)

    return anomaly_scores


def detect_empresa_anomalies(bucket: str) -> dict:
    """
    Detect anomalies in empresa data.

    Args:
        bucket: S3 bucket name

    Returns:
        Summary of anomaly detection
    """
    logger.info("Detecting empresa anomalies")

    df = compute_empresa_features(bucket)

    if df.empty:
        return {"total": 0, "note": "No data available"}

    # Define features for Isolation Forest
    feature_cols = [
        "valor_total",
        "qtd_pagamentos",
        "qtd_emendas",
        "valor_medio",
        "idade_empresa_dias",
        "valor_por_emenda",
    ]

    # Run anomaly detection
    anomaly_scores = run_isolation_forest(df, feature_cols, contamination=0.1)

    if len(anomaly_scores) > 0:
        df["anomaly_score"] = anomaly_scores
    else:
        df["anomaly_score"] = 0

    # Combine with rule-based features
    df["anomaly_combined"] = df["anomaly_score"]

    # Boost score for rule-based anomalies
    if "feature_empresa_nova" in df.columns:
        df.loc[df["feature_empresa_nova"], "anomaly_combined"] += 0.2
    if "feature_valor_por_emenda_alto" in df.columns:
        df.loc[df["feature_valor_por_emenda_alto"], "anomaly_combined"] += 0.1

    # Clip to 0-1
    df["anomaly_combined"] = df["anomaly_combined"].clip(0, 1)

    # Get top anomalies
    df_sorted = df.sort_values("anomaly_combined", ascending=False)
    top_anomalies = df_sorted.head(100).to_dict(orient="records")

    # Save results
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    key = f"curated/anomalias/empresas/anomalias_{timestamp}.json"
    upload_to_s3(top_anomalies, bucket, key)

    # Save full results
    full_key = f"curated/anomalias/empresas/full_scores_{timestamp}.json"
    upload_to_s3(df_sorted.to_dict(orient="records"), bucket, full_key)

    return {
        "total_analyzed": len(df),
        "total_anomalies": int((df["anomaly_combined"] > 0.5).sum()),
        "top_anomalies_key": key,
        "full_scores_key": full_key,
    }


def detect_parlamentar_anomalies(bucket: str) -> dict:
    """
    Detect anomalies in parlamentar data.

    Args:
        bucket: S3 bucket name

    Returns:
        Summary of anomaly detection
    """
    logger.info("Detecting parlamentar anomalies")

    df = compute_parlamentar_features(bucket)

    if df.empty:
        return {"total": 0, "note": "No data available"}

    # Define features
    feature_cols = [
        "qtd_emendas",
        "valor_empenhado_total",
        "media_emenda",
        "pct_liquidado",
        "pct_pago",
    ]

    # Run anomaly detection
    anomaly_scores = run_isolation_forest(df, feature_cols, contamination=0.1)

    if len(anomaly_scores) > 0:
        df["anomaly_score"] = anomaly_scores
    else:
        df["anomaly_score"] = 0

    # Combine with rules
    df["anomaly_combined"] = df["anomaly_score"]

    if "feature_valor_acima_media" in df.columns:
        df.loc[df["feature_valor_acima_media"], "anomaly_combined"] += 0.15
    if "feature_concentracao_tipo" in df.columns:
        df.loc[df["feature_concentracao_tipo"], "anomaly_combined"] += 0.1
    if "feature_baixa_liquidacao" in df.columns:
        df.loc[df["feature_baixa_liquidacao"], "anomaly_combined"] += 0.1

    df["anomaly_combined"] = df["anomaly_combined"].clip(0, 1)

    # Save
    df_sorted = df.sort_values("anomaly_combined", ascending=False)
    top_anomalies = df_sorted.head(100).to_dict(orient="records")

    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    key = f"curated/anomalias/parlamentares/anomalias_{timestamp}.json"
    upload_to_s3(top_anomalies, bucket, key)

    full_key = f"curated/anomalias/parlamentares/full_scores_{timestamp}.json"
    upload_to_s3(df_sorted.to_dict(orient="records"), bucket, full_key)

    return {
        "total_analyzed": len(df),
        "total_anomalies": int((df["anomaly_combined"] > 0.5).sum()),
        "top_anomalies_key": key,
        "full_scores_key": full_key,
    }


def lambda_handler(event: dict, context: Any) -> dict:
    """
    Lambda handler for anomaly detection.

    Event parameters:
        - entities: List of entities to analyze (default: all)
                   Options: empresas, parlamentares

    Returns:
        Summary of anomaly detection results
    """
    logger.info(f"Starting anomaly detection with event: {event}")

    bucket = get_env("DATA_LAKE_BUCKET")

    entities = event.get("entities", ["empresas", "parlamentares"])

    results = {
        "timestamp": datetime.utcnow().isoformat(),
    }

    detectors = {
        "empresas": detect_empresa_anomalies,
        "parlamentares": detect_parlamentar_anomalies,
    }

    for entity in entities:
        if entity in detectors:
            try:
                results[entity] = detectors[entity](bucket)
            except Exception as e:
                logger.error(f"Error detecting anomalies for {entity}: {e}")
                results[entity] = {"error": str(e)}

    logger.info(f"Anomaly detection completed: {results}")
    return results

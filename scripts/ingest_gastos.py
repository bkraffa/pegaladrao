#!/usr/bin/env python3
"""
Ingestor de gastos parlamentares (Cota Parlamentar).

Baixa despesas de gabinete de deputados e senadores:
- Passagens aéreas
- Combustíveis
- Alimentação
- Hospedagem
- Serviços postais
- Consultorias
- Etc.

Fonte: API da Câmara e Senado
"""

import json
import os
import time
from datetime import datetime
from pathlib import Path

import requests

# Paths
SCRIPT_DIR = Path(__file__).parent
PROJECT_DIR = SCRIPT_DIR.parent
DATA_DIR = PROJECT_DIR / "data"

# API URLs
CAMARA_API = "https://dadosabertos.camara.leg.br/api/v2"
SENADO_API = "https://legis.senado.leg.br/dadosabertos"


def log(message: str, level: str = "INFO"):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{timestamp}] [{level}] {message}")


def save_json(data, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    log(f"Saved {len(data)} records to {path}")


def load_json(path: Path):
    with open(path) as f:
        return json.load(f)


# ============================================================================
# CÂMARA DOS DEPUTADOS - DESPESAS
# ============================================================================

def fetch_deputados_ids() -> list:
    """Get list of deputado IDs from processed data."""
    parlamentares_dir = DATA_DIR / "processed" / "parlamentares"

    ids = []
    for f in parlamentares_dir.glob("*.json"):
        data = load_json(f)
        for p in data:
            if p.get("cargo") == "deputado_federal":
                # Extract numeric ID from "DEP_123456"
                dep_id = p.get("id", "").replace("DEP_", "")
                if dep_id.isdigit():
                    ids.append(int(dep_id))

    return list(set(ids))


def fetch_deputado_despesas(deputado_id: int, ano: int, mes: int = None) -> list:
    """Fetch expenses for a specific deputado."""
    url = f"{CAMARA_API}/deputados/{deputado_id}/despesas"
    params = {"ano": ano, "itens": 100, "pagina": 1}
    if mes:
        params["mes"] = mes

    headers = {"Accept": "application/json"}

    all_despesas = []

    while True:
        try:
            response = requests.get(url, params=params, headers=headers, timeout=60)
            response.raise_for_status()
            data = response.json()

            despesas = data.get("dados", [])
            if not despesas:
                break

            # Add deputado_id to each record
            for d in despesas:
                d["deputadoId"] = deputado_id

            all_despesas.extend(despesas)

            # Check if there are more pages
            links = data.get("links", [])
            has_next = any(link.get("rel") == "next" for link in links)

            if not has_next:
                break

            params["pagina"] += 1
            time.sleep(0.5)  # Rate limiting

        except requests.exceptions.HTTPError as e:
            if e.response.status_code == 404:
                break
            raise
        except Exception as e:
            log(f"Error fetching despesas for {deputado_id}: {e}", "WARN")
            break

    return all_despesas


def ingest_despesas_deputados(ano: int, max_deputados: int = None) -> dict:
    """Ingest expenses for all deputados."""
    log(f"Ingesting despesas for year {ano}...")

    # Get deputado IDs
    deputado_ids = fetch_deputados_ids()
    log(f"Found {len(deputado_ids)} deputados")

    if max_deputados:
        deputado_ids = deputado_ids[:max_deputados]
        log(f"Limited to {max_deputados} deputados")

    all_despesas = []
    errors = 0

    for i, dep_id in enumerate(deputado_ids):
        try:
            despesas = fetch_deputado_despesas(dep_id, ano)
            all_despesas.extend(despesas)

            if (i + 1) % 50 == 0:
                log(f"  Processed {i + 1}/{len(deputado_ids)} deputados ({len(all_despesas)} despesas)")

            time.sleep(0.3)  # Rate limiting

        except Exception as e:
            errors += 1
            if errors > 10:
                log(f"Too many errors, stopping", "ERROR")
                break

    if all_despesas:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = DATA_DIR / "raw" / "camara" / "despesas" / f"despesas_{ano}_{timestamp}.json"
        save_json(all_despesas, path)

    return {
        "ano": ano,
        "deputados_processados": len(deputado_ids),
        "total_despesas": len(all_despesas),
        "errors": errors,
    }


# ============================================================================
# ANÁLISE DE GASTOS SUSPEITOS
# ============================================================================

def analyze_despesas(ano: int) -> dict:
    """Analyze expenses for suspicious patterns."""
    log(f"Analyzing despesas for {ano}...")

    # Load despesas
    despesas_dir = DATA_DIR / "raw" / "camara" / "despesas"
    all_despesas = []

    for f in despesas_dir.glob(f"despesas_{ano}_*.json"):
        all_despesas.extend(load_json(f))

    if not all_despesas:
        return {"error": "No data found"}

    # Analysis
    analysis = {
        "total_despesas": len(all_despesas),
        "valor_total": 0,
        "by_tipo": {},
        "by_deputado": {},
        "top_fornecedores": {},
        "suspicious": [],
    }

    for d in all_despesas:
        valor = d.get("valorDocumento", 0) or 0
        if isinstance(valor, str):
            valor = float(valor.replace(",", "."))

        analysis["valor_total"] += valor

        # By tipo
        tipo = d.get("tipoDespesa", "OUTROS")
        if tipo not in analysis["by_tipo"]:
            analysis["by_tipo"][tipo] = {"count": 0, "valor": 0}
        analysis["by_tipo"][tipo]["count"] += 1
        analysis["by_tipo"][tipo]["valor"] += valor

        # By deputado
        dep_id = str(d.get("deputadoId", ""))
        if dep_id not in analysis["by_deputado"]:
            analysis["by_deputado"][dep_id] = {"count": 0, "valor": 0}
        analysis["by_deputado"][dep_id]["count"] += 1
        analysis["by_deputado"][dep_id]["valor"] += valor

        # By fornecedor
        fornecedor = d.get("nomeFornecedor", "DESCONHECIDO")
        cnpj = d.get("cnpjCpfFornecedor", "")
        key = f"{cnpj}|{fornecedor}"
        if key not in analysis["top_fornecedores"]:
            analysis["top_fornecedores"][key] = {"count": 0, "valor": 0, "nome": fornecedor, "cnpj": cnpj}
        analysis["top_fornecedores"][key]["count"] += 1
        analysis["top_fornecedores"][key]["valor"] += valor

        # Flag suspicious (high value single transactions)
        if valor > 50000:
            analysis["suspicious"].append({
                "deputadoId": dep_id,
                "valor": valor,
                "tipo": tipo,
                "fornecedor": fornecedor,
                "data": d.get("dataDocumento"),
            })

    # Sort and limit
    analysis["by_tipo"] = dict(sorted(
        analysis["by_tipo"].items(),
        key=lambda x: x[1]["valor"],
        reverse=True
    ))

    analysis["top_fornecedores"] = dict(sorted(
        analysis["top_fornecedores"].items(),
        key=lambda x: x[1]["valor"],
        reverse=True
    )[:50])

    analysis["top_gastadores"] = dict(sorted(
        analysis["by_deputado"].items(),
        key=lambda x: x[1]["valor"],
        reverse=True
    )[:20])

    del analysis["by_deputado"]  # Remove full list, keep only top

    # Save analysis
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = DATA_DIR / "curated" / f"analise_despesas_{ano}_{timestamp}.json"
    save_json(analysis, path)

    return analysis


# ============================================================================
# MAIN
# ============================================================================

def main():
    import argparse

    parser = argparse.ArgumentParser(description="Ingest gastos parlamentares")
    parser.add_argument("--anos", default="2024,2023",
                        help="Anos para buscar (comma-separated)")
    parser.add_argument("--max-deputados", type=int,
                        help="Limit number of deputados (for testing)")
    parser.add_argument("--analyze", action="store_true",
                        help="Run analysis after ingestion")

    args = parser.parse_args()

    anos = [int(a.strip()) for a in args.anos.split(",")]

    results = {}

    for ano in anos:
        log(f"\n{'=' * 60}")
        log(f"Processing year {ano}")
        log(f"{'=' * 60}")

        result = ingest_despesas_deputados(ano, args.max_deputados)
        results[ano] = result

        log(f"Year {ano}: {result}")

        if args.analyze:
            analysis = analyze_despesas(ano)
            log(f"\nAnalysis for {ano}:")
            log(f"  Total: R$ {analysis.get('valor_total', 0):,.2f}")
            log(f"  Transactions: {analysis.get('total_despesas', 0):,}")
            log(f"  Suspicious (>R$50k): {len(analysis.get('suspicious', []))}")

    log(f"\n{'=' * 60}")
    log("INGESTION COMPLETE")
    log(f"{'=' * 60}")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()

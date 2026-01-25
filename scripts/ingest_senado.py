#!/usr/bin/env python3
"""
Ingestor de dados do Senado Federal.

Baixa:
- Gastos de gabinete (CEAPS - Cota para Exercício da Atividade Parlamentar)
- Funcionários de gabinete
- Dados complementares

Fonte: Portal da Transparência do Senado
https://www12.senado.leg.br/transparencia/
"""

import json
import time
from datetime import datetime
from pathlib import Path

import requests

# Paths
SCRIPT_DIR = Path(__file__).parent
PROJECT_DIR = SCRIPT_DIR.parent
DATA_DIR = PROJECT_DIR / "data"

# APIs
SENADO_TRANSPARENCIA = "https://www12.senado.leg.br/transparencia/api"
SENADO_DADOS = "https://legis.senado.leg.br/dadosabertos"


def log(message: str, level: str = "INFO"):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{timestamp}] [{level}] {message}")


def save_json(data, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    log(f"Saved {len(data) if isinstance(data, list) else 'data'} to {path}")


def load_json(path: Path):
    with open(path) as f:
        return json.load(f)


def fetch_senadores() -> list:
    """Get list of current senators."""
    senadores_dir = DATA_DIR / "raw" / "senado" / "senadores"
    senadores = []
    for f in senadores_dir.glob("*.json"):
        senadores.extend(load_json(f))
    return senadores


def fetch_ceaps(ano: int) -> list:
    """
    Fetch CEAPS (expenses) data from Senado Transparencia.
    CEAPS = Cota para Exercício da Atividade Parlamentar dos Senadores
    """
    log(f"Fetching CEAPS for {ano}...")

    # Try different endpoints
    urls = [
        f"https://www6g.senado.leg.br/transparencia/sen/ceaps/{ano}",
        f"https://www12.senado.leg.br/transparencia/sen/ceaps/despesas?ano={ano}",
    ]

    headers = {
        "Accept": "application/json",
        "User-Agent": "Mozilla/5.0 Tatu/1.0"
    }

    for url in urls:
        try:
            response = requests.get(url, headers=headers, timeout=60)
            if response.status_code == 200:
                data = response.json()
                if isinstance(data, list):
                    return data
                elif isinstance(data, dict) and "despesas" in data:
                    return data["despesas"]
        except Exception as e:
            log(f"  Error with {url}: {e}", "WARN")
            continue

    # Try CSV download as fallback
    csv_url = f"https://www6g.senado.leg.br/transparencia/sen/ceaps/{ano}/csv"
    try:
        response = requests.get(csv_url, headers=headers, timeout=120)
        if response.status_code == 200:
            import csv
            import io
            content = response.content.decode('utf-8-sig')
            reader = csv.DictReader(io.StringIO(content), delimiter=';')
            return list(reader)
    except Exception as e:
        log(f"  CSV fallback failed: {e}", "WARN")

    return []


def fetch_funcionarios_senado() -> list:
    """
    Fetch funcionarios do gabinete dos senadores.
    """
    log("Fetching funcionários do Senado...")

    senadores = fetch_senadores()
    all_funcionarios = []

    for i, sen in enumerate(senadores):
        sen_id = sen.get("id", "")
        if not sen_id:
            continue

        # Endpoint de funcionários
        url = f"https://legis.senado.leg.br/dadosabertos/senador/{sen_id}/funcionarios"
        headers = {"Accept": "application/json"}

        try:
            response = requests.get(url, headers=headers, timeout=30)
            if response.status_code == 200:
                data = response.json()

                # Parse response structure
                funcionarios = []
                if isinstance(data, dict):
                    # Try different response structures
                    func_data = data.get("Funcionarios", data.get("funcionarios", data.get("dados", [])))
                    if isinstance(func_data, dict):
                        func_data = func_data.get("Funcionario", func_data.get("funcionario", []))
                    if isinstance(func_data, list):
                        funcionarios = func_data
                    elif isinstance(func_data, dict):
                        funcionarios = [func_data]
                elif isinstance(data, list):
                    funcionarios = data

                # Enrich with senator info
                for f in funcionarios:
                    f["senadorId"] = sen_id
                    f["senadorNome"] = sen.get("nome", "")
                    f["senadorPartido"] = sen.get("partido", "")
                    f["senadorUf"] = sen.get("uf", "")

                all_funcionarios.extend(funcionarios)

            time.sleep(0.5)

        except Exception as e:
            log(f"  Error fetching for {sen.get('nome', sen_id)}: {e}", "WARN")

        if (i + 1) % 20 == 0:
            log(f"  Processed {i + 1}/{len(senadores)} senadores ({len(all_funcionarios)} funcionários)")

    return all_funcionarios


def ingest_ceaps(anos: list) -> dict:
    """Ingest CEAPS data for multiple years."""
    log("=" * 60)
    log("INGESTÃO DE CEAPS (GASTOS DO SENADO)")
    log("=" * 60)

    results = {}
    all_despesas = []

    for ano in anos:
        despesas = fetch_ceaps(ano)
        log(f"  {ano}: {len(despesas)} registros")

        # Normalize field names
        for d in despesas:
            d["ano"] = ano

        all_despesas.extend(despesas)
        results[ano] = len(despesas)

        time.sleep(1)

    if all_despesas:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = DATA_DIR / "raw" / "senado" / "ceaps" / f"ceaps_{timestamp}.json"
        save_json(all_despesas, path)

    results["total"] = len(all_despesas)
    return results


def ingest_funcionarios_senado() -> dict:
    """Ingest funcionarios data."""
    log("=" * 60)
    log("INGESTÃO DE FUNCIONÁRIOS DO SENADO")
    log("=" * 60)

    funcionarios = fetch_funcionarios_senado()

    if funcionarios:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = DATA_DIR / "raw" / "senado" / "funcionarios" / f"funcionarios_{timestamp}.json"
        save_json(funcionarios, path)

    return {
        "total_funcionarios": len(funcionarios),
        "senadores_com_dados": len(set(f.get("senadorId") for f in funcionarios)),
    }


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Ingest Senado data")
    parser.add_argument("--ceaps", action="store_true", help="Download CEAPS (expenses)")
    parser.add_argument("--funcionarios", action="store_true", help="Download funcionarios")
    parser.add_argument("--anos", default="2024,2023", help="Anos para CEAPS")
    parser.add_argument("--all", action="store_true", help="Download everything")

    args = parser.parse_args()

    if args.all or args.ceaps:
        anos = [int(a.strip()) for a in args.anos.split(",")]
        result = ingest_ceaps(anos)
        print(f"\nCEAPS: {json.dumps(result, indent=2)}")

    if args.all or args.funcionarios:
        result = ingest_funcionarios_senado()
        print(f"\nFuncionários: {json.dumps(result, indent=2)}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
Ingestor de dados de funcionários de gabinete.

Baixa dados dos funcionários/secretários de cada deputado para análise de:
- Nepotismo (familiares contratados)
- Funcionários fantasmas
- Trocas de favor entre gabinetes
- Qualificação incompatível com cargo

Fonte: Download direto do Portal de Dados Abertos da Câmara dos Deputados
URL: http://dadosabertos.camara.leg.br/arquivos/funcionarios/json/funcionarios.json
"""

import json
import re
import unicodedata
from datetime import datetime
from pathlib import Path

import requests

# Paths
SCRIPT_DIR = Path(__file__).parent
PROJECT_DIR = SCRIPT_DIR.parent
DATA_DIR = PROJECT_DIR / "data"

# Download URL (the API endpoint doesn't work, use direct download)
FUNCIONARIOS_URL = "http://dadosabertos.camara.leg.br/arquivos/funcionarios/json/funcionarios.json"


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


def normalize_text(text: str) -> str:
    if not text:
        return ""
    text = unicodedata.normalize('NFKD', str(text))
    text = text.encode('ASCII', 'ignore').decode('ASCII')
    return text.upper().strip()


def get_deputados_dict() -> dict:
    """Get dict of deputado ID -> info from processed data."""
    parlamentares_dir = DATA_DIR / "raw" / "camara" / "deputados"

    deputados = {}
    for f in parlamentares_dir.glob("*.json"):
        data = load_json(f)
        for p in data:
            dep_id = str(p.get("id", ""))
            if dep_id:
                deputados[dep_id] = {
                    "id": dep_id,
                    "nome": p.get("nome", ""),
                    "partido": p.get("siglaPartido", ""),
                    "uf": p.get("siglaUf", ""),
                }

    return deputados


def extract_deputado_id(uri_lotacao: str) -> str:
    """Extract deputado ID from uriLotacao field."""
    if not uri_lotacao:
        return ""
    # URI format: https://dadosabertos.camara.leg.br/api/v2/deputados/220594
    match = re.search(r'/deputados/(\d+)', uri_lotacao)
    return match.group(1) if match else ""


def download_funcionarios() -> list:
    """Download funcionarios data from direct link."""
    log(f"Downloading funcionários from {FUNCIONARIOS_URL}...")

    try:
        response = requests.get(FUNCIONARIOS_URL, timeout=120)
        response.raise_for_status()
        data = response.json()

        funcionarios = data.get("dados", data) if isinstance(data, dict) else data
        log(f"Downloaded {len(funcionarios)} funcionários")
        return funcionarios

    except Exception as e:
        log(f"Error downloading funcionários: {e}", "ERROR")
        return []


def process_funcionarios(funcionarios: list, deputados: dict) -> list:
    """Process funcionarios, enriching with deputado info."""
    log("Processing funcionários...")

    # Filter only Secretários Parlamentares (gabinete employees)
    secretarios = [
        f for f in funcionarios
        if f.get("grupo") == "Secretário Parlamentar"
    ]
    log(f"Found {len(secretarios)} Secretários Parlamentares")

    processed = []
    deputados_ids = set()

    for func in secretarios:
        # Extract deputado ID from uriLotacao
        dep_id = extract_deputado_id(func.get("uriLotacao", ""))

        if dep_id:
            deputados_ids.add(dep_id)
            dep_info = deputados.get(dep_id, {})

            # Enrich with deputado info
            func["deputadoId"] = dep_id
            func["deputadoNome"] = dep_info.get("nome", func.get("lotacao", "").split(" - ")[-1] if " - " in func.get("lotacao", "") else "")
            func["deputadoPartido"] = dep_info.get("partido", "")
            func["deputadoUf"] = dep_info.get("uf", "")

        processed.append(func)

    log(f"Processed {len(processed)} funcionários for {len(deputados_ids)} deputados")
    return processed


def ingest_funcionarios() -> dict:
    """Ingest employee data."""
    log("=" * 60)
    log("INGESTING FUNCIONÁRIOS DE GABINETE")
    log("=" * 60)

    # Check for existing downloaded file
    existing_file = DATA_DIR / "raw" / "camara" / "funcionarios" / "funcionarios_camara.json"

    if existing_file.exists():
        log(f"Using existing file: {existing_file}")
        data = load_json(existing_file)
        funcionarios = data.get("dados", data) if isinstance(data, dict) else data
    else:
        funcionarios = download_funcionarios()
        if funcionarios:
            # Save raw data
            raw_path = DATA_DIR / "raw" / "camara" / "funcionarios" / "funcionarios_camara.json"
            save_json({"dados": funcionarios}, raw_path)

    if not funcionarios:
        return {"error": "No funcionarios data available"}

    # Get deputados info for enrichment
    deputados = get_deputados_dict()
    log(f"Loaded {len(deputados)} deputados for enrichment")

    # Process
    processed = process_funcionarios(funcionarios, deputados)

    # Save processed data
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = DATA_DIR / "raw" / "camara" / "funcionarios" / f"secretarios_parlamentares_{timestamp}.json"
    save_json(processed, path)

    # Stats
    deputados_with_staff = len(set(f.get("deputadoId") for f in processed if f.get("deputadoId")))

    return {
        "total_funcionarios_baixados": len(funcionarios),
        "secretarios_parlamentares": len(processed),
        "deputados_com_funcionarios": deputados_with_staff,
    }


def main():
    result = ingest_funcionarios()

    log(f"\n{'=' * 60}")
    log("INGESTION COMPLETE")
    log(f"{'=' * 60}")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

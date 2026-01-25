#!/usr/bin/env python3
"""
Ingestor de dados do TSE - Doações de Campanha.

Baixa e processa dados de prestação de contas eleitorais.
Fonte: https://dadosabertos.tse.jus.br/

Permite cruzar:
- Quem doou para a campanha do parlamentar
- Se doadores são também fornecedores ou beneficiários de emendas
"""

import csv
import io
import json
import os
import zipfile
from datetime import datetime
from pathlib import Path
from urllib.request import urlopen, Request

import requests

# Paths
SCRIPT_DIR = Path(__file__).parent
PROJECT_DIR = SCRIPT_DIR.parent
DATA_DIR = PROJECT_DIR / "data"

# TSE URLs
TSE_BASE = "https://cdn.tse.jus.br/estatistica/sead/odsele"


def log(message: str, level: str = "INFO"):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{timestamp}] [{level}] {message}")


def save_json(data, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    log(f"Saved {len(data)} records to {path}")


def download_file(url: str) -> bytes:
    """Download file from URL."""
    log(f"Downloading: {url}")
    headers = {"User-Agent": "Mozilla/5.0 Tatu/1.0"}
    response = requests.get(url, headers=headers, timeout=300)
    response.raise_for_status()
    return response.content


def extract_csv_from_zip(zip_content: bytes, filename_pattern: str = None) -> list:
    """Extract and parse CSV from ZIP file."""
    records = []

    with zipfile.ZipFile(io.BytesIO(zip_content)) as zf:
        for name in zf.namelist():
            if name.endswith(".csv"):
                if filename_pattern and filename_pattern.lower() not in name.lower():
                    continue

                log(f"  Extracting: {name}")
                with zf.open(name) as f:
                    # Try different encodings
                    content = f.read()
                    for encoding in ["utf-8", "latin-1", "cp1252"]:
                        try:
                            text = content.decode(encoding)
                            break
                        except:
                            continue

                    # Parse CSV
                    reader = csv.DictReader(io.StringIO(text), delimiter=";")
                    for row in reader:
                        records.append(row)

    return records


def process_receitas(records: list, ano: int) -> list:
    """Process campaign donation records."""
    doacoes = []

    # Cargos de interesse (parlamentares federais)
    cargos_interesse = ["DEPUTADO FEDERAL", "SENADOR"]

    for r in records:
        cargo = r.get("DS_CARGO", "").upper()
        if cargo not in cargos_interesse:
            continue

        # Parse valor
        valor_str = r.get("VR_RECEITA", "0").replace(".", "").replace(",", ".")
        try:
            valor = float(valor_str)
        except:
            valor = 0

        if valor <= 0:
            continue

        doacao = {
            "ano_eleicao": ano,
            "receptor_nome": r.get("NM_CANDIDATO", ""),
            "receptor_cpf": r.get("NR_CPF_CANDIDATO", ""),
            "receptor_partido": r.get("SG_PARTIDO", ""),
            "receptor_uf": r.get("SG_UF", ""),
            "receptor_cargo": cargo,
            "doador_nome": r.get("NM_DOADOR", r.get("NM_DOADOR_ORIGINARIO", "")),
            "doador_cpf_cnpj": r.get("NR_CPF_CNPJ_DOADOR", ""),
            "doador_tipo": "PF" if len(r.get("NR_CPF_CNPJ_DOADOR", "")) <= 11 else "PJ",
            "valor": valor,
            "origem": r.get("DS_ORIGEM_RECEITA", ""),
            "fonte": r.get("DS_FONTE_RECEITA", ""),
            "data": r.get("DT_RECEITA", ""),
        }
        doacoes.append(doacao)

    return doacoes


def ingest_receitas_candidatos(ano: int) -> dict:
    """Ingest campaign donations for a specific election year."""
    log(f"Ingesting TSE receitas for {ano}...")

    # URL pattern for campaign finance data
    url = f"{TSE_BASE}/prestacao_contas/prestacao_de_contas_eleitorais_candidatos_{ano}.zip"

    try:
        content = download_file(url)
    except requests.exceptions.HTTPError as e:
        if e.response.status_code == 404:
            # Try alternative URL pattern
            url = f"{TSE_BASE}/prestacao_contas/receitas_candidatos_{ano}.zip"
            try:
                content = download_file(url)
            except:
                log(f"No data found for {ano}", "WARN")
                return {"error": f"No data for {ano}"}
        else:
            raise

    # Extract and process
    records = extract_csv_from_zip(content, "receita")
    log(f"  Extracted {len(records)} raw records")

    doacoes = process_receitas(records, ano)
    log(f"  Processed {len(doacoes)} donations to federal candidates")

    if doacoes:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = DATA_DIR / "raw" / "tse" / "doacoes" / f"doacoes_{ano}_{timestamp}.json"
        save_json(doacoes, path)

        # Summary stats
        total_valor = sum(d["valor"] for d in doacoes)
        doadores_pf = sum(1 for d in doacoes if d["doador_tipo"] == "PF")
        doadores_pj = sum(1 for d in doacoes if d["doador_tipo"] == "PJ")

        return {
            "ano": ano,
            "total_doacoes": len(doacoes),
            "valor_total": total_valor,
            "doadores_pf": doadores_pf,
            "doadores_pj": doadores_pj,
            "path": str(path),
        }

    return {"ano": ano, "total": 0}


def ingest_candidatos(ano: int) -> dict:
    """Ingest candidate data for matching."""
    log(f"Ingesting TSE candidatos for {ano}...")

    url = f"{TSE_BASE}/consulta_cand/consulta_cand_{ano}.zip"

    try:
        content = download_file(url)
    except:
        log(f"No candidatos data for {ano}", "WARN")
        return {"error": f"No data for {ano}"}

    records = extract_csv_from_zip(content, "cand")
    log(f"  Extracted {len(records)} raw records")

    # Filter federal candidates
    cargos_interesse = ["DEPUTADO FEDERAL", "SENADOR"]
    candidatos = []

    for r in records:
        cargo = r.get("DS_CARGO", "").upper()
        if cargo not in cargos_interesse:
            continue

        candidatos.append({
            "ano_eleicao": ano,
            "nome": r.get("NM_CANDIDATO", ""),
            "nome_urna": r.get("NM_URNA_CANDIDATO", ""),
            "cpf": r.get("NR_CPF_CANDIDATO", ""),
            "partido": r.get("SG_PARTIDO", ""),
            "uf": r.get("SG_UF", ""),
            "cargo": cargo,
            "situacao": r.get("DS_SITUACAO_CANDIDATURA", ""),
            "resultado": r.get("DS_SIT_TOT_TURNO", ""),
        })

    if candidatos:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = DATA_DIR / "raw" / "tse" / "candidatos" / f"candidatos_{ano}_{timestamp}.json"
        save_json(candidatos, path)

        return {
            "ano": ano,
            "total_candidatos": len(candidatos),
            "path": str(path),
        }

    return {"ano": ano, "total": 0}


def analyze_doacoes() -> dict:
    """Analyze donation patterns."""
    log("Analyzing donations...")

    doacoes_dir = DATA_DIR / "raw" / "tse" / "doacoes"
    if not doacoes_dir.exists():
        return {"error": "No donation data"}

    all_doacoes = []
    for f in doacoes_dir.glob("*.json"):
        all_doacoes.extend(json.load(open(f)))

    if not all_doacoes:
        return {"error": "No donations found"}

    # Analysis
    analysis = {
        "total_doacoes": len(all_doacoes),
        "valor_total": sum(d["valor"] for d in all_doacoes),
        "by_partido": {},
        "by_uf": {},
        "top_doadores_pj": {},
        "top_receptores": {},
    }

    for d in all_doacoes:
        # By partido
        partido = d.get("receptor_partido", "")
        if partido not in analysis["by_partido"]:
            analysis["by_partido"][partido] = {"count": 0, "valor": 0}
        analysis["by_partido"][partido]["count"] += 1
        analysis["by_partido"][partido]["valor"] += d["valor"]

        # By UF
        uf = d.get("receptor_uf", "")
        if uf not in analysis["by_uf"]:
            analysis["by_uf"][uf] = {"count": 0, "valor": 0}
        analysis["by_uf"][uf]["count"] += 1
        analysis["by_uf"][uf]["valor"] += d["valor"]

        # Top doadores PJ
        if d["doador_tipo"] == "PJ":
            cnpj = d.get("doador_cpf_cnpj", "")
            nome = d.get("doador_nome", "")
            key = f"{cnpj}|{nome}"
            if key not in analysis["top_doadores_pj"]:
                analysis["top_doadores_pj"][key] = {"cnpj": cnpj, "nome": nome, "valor": 0, "receptores": set()}
            analysis["top_doadores_pj"][key]["valor"] += d["valor"]
            analysis["top_doadores_pj"][key]["receptores"].add(d.get("receptor_nome", ""))

        # Top receptores
        receptor = d.get("receptor_nome", "")
        if receptor not in analysis["top_receptores"]:
            analysis["top_receptores"][receptor] = {"valor": 0, "num_doadores": 0, "partido": d.get("receptor_partido", "")}
        analysis["top_receptores"][receptor]["valor"] += d["valor"]
        analysis["top_receptores"][receptor]["num_doadores"] += 1

    # Convert sets and sort
    for key in analysis["top_doadores_pj"]:
        analysis["top_doadores_pj"][key]["num_receptores"] = len(analysis["top_doadores_pj"][key]["receptores"])
        del analysis["top_doadores_pj"][key]["receptores"]

    analysis["top_doadores_pj"] = dict(sorted(
        analysis["top_doadores_pj"].items(),
        key=lambda x: x[1]["valor"],
        reverse=True
    )[:30])

    analysis["top_receptores"] = dict(sorted(
        analysis["top_receptores"].items(),
        key=lambda x: x[1]["valor"],
        reverse=True
    )[:30])

    analysis["by_partido"] = dict(sorted(
        analysis["by_partido"].items(),
        key=lambda x: x[1]["valor"],
        reverse=True
    ))

    # Save
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = DATA_DIR / "curated" / f"analise_doacoes_{timestamp}.json"
    save_json(analysis, path)

    return analysis


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Ingest TSE campaign finance data")
    parser.add_argument("--anos", default="2022,2018",
                        help="Election years (comma-separated)")
    parser.add_argument("--candidatos", action="store_true",
                        help="Also download candidate data")
    parser.add_argument("--analyze", action="store_true",
                        help="Run analysis after ingestion")

    args = parser.parse_args()

    anos = [int(a.strip()) for a in args.anos.split(",")]
    results = {"receitas": {}, "candidatos": {}}

    for ano in anos:
        log(f"\n{'=' * 60}")
        log(f"Processing election year {ano}")
        log(f"{'=' * 60}")

        # Ingest donations
        results["receitas"][ano] = ingest_receitas_candidatos(ano)

        # Optionally ingest candidates
        if args.candidatos:
            results["candidatos"][ano] = ingest_candidatos(ano)

    if args.analyze:
        log(f"\n{'=' * 60}")
        log("ANALYSIS")
        log(f"{'=' * 60}")
        analysis = analyze_doacoes()

        print(f"\nTotal doações: {analysis.get('total_doacoes', 0):,}")
        print(f"Valor total: R$ {analysis.get('valor_total', 0):,.2f}")

    log(f"\n{'=' * 60}")
    log("INGESTION COMPLETE")
    log(f"{'=' * 60}")
    print(json.dumps(results, indent=2, default=str))


if __name__ == "__main__":
    main()

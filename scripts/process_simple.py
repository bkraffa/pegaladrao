#!/usr/bin/env python3
"""
Simplified data processor for PegaLadrão.

Normalizes raw data and builds a simple graph structure.
Uses only standard library + json.
"""

import json
import os
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

# Configure paths
SCRIPT_DIR = Path(__file__).parent
PROJECT_DIR = SCRIPT_DIR.parent
DATA_DIR = PROJECT_DIR / "data"


def log(message: str, level: str = "INFO"):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{timestamp}] [{level}] {message}")


def load_json(path: Path) -> Any:
    """Load JSON file."""
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(data: Any, path: Path) -> None:
    """Save data as JSON file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, default=str)
    log(f"Saved to {path}")


def list_json_files(directory: Path) -> List[Path]:
    """List all JSON files in directory."""
    if not directory.exists():
        return []
    return sorted(directory.glob("*.json"))


# ============================================================================
# NORMALIZATION
# ============================================================================

def normalize_parlamentares() -> Dict:
    """Normalize parlamentares (deputados + senadores)."""
    log("Normalizing parlamentares...")

    parlamentares = []
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    # Process deputados
    for file_path in list_json_files(DATA_DIR / "raw" / "camara" / "deputados"):
        data = load_json(file_path)
        for dep in data:
            parlamentares.append({
                "id": f"DEP_{dep.get('id')}",
                "nome": dep.get("nome", ""),
                "partido": dep.get("siglaPartido", ""),
                "uf": dep.get("siglaUf", ""),
                "cargo": "deputado_federal",
                "legislatura": dep.get("legislatura", 57),
                "email": dep.get("email", ""),
                "foto_url": dep.get("urlFoto", ""),
                "uri": dep.get("uri", ""),
            })

    # Process senadores
    for file_path in list_json_files(DATA_DIR / "raw" / "senado" / "senadores"):
        data = load_json(file_path)
        for sen in data:
            parlamentares.append({
                "id": f"SEN_{sen.get('id')}",
                "nome": sen.get("nome", ""),
                "partido": sen.get("partido", ""),
                "uf": sen.get("uf", ""),
                "cargo": "senador",
                "legislatura": 57,
                "email": sen.get("email", ""),
                "foto_url": sen.get("foto_url", ""),
            })

    # Deduplicate
    seen = set()
    unique = []
    for p in parlamentares:
        if p["id"] not in seen:
            seen.add(p["id"])
            unique.append(p)

    path = DATA_DIR / "processed" / "parlamentares" / f"parlamentares_{timestamp}.json"
    save_json(unique, path)

    return {"total": len(unique), "path": str(path)}


def normalize_municipios() -> Dict:
    """Normalize municipios."""
    log("Normalizing municipios...")

    municipios = []
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    for file_path in list_json_files(DATA_DIR / "raw" / "ibge" / "municipios"):
        data = load_json(file_path)
        for mun in data:
            municipios.append({
                "id": str(mun.get("ibge_code", "")),
                "nome": mun.get("nome", ""),
                "uf": mun.get("uf", ""),
                "uf_nome": mun.get("uf_nome", ""),
                "regiao": mun.get("regiao", ""),
                "mesorregiao": mun.get("mesorregiao", ""),
                "microrregiao": mun.get("microrregiao", ""),
            })

    path = DATA_DIR / "processed" / "municipios" / f"municipios_{timestamp}.json"
    save_json(municipios, path)

    return {"total": len(municipios), "path": str(path)}


def normalize_emendas() -> Dict:
    """Normalize emendas from Portal da Transparência."""
    log("Normalizing emendas...")

    emendas = []
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    emendas_dir = DATA_DIR / "raw" / "transparencia" / "emendas"
    if not emendas_dir.exists():
        log("No emendas data found", "WARN")
        return {"total": 0}

    for file_path in list_json_files(emendas_dir):
        data = load_json(file_path)
        for item in data:
            emendas.append({
                "id": str(item.get("codigoEmenda", item.get("codigo", ""))),
                "tipo": item.get("tipoEmenda", "individual"),
                "autor_id": str(item.get("codigoAutor", "")),
                "autor_nome": item.get("nomeAutor", ""),
                "partido": item.get("siglaPartido", ""),
                "uf": item.get("siglaUF", ""),
                "valor_empenhado": float(item.get("valorEmpenhado", 0) or 0),
                "valor_liquidado": float(item.get("valorLiquidado", 0) or 0),
                "valor_pago": float(item.get("valorPago", 0) or 0),
                "ano": int(item.get("ano", 0)),
                "objeto": item.get("objeto", ""),
                "municipio_destino": item.get("nomeMunicipio", ""),
            })

    if emendas:
        path = DATA_DIR / "processed" / "emendas" / f"emendas_{timestamp}.json"
        save_json(emendas, path)
        return {"total": len(emendas), "path": str(path)}

    return {"total": 0}


# ============================================================================
# GRAPH BUILDING
# ============================================================================

def build_graph() -> Dict:
    """Build a simple graph from processed data."""
    log("Building graph...")

    graph = {
        "nodes": [],
        "edges": [],
        "stats": {
            "parlamentares": 0,
            "municipios": 0,
            "emendas": 0,
            "edges": 0,
        }
    }

    # Node index for quick lookup
    node_index = {}

    # Add parlamentares as nodes
    for file_path in list_json_files(DATA_DIR / "processed" / "parlamentares"):
        data = load_json(file_path)
        for p in data:
            node_id = f"PARLAMENTAR#{p['id']}"
            node = {
                "id": node_id,
                "type": "PARLAMENTAR",
                "label": p["nome"],
                "partido": p["partido"],
                "uf": p["uf"],
                "cargo": p["cargo"],
            }
            graph["nodes"].append(node)
            node_index[node_id] = len(graph["nodes"]) - 1
            graph["stats"]["parlamentares"] += 1

    # Add municipios as nodes
    for file_path in list_json_files(DATA_DIR / "processed" / "municipios"):
        data = load_json(file_path)
        for m in data:
            node_id = f"MUNICIPIO#{m['id']}"
            node = {
                "id": node_id,
                "type": "MUNICIPIO",
                "label": f"{m['nome']} - {m['uf']}",
                "uf": m["uf"],
                "regiao": m["regiao"],
            }
            graph["nodes"].append(node)
            node_index[node_id] = len(graph["nodes"]) - 1
            graph["stats"]["municipios"] += 1

    # Add emendas and edges
    emendas_dir = DATA_DIR / "processed" / "emendas"
    if emendas_dir.exists():
        for file_path in list_json_files(emendas_dir):
            data = load_json(file_path)
            for e in data:
                emenda_id = f"EMENDA#{e['id']}"
                node = {
                    "id": emenda_id,
                    "type": "EMENDA",
                    "label": f"Emenda {e['id']} - {e['tipo']}",
                    "valor": e["valor_empenhado"],
                    "ano": e["ano"],
                    "autor_nome": e["autor_nome"],
                }
                graph["nodes"].append(node)
                node_index[emenda_id] = len(graph["nodes"]) - 1
                graph["stats"]["emendas"] += 1

                # Edge: Parlamentar -> Emenda (AUTOR)
                autor_id = e.get("autor_id")
                if autor_id:
                    # Try to find the parlamentar
                    parlamentar_node_id = f"PARLAMENTAR#DEP_{autor_id}"
                    if parlamentar_node_id not in node_index:
                        parlamentar_node_id = f"PARLAMENTAR#SEN_{autor_id}"

                    if parlamentar_node_id in node_index:
                        graph["edges"].append({
                            "source": parlamentar_node_id,
                            "target": emenda_id,
                            "type": "AUTOR",
                            "valor": e["valor_empenhado"],
                        })
                        graph["stats"]["edges"] += 1

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = DATA_DIR / "graph" / f"graph_{timestamp}.json"
    save_json(graph, path)

    log(f"Graph built: {graph['stats']}")
    return {"path": str(path), **graph["stats"]}


# ============================================================================
# STATISTICS
# ============================================================================

def compute_statistics() -> Dict:
    """Compute statistics from the data."""
    log("Computing statistics...")

    stats = {
        "parlamentares": {"total": 0, "by_partido": {}, "by_uf": {}, "by_cargo": {}},
        "municipios": {"total": 0, "by_uf": {}, "by_regiao": {}},
        "emendas": {"total": 0, "valor_total": 0, "by_ano": {}, "by_tipo": {}, "by_partido": {}},
    }

    # Parlamentares stats
    for file_path in list_json_files(DATA_DIR / "processed" / "parlamentares"):
        data = load_json(file_path)
        for p in data:
            stats["parlamentares"]["total"] += 1

            partido = p.get("partido", "SEM PARTIDO")
            stats["parlamentares"]["by_partido"][partido] = stats["parlamentares"]["by_partido"].get(partido, 0) + 1

            uf = p.get("uf", "")
            stats["parlamentares"]["by_uf"][uf] = stats["parlamentares"]["by_uf"].get(uf, 0) + 1

            cargo = p.get("cargo", "")
            stats["parlamentares"]["by_cargo"][cargo] = stats["parlamentares"]["by_cargo"].get(cargo, 0) + 1

    # Municipios stats
    for file_path in list_json_files(DATA_DIR / "processed" / "municipios"):
        data = load_json(file_path)
        for m in data:
            stats["municipios"]["total"] += 1

            uf = m.get("uf", "")
            stats["municipios"]["by_uf"][uf] = stats["municipios"]["by_uf"].get(uf, 0) + 1

            regiao = m.get("regiao", "")
            stats["municipios"]["by_regiao"][regiao] = stats["municipios"]["by_regiao"].get(regiao, 0) + 1

    # Emendas stats
    emendas_dir = DATA_DIR / "processed" / "emendas"
    if emendas_dir.exists():
        for file_path in list_json_files(emendas_dir):
            data = load_json(file_path)
            for e in data:
                stats["emendas"]["total"] += 1
                stats["emendas"]["valor_total"] += e.get("valor_empenhado", 0)

                ano = str(e.get("ano", ""))
                stats["emendas"]["by_ano"][ano] = stats["emendas"]["by_ano"].get(ano, 0) + 1

                tipo = e.get("tipo", "")
                stats["emendas"]["by_tipo"][tipo] = stats["emendas"]["by_tipo"].get(tipo, 0) + 1

                partido = e.get("partido", "")
                if partido:
                    if partido not in stats["emendas"]["by_partido"]:
                        stats["emendas"]["by_partido"][partido] = {"count": 0, "valor": 0}
                    stats["emendas"]["by_partido"][partido]["count"] += 1
                    stats["emendas"]["by_partido"][partido]["valor"] += e.get("valor_empenhado", 0)

    # Sort dictionaries by value
    stats["parlamentares"]["by_partido"] = dict(sorted(
        stats["parlamentares"]["by_partido"].items(),
        key=lambda x: x[1],
        reverse=True
    ))

    stats["parlamentares"]["by_uf"] = dict(sorted(
        stats["parlamentares"]["by_uf"].items(),
        key=lambda x: x[1],
        reverse=True
    ))

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = DATA_DIR / "curated" / f"statistics_{timestamp}.json"
    save_json(stats, path)

    return stats


# ============================================================================
# MAIN
# ============================================================================

def main():
    import argparse

    parser = argparse.ArgumentParser(
        description="PegaLadrão Data Processor",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python process_simple.py --all          # Run all processing steps
  python process_simple.py --normalize    # Only normalize data
  python process_simple.py --graph        # Only build graph
  python process_simple.py --stats        # Only compute statistics
        """,
    )

    parser.add_argument("--all", action="store_true", help="Run all processing")
    parser.add_argument("--normalize", action="store_true", help="Normalize raw data")
    parser.add_argument("--graph", action="store_true", help="Build graph")
    parser.add_argument("--stats", action="store_true", help="Compute statistics")

    args = parser.parse_args()

    # Default to all if nothing specified
    if not any([args.all, args.normalize, args.graph, args.stats]):
        args.all = True

    results = {}

    if args.all or args.normalize:
        log("=" * 60)
        log("NORMALIZATION")
        log("=" * 60)
        results["parlamentares"] = normalize_parlamentares()
        results["municipios"] = normalize_municipios()
        results["emendas"] = normalize_emendas()

    if args.all or args.graph:
        log("=" * 60)
        log("GRAPH BUILDING")
        log("=" * 60)
        results["graph"] = build_graph()

    if args.all or args.stats:
        log("=" * 60)
        log("STATISTICS")
        log("=" * 60)
        results["statistics"] = compute_statistics()

    log("=" * 60)
    log("PROCESSING SUMMARY")
    log("=" * 60)
    print(json.dumps(results, indent=2))

    return results


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
API Local para o PegaLadrão.

Serve os dados coletados para o frontend Next.js.
Usa apenas a biblioteca padrão + http.server para não precisar de dependências.
"""

import json
import re
import unicodedata
from collections import defaultdict
from datetime import datetime
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse, parse_qs
import threading

# Paths
SCRIPT_DIR = Path(__file__).parent
PROJECT_DIR = SCRIPT_DIR.parent
DATA_DIR = PROJECT_DIR / "data"

# Cache global para dados carregados
CACHE = {}


def log(message: str):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{timestamp}] {message}")


def normalize_text(text: str) -> str:
    if not text:
        return ""
    text = unicodedata.normalize('NFKD', str(text))
    text = text.encode('ASCII', 'ignore').decode('ASCII')
    return text.upper().strip()


def load_all_json(dir_path: Path) -> list:
    """Load all JSON files from a directory."""
    data = []
    if dir_path.exists():
        for f in dir_path.glob("*.json"):
            try:
                data.extend(json.load(open(f)))
            except:
                pass
    return data


def load_most_recent_json(dir_path: Path, pattern: str = "*.json") -> dict:
    """Load the most recent JSON file matching pattern."""
    if not dir_path.exists():
        return {}
    files = sorted(dir_path.glob(pattern), key=lambda x: x.stat().st_mtime, reverse=True)
    if files:
        return json.load(open(files[0]))
    return {}


def load_data():
    """Load all data into cache."""
    if CACHE.get("loaded"):
        return

    log("Loading data into cache...")

    # Parlamentares
    CACHE["parlamentares"] = load_all_json(DATA_DIR / "raw" / "camara" / "deputados")
    CACHE["parlamentares"].extend(load_all_json(DATA_DIR / "raw" / "senado" / "senadores"))
    log(f"  Parlamentares: {len(CACHE['parlamentares'])}")

    # Create index by ID
    CACHE["parlamentares_by_id"] = {}
    for p in CACHE["parlamentares"]:
        pid = str(p.get("id", ""))
        if pid:
            CACHE["parlamentares_by_id"][pid] = p

    # Emendas
    CACHE["emendas"] = load_all_json(DATA_DIR / "raw" / "transparencia" / "emendas")
    if not CACHE["emendas"]:
        CACHE["emendas"] = load_all_json(DATA_DIR / "processed" / "emendas")
    log(f"  Emendas: {len(CACHE['emendas'])}")

    # Despesas
    CACHE["despesas"] = load_all_json(DATA_DIR / "raw" / "camara" / "despesas")
    if not CACHE["despesas"]:
        CACHE["despesas"] = load_all_json(DATA_DIR / "processed" / "despesas")
    log(f"  Despesas: {len(CACHE['despesas'])}")

    # Doações TSE
    CACHE["doacoes"] = load_all_json(DATA_DIR / "raw" / "tse" / "doacoes")
    log(f"  Doações TSE: {len(CACHE['doacoes'])}")

    # Análises
    CACHE["analise_precos"] = load_most_recent_json(DATA_DIR / "curated", "analise_precos_*.json")
    CACHE["analise_rede"] = load_most_recent_json(DATA_DIR / "curated", "analise_rede_*.json")
    CACHE["analise_doacoes"] = load_most_recent_json(DATA_DIR / "curated", "analise_doacoes_*.json")
    CACHE["analise_suspeitos"] = load_most_recent_json(DATA_DIR / "curated", "analise_suspeitos_*.json")

    # Grafo
    CACHE["grafo"] = load_most_recent_json(DATA_DIR / "graph")
    log(f"  Grafo: {len(CACHE.get('grafo', {}).get('nodes', []))} nodes")

    # Build fornecedor index
    CACHE["fornecedores"] = {}
    for d in CACHE["despesas"]:
        cnpj = d.get("cnpjCpfFornecedor", "")
        nome = d.get("nomeFornecedor", "")
        if cnpj and cnpj not in CACHE["fornecedores"]:
            CACHE["fornecedores"][cnpj] = {
                "cnpj": cnpj,
                "nome": nome,
                "tipo": "PF" if len(cnpj) == 11 else "PJ",
            }

    CACHE["loaded"] = True
    log("Data loaded successfully!")


def get_stats():
    """Get dashboard statistics."""
    load_data()

    total_emendas = len(CACHE["emendas"])
    total_despesas = len(CACHE["despesas"])
    total_parlamentares = len(CACHE["parlamentares"])
    total_doacoes = len(CACHE["doacoes"])

    valor_emendas = sum(
        e.get("valorEmpenhado") or e.get("valor_empenhado", 0)
        for e in CACHE["emendas"]
    )
    valor_despesas = sum(
        d.get("valorLiquido") or d.get("valorDocumento", 0)
        for d in CACHE["despesas"]
    )
    valor_doacoes = sum(d.get("valor", 0) for d in CACHE["doacoes"])

    return {
        "resumo": {
            "valor_total": valor_emendas,
            "total_emendas": total_emendas,
            "total_parlamentares": total_parlamentares,
            "total_municipios": 5571,
            "total_despesas": total_despesas,
            "total_doacoes": total_doacoes,
            "valor_despesas": valor_despesas,
            "valor_doacoes": valor_doacoes,
        },
        "analises": {
            "superfaturamento": len(CACHE.get("analise_precos", {}).get("padrao_deputado", {}).get("top_suspeitos", [])),
            "conexoes_ocultas": CACHE.get("analise_rede", {}).get("resumo", {}),
        }
    }


def get_ranking():
    """Get risk rankings."""
    load_data()

    # Build parlamentar ranking based on analysis
    top_parlamentares = []

    # Use price analysis data
    precos = CACHE.get("analise_precos", {})
    suspeitos = precos.get("padrao_deputado", {}).get("top_suspeitos", [])

    for s in suspeitos[:20]:
        dep_id = s.get("deputado_id", "")
        dep = CACHE["parlamentares_by_id"].get(dep_id, {})

        score = s.get("score_superfaturamento", 0)
        risk_level = "critical" if score > 70 else "high" if score > 50 else "medium"

        top_parlamentares.append({
            "id": dep_id,
            "nome": dep.get("nome", f"Deputado {dep_id}"),
            "partido": dep.get("siglaPartido", "?"),
            "uf": dep.get("siglaUf", "?"),
            "risk_score": score,
            "risk_level": risk_level,
            "total_gasto": s.get("total_gasto", 0),
            "valor_excedente": s.get("valor_excedente_estimado", 0),
        })

    # Build empresa ranking
    top_empresas = []
    variacao = precos.get("variacao_fornecedor", {}).get("top_suspeitos", [])

    for v in variacao[:20]:
        score = v.get("coef_variacao", 0) * 100
        risk_level = "critical" if score > 80 else "high" if score > 50 else "medium"

        top_empresas.append({
            "cnpj": v.get("fornecedor_cnpj", ""),
            "razao_social": v.get("fornecedor_nome", ""),
            "nome_fantasia": v.get("fornecedor_nome", ""),
            "uf": "?",
            "risk_score": score,
            "risk_level": risk_level,
            "preco_min": v.get("preco_min", 0),
            "preco_max": v.get("preco_max", 0),
        })

    # Add exclusive suppliers (possible laranjas)
    rede = CACHE.get("analise_rede", {})
    exclusivos = rede.get("fornecedores_exclusivos", {}).get("top_pf_exclusivos", [])

    for e in exclusivos[:10]:
        if e.get("cpf_cnpj") not in [x["cnpj"] for x in top_empresas]:
            top_empresas.append({
                "cnpj": e.get("cpf_cnpj", ""),
                "razao_social": e.get("nome", ""),
                "nome_fantasia": e.get("nome", ""),
                "uf": "?",
                "risk_score": 75,  # Exclusive PF is highly suspicious
                "risk_level": "high",
                "tipo": "POSSÍVEL LARANJA",
                "total_recebido": e.get("total_recebido", 0),
            })

    return {
        "top_parlamentares": top_parlamentares,
        "top_empresas": top_empresas[:20],
        "anomalias_recentes": [],
    }


def get_parlamentar(dep_id: str):
    """Get parlamentar details."""
    load_data()

    dep = CACHE["parlamentares_by_id"].get(dep_id, {})
    if not dep:
        return {"error": "Parlamentar não encontrado"}

    # Get expenses for this parlamentar
    despesas = [d for d in CACHE["despesas"] if str(d.get("deputadoId")) == dep_id]

    # Get donations received
    dep_nome = normalize_text(dep.get("nome", ""))
    doacoes = [d for d in CACHE["doacoes"] if normalize_text(d.get("receptor_nome", "")) == dep_nome]

    # Get emendas authored
    emendas = [e for e in CACHE["emendas"] if normalize_text(e.get("nomeAutor", "")) == dep_nome]

    # Risk analysis
    precos = CACHE.get("analise_precos", {})
    suspeitos = precos.get("padrao_deputado", {}).get("top_suspeitos", [])
    analise = next((s for s in suspeitos if s.get("deputado_id") == dep_id), {})

    return {
        "id": dep_id,
        "nome": dep.get("nome", ""),
        "partido": dep.get("siglaPartido", ""),
        "uf": dep.get("siglaUf", ""),
        "email": dep.get("email", ""),
        "telefone": dep.get("telefone", ""),
        "foto": dep.get("urlFoto", ""),
        "resumo": {
            "total_despesas": sum(d.get("valorLiquido") or d.get("valorDocumento", 0) for d in despesas),
            "num_despesas": len(despesas),
            "total_doacoes": sum(d.get("valor", 0) for d in doacoes),
            "num_doadores": len(set(d.get("doador_cpf_cnpj", "") for d in doacoes)),
            "total_emendas": sum(e.get("valorEmpenhado") or e.get("valor_empenhado", 0) for e in emendas),
            "num_emendas": len(emendas),
        },
        "risco": {
            "score": analise.get("score_superfaturamento", 0),
            "pct_acima_media": analise.get("pct_acima_media", 0),
            "valor_excedente": analise.get("valor_excedente_estimado", 0),
            "tipos_suspeitos": analise.get("tipos_suspeitos", []),
        },
        "top_fornecedores": get_top_fornecedores(despesas, 10),
        "top_doadores": get_top_doadores(doacoes, 10),
    }


def get_top_fornecedores(despesas: list, limit: int = 10) -> list:
    """Get top suppliers by value."""
    by_cnpj = defaultdict(lambda: {"nome": "", "valor": 0, "count": 0})
    for d in despesas:
        cnpj = d.get("cnpjCpfFornecedor", "")
        if cnpj:
            by_cnpj[cnpj]["nome"] = d.get("nomeFornecedor", "")
            by_cnpj[cnpj]["valor"] += d.get("valorLiquido") or d.get("valorDocumento", 0)
            by_cnpj[cnpj]["count"] += 1

    result = [{"cnpj": k, **v} for k, v in by_cnpj.items()]
    result.sort(key=lambda x: x["valor"], reverse=True)
    return result[:limit]


def get_top_doadores(doacoes: list, limit: int = 10) -> list:
    """Get top donors by value."""
    by_cpf = defaultdict(lambda: {"nome": "", "valor": 0, "count": 0})
    for d in doacoes:
        cpf = d.get("doador_cpf_cnpj", "")
        if cpf:
            by_cpf[cpf]["nome"] = d.get("doador_nome", "")
            by_cpf[cpf]["valor"] += d.get("valor", 0)
            by_cpf[cpf]["count"] += 1

    result = [{"cpf_cnpj": k, **v} for k, v in by_cpf.items()]
    result.sort(key=lambda x: x["valor"], reverse=True)
    return result[:limit]


def get_empresa(cnpj: str):
    """Get empresa details."""
    load_data()

    fornecedor = CACHE["fornecedores"].get(cnpj, {})

    # Get all expenses paid to this empresa
    despesas = [d for d in CACHE["despesas"] if d.get("cnpjCpfFornecedor") == cnpj]

    # Get donations made by this empresa
    doacoes = [d for d in CACHE["doacoes"] if d.get("doador_cpf_cnpj", "").replace(".", "").replace("-", "").replace("/", "") == cnpj]

    # Group by parlamentar
    by_parlamentar = defaultdict(lambda: {"valor": 0, "count": 0})
    for d in despesas:
        dep_id = str(d.get("deputadoId", ""))
        by_parlamentar[dep_id]["valor"] += d.get("valorLiquido") or d.get("valorDocumento", 0)
        by_parlamentar[dep_id]["count"] += 1

    parlamentares = []
    for dep_id, info in sorted(by_parlamentar.items(), key=lambda x: x[1]["valor"], reverse=True)[:10]:
        dep = CACHE["parlamentares_by_id"].get(dep_id, {})
        parlamentares.append({
            "id": dep_id,
            "nome": dep.get("nome", f"Deputado {dep_id}"),
            "partido": dep.get("siglaPartido", "?"),
            "uf": dep.get("siglaUf", "?"),
            "valor_recebido": info["valor"],
            "num_transacoes": info["count"],
        })

    # Check if in suspicious list
    rede = CACHE.get("analise_rede", {})
    exclusivos = rede.get("fornecedores_exclusivos", {}).get("top_pf_exclusivos", [])
    is_exclusivo = any(e.get("cpf_cnpj") == cnpj for e in exclusivos)

    return {
        "cnpj": cnpj,
        "razao_social": fornecedor.get("nome", "Empresa"),
        "tipo": fornecedor.get("tipo", "PJ"),
        "resumo": {
            "total_recebido": sum(d.get("valorLiquido") or d.get("valorDocumento", 0) for d in despesas),
            "num_transacoes": len(despesas),
            "num_parlamentares": len(by_parlamentar),
            "total_doado": sum(d.get("valor", 0) for d in doacoes),
            "num_doacoes": len(doacoes),
        },
        "alertas": {
            "fornecedor_exclusivo": is_exclusivo,
            "possivel_laranja": is_exclusivo and fornecedor.get("tipo") == "PF",
        },
        "parlamentares": parlamentares,
    }


def search(query: str, type_filter: str = None, limit: int = 20):
    """Search parlamentares and empresas."""
    load_data()

    query_norm = normalize_text(query)
    results = []

    # Search parlamentares
    if not type_filter or type_filter == "parlamentar":
        for p in CACHE["parlamentares"]:
            nome = normalize_text(p.get("nome", ""))
            if query_norm in nome:
                results.append({
                    "type": "parlamentar",
                    "id": str(p.get("id", "")),
                    "nome": p.get("nome", ""),
                    "partido": p.get("siglaPartido", ""),
                    "uf": p.get("siglaUf", ""),
                })

    # Search empresas/fornecedores
    if not type_filter or type_filter == "empresa":
        for cnpj, info in CACHE["fornecedores"].items():
            nome = normalize_text(info.get("nome", ""))
            if query_norm in nome or query_norm in cnpj:
                results.append({
                    "type": "empresa",
                    "cnpj": cnpj,
                    "nome": info.get("nome", ""),
                    "tipo": info.get("tipo", ""),
                })

    return {
        "query": query,
        "total": len(results),
        "results": results[:limit],
    }


def get_grafo(entity: str = None, depth: int = 1):
    """Get graph data."""
    load_data()

    grafo = CACHE.get("grafo", {})
    if not grafo:
        return {"nodes": [], "edges": []}

    if not entity:
        # Return full graph (limited)
        return {
            "nodes": grafo.get("nodes", [])[:100],
            "edges": grafo.get("edges", [])[:200],
        }

    # Filter by entity
    entity_norm = normalize_text(entity)
    relevant_nodes = set()
    relevant_edges = []

    # Find edges connected to entity
    for edge in grafo.get("edges", []):
        source = edge.get("source", "")
        target = edge.get("target", "")
        if entity_norm in normalize_text(source) or entity_norm in normalize_text(target):
            relevant_nodes.add(source)
            relevant_nodes.add(target)
            relevant_edges.append(edge)

    # Get node details
    nodes = [n for n in grafo.get("nodes", []) if n.get("id") in relevant_nodes]

    return {
        "nodes": nodes[:50],
        "edges": relevant_edges[:100],
    }


class APIHandler(BaseHTTPRequestHandler):
    """HTTP Request Handler for the API."""

    def _set_headers(self, status=200, content_type="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def _send_json(self, data, status=200):
        self._set_headers(status)
        self.wfile.write(json.dumps(data, ensure_ascii=False, default=str).encode())

    def do_OPTIONS(self):
        self._set_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        params = parse_qs(parsed.query)

        try:
            # Routes
            if path == "/api/stats":
                self._send_json(get_stats())

            elif path == "/api/ranking":
                self._send_json(get_ranking())

            elif path == "/api/ranking/parlamentares":
                data = get_ranking()
                self._send_json({
                    "total": len(data["top_parlamentares"]),
                    "offset": 0,
                    "limit": 50,
                    "ranking": data["top_parlamentares"],
                })

            elif path == "/api/ranking/empresas":
                data = get_ranking()
                self._send_json({
                    "total": len(data["top_empresas"]),
                    "offset": 0,
                    "limit": 50,
                    "ranking": data["top_empresas"],
                })

            elif path.startswith("/api/parlamentares/"):
                parts = path.split("/")
                if len(parts) >= 4:
                    dep_id = parts[3]
                    if len(parts) == 4:
                        self._send_json(get_parlamentar(dep_id))
                    elif parts[4] == "emendas":
                        load_data()
                        dep = CACHE["parlamentares_by_id"].get(dep_id, {})
                        dep_nome = normalize_text(dep.get("nome", ""))
                        emendas = [e for e in CACHE["emendas"]
                                   if normalize_text(e.get("nomeAutor", "")) == dep_nome]
                        self._send_json({
                            "parlamentar_id": dep_id,
                            "total": len(emendas),
                            "emendas": emendas[:50],
                        })
                    elif parts[4] == "grafo":
                        dep = CACHE["parlamentares_by_id"].get(dep_id, {})
                        self._send_json(get_grafo(dep.get("nome", dep_id)))

            elif path.startswith("/api/empresas/"):
                parts = path.split("/")
                if len(parts) >= 4:
                    cnpj = parts[3]
                    if len(parts) == 4:
                        self._send_json(get_empresa(cnpj))
                    elif parts[4] == "grafo":
                        self._send_json(get_grafo(cnpj))

            elif path == "/api/search":
                query = params.get("q", [""])[0]
                type_filter = params.get("type", [None])[0]
                limit = int(params.get("limit", [20])[0])
                self._send_json(search(query, type_filter, limit))

            elif path == "/api/grafo":
                entity = params.get("entity", [None])[0]
                depth = int(params.get("depth", [1])[0])
                self._send_json(get_grafo(entity, depth))

            elif path == "/api/analises/precos":
                load_data()
                self._send_json(CACHE.get("analise_precos", {}))

            elif path == "/api/analises/rede":
                load_data()
                self._send_json(CACHE.get("analise_rede", {}))

            elif path == "/api/analises/doacoes":
                load_data()
                self._send_json(CACHE.get("analise_doacoes", {}))

            elif path == "/":
                self._send_json({
                    "name": "PegaLadrão API",
                    "version": "1.0.0",
                    "endpoints": [
                        "/api/stats",
                        "/api/ranking",
                        "/api/ranking/parlamentares",
                        "/api/ranking/empresas",
                        "/api/parlamentares/{id}",
                        "/api/parlamentares/{id}/emendas",
                        "/api/parlamentares/{id}/grafo",
                        "/api/empresas/{cnpj}",
                        "/api/empresas/{cnpj}/grafo",
                        "/api/search?q={query}",
                        "/api/grafo?entity={entity}",
                        "/api/analises/precos",
                        "/api/analises/rede",
                        "/api/analises/doacoes",
                    ]
                })

            else:
                self._send_json({"error": "Not found"}, 404)

        except Exception as e:
            log(f"Error: {e}")
            self._send_json({"error": str(e)}, 500)

    def log_message(self, format, *args):
        log(f"{self.address_string()} - {format % args}")


def run_server(port=8000):
    """Run the API server."""
    server = HTTPServer(("", port), APIHandler)
    log(f"API server running at http://localhost:{port}")
    log("Endpoints disponíveis:")
    log("  GET /api/stats - Estatísticas do dashboard")
    log("  GET /api/ranking - Rankings de risco")
    log("  GET /api/parlamentares/{id} - Detalhes do parlamentar")
    log("  GET /api/empresas/{cnpj} - Detalhes da empresa")
    log("  GET /api/search?q=termo - Busca")
    log("  GET /api/analises/precos - Análise de superfaturamento")
    log("  GET /api/analises/rede - Análise de conexões ocultas")
    server.serve_forever()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="PegaLadrão Local API")
    parser.add_argument("--port", type=int, default=8000, help="Port to run on")
    args = parser.parse_args()

    run_server(args.port)

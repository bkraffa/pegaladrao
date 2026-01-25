#!/usr/bin/env python3
"""
Análise de padrões suspeitos no PegaLadrão.

Identifica:
1. Parlamentares com gastos muito acima da média
2. Fornecedores que recebem de muitos parlamentares
3. Concentração de emendas em poucos beneficiários
4. Parlamentares que pagam sempre os mesmos fornecedores
5. Transações de alto valor
6. Empresas jovens recebendo valores altos (possíveis laranjas)
7. Fornecedores com sanções (CEIS/CNEP/CEPIM)
8. Empresas compartilhando mesmo endereço (escritórios fantasma)
"""

import json
import re
from collections import defaultdict
from datetime import datetime, date
from pathlib import Path
from typing import Optional

# Paths
SCRIPT_DIR = Path(__file__).parent
PROJECT_DIR = SCRIPT_DIR.parent
DATA_DIR = PROJECT_DIR / "data"


def log(message: str, level: str = "INFO"):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{timestamp}] [{level}] {message}")


def load_json(path: Path):
    with open(path) as f:
        return json.load(f)


def save_json(data, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    log(f"Saved to {path}")


def analyze_parlamentar_gastos() -> dict:
    """Analisa gastos por parlamentar."""
    log("Analisando gastos por parlamentar...")

    despesas_dir = DATA_DIR / "processed" / "despesas"
    if not despesas_dir.exists():
        return {"error": "No despesas data"}

    parlamentar_gastos = defaultdict(lambda: {
        "total": 0,
        "transacoes": 0,
        "fornecedores": set(),
        "tipos": defaultdict(float),
    })

    for f in despesas_dir.glob("*.json"):
        for d in load_json(f):
            dep_id = str(d.get("deputado_id", ""))
            valor = d.get("valor", 0)
            fornecedor = d.get("fornecedor_cnpj_cpf", "")
            tipo = d.get("tipo", "OUTROS")

            parlamentar_gastos[dep_id]["total"] += valor
            parlamentar_gastos[dep_id]["transacoes"] += 1
            parlamentar_gastos[dep_id]["fornecedores"].add(fornecedor)
            parlamentar_gastos[dep_id]["tipos"][tipo] += valor

    # Convert sets to counts
    for dep_id in parlamentar_gastos:
        parlamentar_gastos[dep_id]["num_fornecedores"] = len(parlamentar_gastos[dep_id]["fornecedores"])
        del parlamentar_gastos[dep_id]["fornecedores"]
        parlamentar_gastos[dep_id]["tipos"] = dict(parlamentar_gastos[dep_id]["tipos"])

    # Calculate statistics
    totais = [p["total"] for p in parlamentar_gastos.values()]
    if totais:
        media = sum(totais) / len(totais)
        import statistics
        try:
            desvio = statistics.stdev(totais)
        except:
            desvio = 0

        # Flag suspicious (> 2 desvios padrão)
        suspicious = []
        for dep_id, info in parlamentar_gastos.items():
            if info["total"] > media + 2 * desvio:
                suspicious.append({
                    "deputado_id": dep_id,
                    "total": info["total"],
                    "transacoes": info["transacoes"],
                    "desvios_acima": (info["total"] - media) / desvio if desvio else 0,
                })

        suspicious.sort(key=lambda x: x["total"], reverse=True)

        return {
            "media_gastos": media,
            "desvio_padrao": desvio,
            "total_parlamentares": len(parlamentar_gastos),
            "suspicious": suspicious[:20],
            "top_gastadores": sorted(
                [{"id": k, **{kk: vv for kk, vv in v.items()}}
                 for k, v in parlamentar_gastos.items()],
                key=lambda x: x["total"],
                reverse=True
            )[:20],
        }

    return {"error": "No data"}


def analyze_fornecedores() -> dict:
    """Analisa concentração de fornecedores."""
    log("Analisando fornecedores...")

    despesas_dir = DATA_DIR / "processed" / "despesas"
    if not despesas_dir.exists():
        return {"error": "No despesas data"}

    fornecedor_info = defaultdict(lambda: {
        "nome": "",
        "total_recebido": 0,
        "parlamentares": set(),
        "transacoes": 0,
    })

    for f in despesas_dir.glob("*.json"):
        for d in load_json(f):
            cnpj_cpf = d.get("fornecedor_cnpj_cpf", "")
            if not cnpj_cpf:
                continue

            nome = d.get("fornecedor_nome", "")
            valor = d.get("valor", 0)
            dep_id = str(d.get("deputado_id", ""))

            fornecedor_info[cnpj_cpf]["nome"] = nome
            fornecedor_info[cnpj_cpf]["total_recebido"] += valor
            fornecedor_info[cnpj_cpf]["parlamentares"].add(dep_id)
            fornecedor_info[cnpj_cpf]["transacoes"] += 1

    # Convert sets to counts and identify suspicious
    suspicious_fornecedores = []
    for cnpj, info in fornecedor_info.items():
        num_parlamentares = len(info["parlamentares"])
        info["num_parlamentares"] = num_parlamentares
        del info["parlamentares"]

        # Flag: fornecedor que recebe de muitos parlamentares diferentes
        if num_parlamentares >= 10:
            suspicious_fornecedores.append({
                "cnpj_cpf": cnpj,
                "nome": info["nome"],
                "total_recebido": info["total_recebido"],
                "num_parlamentares": num_parlamentares,
                "transacoes": info["transacoes"],
            })

    suspicious_fornecedores.sort(key=lambda x: x["total_recebido"], reverse=True)

    return {
        "total_fornecedores": len(fornecedor_info),
        "fornecedores_multicliente": len(suspicious_fornecedores),
        "top_fornecedores": sorted(
            [{"cnpj": k, **v} for k, v in fornecedor_info.items()],
            key=lambda x: x["total_recebido"],
            reverse=True
        )[:20],
        "suspicious_multicliente": suspicious_fornecedores[:20],
    }


def analyze_emendas() -> dict:
    """Analisa distribuição de emendas."""
    log("Analisando emendas...")

    emendas_dir = DATA_DIR / "processed" / "emendas"
    if not emendas_dir.exists():
        return {"error": "No emendas data"}

    autor_emendas = defaultdict(lambda: {
        "total_valor": 0,
        "num_emendas": 0,
        "localidades": set(),
    })

    for f in emendas_dir.glob("*.json"):
        for e in load_json(f):
            autor = e.get("autor", "DESCONHECIDO")
            valor = e.get("valor_empenhado", 0)
            localidade = e.get("localidade", "")

            autor_emendas[autor]["total_valor"] += valor
            autor_emendas[autor]["num_emendas"] += 1
            if localidade:
                autor_emendas[autor]["localidades"].add(localidade)

    # Convert sets and calculate concentration
    for autor in autor_emendas:
        autor_emendas[autor]["num_localidades"] = len(autor_emendas[autor]["localidades"])
        del autor_emendas[autor]["localidades"]

    # Top autores by value
    top_autores = sorted(
        [{"autor": k, **v} for k, v in autor_emendas.items()],
        key=lambda x: x["total_valor"],
        reverse=True
    )[:30]

    return {
        "total_autores": len(autor_emendas),
        "top_autores_valor": top_autores,
    }



def analyze_cross_references() -> dict:
    """Analisa cruzamento entre dados."""
    log("Analisando cruzamentos...")

    # Load graph
    graph_dir = DATA_DIR / "graph"
    graph_files = list(graph_dir.glob("*.json"))
    if not graph_files:
        return {"error": "No graph data"}

    graph = load_json(sorted(graph_files)[-1])  # Most recent

    # Analyze connections
    parlamentar_connections = defaultdict(lambda: {
        "emendas": 0,
        "fornecedores": 0,
        "valor_emendas": 0,
        "valor_despesas": 0,
    })

    for edge in graph.get("edges", []):
        source = edge.get("source", "")
        if "PARLAMENTAR#" in source:
            if edge.get("type") == "AUTOR_EMENDA":
                parlamentar_connections[source]["emendas"] += 1
                parlamentar_connections[source]["valor_emendas"] += edge.get("valor", 0)
            elif edge.get("type") == "PAGOU":
                parlamentar_connections[source]["fornecedores"] += 1
                parlamentar_connections[source]["valor_despesas"] += edge.get("valor_total", 0)

    # Find parlamentares with both high emendas and high despesas
    suspicious = []
    for parl, info in parlamentar_connections.items():
        if info["emendas"] > 5 and info["fornecedores"] > 20:
            suspicious.append({
                "parlamentar": parl,
                **info,
            })

    suspicious.sort(key=lambda x: x["valor_emendas"], reverse=True)

    return {
        "parlamentares_no_grafo": len(parlamentar_connections),
        "total_edges": len(graph.get("edges", [])),
        "suspicious_high_activity": suspicious[:20],
    }


def analyze_empresa_idade() -> dict:
    """
    Analisa idade das empresas no momento do primeiro recebimento.
    
    Empresas muito novas (< 6 meses) recebendo valores significativos
    são um forte indicador de empresas de fachada/laranjas.
    """
    log("Analisando idade das empresas...")
    
    # Load CNPJ cache
    cache_dir = DATA_DIR / "cache"
    cnpj_data = {}
    
    for f in cache_dir.glob("cnpj_*.json"):
        try:
            data = load_json(f)
            cnpj = data.get("cnpj", "")
            if cnpj:
                cnpj_data[cnpj] = data
        except:
            continue
    
    if not cnpj_data:
        return {"error": "No CNPJ cache data"}
    
    log(f"  Loaded {len(cnpj_data)} CNPJs from cache")
    
    # Load despesas to get first payment dates
    despesas_dir = DATA_DIR / "processed" / "despesas"
    fornecedor_first_payment = defaultdict(lambda: {
        "first_date": None,
        "total_recebido": 0,
        "nome": "",
    })
    
    if despesas_dir.exists():
        for f in despesas_dir.glob("*.json"):
            try:
                for d in load_json(f):
                    cnpj_cpf = d.get("fornecedor_cnpj_cpf", "")
                    if not cnpj_cpf or len(cnpj_cpf) != 14:  # Only CNPJs
                        continue
                    
                    data_doc = d.get("data_documento", "")
                    valor = d.get("valor", 0)
                    
                    fornecedor_first_payment[cnpj_cpf]["total_recebido"] += valor
                    fornecedor_first_payment[cnpj_cpf]["nome"] = d.get("fornecedor_nome", "")
                    
                    if data_doc:
                        try:
                            dt = datetime.strptime(data_doc[:10], "%Y-%m-%d").date()
                            current_first = fornecedor_first_payment[cnpj_cpf]["first_date"]
                            if current_first is None or dt < current_first:
                                fornecedor_first_payment[cnpj_cpf]["first_date"] = dt
                        except:
                            pass
            except:
                continue
    
    # Analyze age at first payment
    empresas_jovens = []
    
    for cnpj, payment_info in fornecedor_first_payment.items():
        if cnpj not in cnpj_data:
            continue
        
        empresa = cnpj_data[cnpj]
        data_abertura_str = empresa.get("data_inicio_atividade", "")
        
        if not data_abertura_str or not payment_info["first_date"]:
            continue
        
        try:
            data_abertura = datetime.strptime(data_abertura_str[:10], "%Y-%m-%d").date()
            dias_ate_primeiro_pagamento = (payment_info["first_date"] - data_abertura).days
            
            # Flag empresas com menos de 180 dias (6 meses)
            if dias_ate_primeiro_pagamento < 180:
                empresas_jovens.append({
                    "cnpj": cnpj,
                    "nome": empresa.get("razao_social", payment_info["nome"]),
                    "data_abertura": data_abertura_str,
                    "primeiro_pagamento": str(payment_info["first_date"]),
                    "dias_ate_pagamento": dias_ate_primeiro_pagamento,
                    "total_recebido": payment_info["total_recebido"],
                    "cnae": empresa.get("cnae_fiscal_descricao", ""),
                    "uf": empresa.get("uf", ""),
                    "capital_social": empresa.get("capital_social", 0),
                    "risco": "ALTO" if dias_ate_primeiro_pagamento < 90 else "MEDIO",
                })
        except Exception as e:
            continue
    
    # Sort by risk (lower days = higher risk)
    empresas_jovens.sort(key=lambda x: x["dias_ate_pagamento"])
    
    return {
        "total_empresas_analisadas": len(fornecedor_first_payment),
        "total_empresas_jovens": len(empresas_jovens),
        "empresas_menos_90_dias": len([e for e in empresas_jovens if e["dias_ate_pagamento"] < 90]),
        "empresas_90_180_dias": len([e for e in empresas_jovens if 90 <= e["dias_ate_pagamento"] < 180]),
        "valor_total_empresas_jovens": sum(e["total_recebido"] for e in empresas_jovens),
        "top_empresas_jovens": empresas_jovens[:30],
    }


def analyze_sancoes() -> dict:
    """
    Cruza fornecedores com dados de sanções (CEIS/CNEP/CEPIM).
    
    Identifica fornecedores que estão ou já estiveram sancionados.
    """
    log("Analisando sanções...")
    
    # Check for cached sanctions data
    sancoes_dir = DATA_DIR / "raw" / "cgu" / "sancoes"
    sancoes_index = defaultdict(list)
    
    for endpoint in ["ceis", "cnep", "cepim"]:
        files = sorted(sancoes_dir.glob(f"{endpoint}_*.json"), reverse=True)
        if not files:
            continue
        
        try:
            data = load_json(files[0])
            for record in data:
                cnpj = record.get("cnpjSancionado", record.get("cpfCnpjSancionado", ""))
                cnpj = "".join(c for c in str(cnpj) if c.isdigit())
                if cnpj:
                    sancoes_index[cnpj].append({
                        "tipo": endpoint.upper(),
                        "orgao": record.get("orgaoSancionador", {}).get("nome", ""),
                        "sancao": record.get("tipoSancao", {}).get("descricaoResumida", ""),
                        "data_inicio": record.get("dataInicioSancao", ""),
                        "data_fim": record.get("dataFimSancao", ""),
                    })
        except Exception as e:
            log(f"  Error loading {endpoint}: {e}", "WARN")
    
    if not sancoes_index:
        # Try to import and run ingestion
        log("  No cached sanctions. Run: python scripts/ingest_sancoes.py --all", "WARN")
        return {"error": "No sanctions data. Run ingest_sancoes.py --all first"}
    
    log(f"  Loaded {len(sancoes_index)} sanctioned CNPJs")
    
    # Load fornecedores from despesas
    despesas_dir = DATA_DIR / "processed" / "despesas"
    fornecedores_set = set()
    fornecedor_info = {}
    
    if despesas_dir.exists():
        for f in despesas_dir.glob("*.json"):
            try:
                for d in load_json(f):
                    cnpj_cpf = d.get("fornecedor_cnpj_cpf", "")
                    if cnpj_cpf and len(cnpj_cpf) == 14:
                        fornecedores_set.add(cnpj_cpf)
                        if cnpj_cpf not in fornecedor_info:
                            fornecedor_info[cnpj_cpf] = {
                                "nome": d.get("fornecedor_nome", ""),
                                "total_recebido": 0,
                            }
                        fornecedor_info[cnpj_cpf]["total_recebido"] += d.get("valor", 0)
            except:
                continue
    
    # Cross-reference
    fornecedores_sancionados = []
    
    for cnpj in fornecedores_set:
        if cnpj in sancoes_index:
            info = fornecedor_info.get(cnpj, {})
            fornecedores_sancionados.append({
                "cnpj": cnpj,
                "nome": info.get("nome", ""),
                "total_recebido": info.get("total_recebido", 0),
                "num_sancoes": len(sancoes_index[cnpj]),
                "sancoes": sancoes_index[cnpj],
            })
    
    fornecedores_sancionados.sort(key=lambda x: x["total_recebido"], reverse=True)
    
    return {
        "total_fornecedores_verificados": len(fornecedores_set),
        "total_sancoes_base": len(sancoes_index),
        "fornecedores_sancionados": len(fornecedores_sancionados),
        "valor_total_sancionados": sum(f["total_recebido"] for f in fornecedores_sancionados),
        "detalhes": fornecedores_sancionados[:30],
    }


def analyze_enderecos_compartilhados() -> dict:
    """
    Identifica empresas fornecedoras que compartilham o mesmo endereço.
    
    Múltiplas empresas no mesmo CEP + número podem indicar
    "escritórios fantasma" ou empresas de fachada.
    """
    log("Analisando endereços compartilhados...")
    
    # Load CNPJ cache
    cache_dir = DATA_DIR / "cache"
    empresas_por_endereco = defaultdict(list)
    
    for f in cache_dir.glob("cnpj_*.json"):
        try:
            data = load_json(f)
            cnpj = data.get("cnpj", "")
            cep = data.get("cep", "")
            numero = data.get("numero", "")
            
            if cnpj and cep:
                # Create address key: CEP + número
                endereco_key = f"{cep}_{numero}".strip("_")
                empresas_por_endereco[endereco_key].append({
                    "cnpj": cnpj,
                    "razao_social": data.get("razao_social", ""),
                    "nome_fantasia": data.get("nome_fantasia", ""),
                    "logradouro": f"{data.get('descricao_tipo_de_logradouro', '')} {data.get('logradouro', '')}".strip(),
                    "numero": numero,
                    "complemento": data.get("complemento", ""),
                    "bairro": data.get("bairro", ""),
                    "municipio": data.get("municipio", ""),
                    "uf": data.get("uf", ""),
                    "cep": cep,
                    "data_abertura": data.get("data_inicio_atividade", ""),
                    "cnae": data.get("cnae_fiscal_descricao", ""),
                    "capital_social": data.get("capital_social", 0),
                })
        except:
            continue
    
    # Find addresses with multiple companies
    enderecos_compartilhados = []
    
    for endereco_key, empresas in empresas_por_endereco.items():
        if len(empresas) >= 2:
            enderecos_compartilhados.append({
                "endereco_key": endereco_key,
                "num_empresas": len(empresas),
                "endereco_completo": f"{empresas[0]['logradouro']}, {empresas[0]['numero']} - {empresas[0]['bairro']}, {empresas[0]['municipio']}/{empresas[0]['uf']} - CEP {empresas[0]['cep']}",
                "empresas": empresas,
                "risco": "ALTO" if len(empresas) >= 5 else "MEDIO" if len(empresas) >= 3 else "BAIXO",
            })
    
    enderecos_compartilhados.sort(key=lambda x: x["num_empresas"], reverse=True)
    
    return {
        "total_enderecos_unicos": len(empresas_por_endereco),
        "enderecos_compartilhados": len(enderecos_compartilhados),
        "enderecos_5_ou_mais_empresas": len([e for e in enderecos_compartilhados if e["num_empresas"] >= 5]),
        "detalhes": enderecos_compartilhados[:20],
    }


def generate_report(include_new_analyses: bool = True) -> dict:
    """Gera relatório completo de análise."""
    log("=" * 60)
    log("ANÁLISE DE PADRÕES SUSPEITOS")
    log("=" * 60)

    report = {
        "timestamp": datetime.now().isoformat(),
        "gastos_parlamentares": analyze_parlamentar_gastos(),
        "fornecedores": analyze_fornecedores(),
        "emendas": analyze_emendas(),
        "cruzamentos": analyze_cross_references(),
    }
    
    # Add new analyses
    if include_new_analyses:
        log("\n" + "-" * 40)
        log("NOVAS ANÁLISES DE FRAUDE")
        log("-" * 40)
        
        report["empresas_jovens"] = analyze_empresa_idade()
        report["sancoes"] = analyze_sancoes()
        report["enderecos_compartilhados"] = analyze_enderecos_compartilhados()

    # Summary
    log("\n" + "=" * 60)
    log("RESUMO")
    log("=" * 60)

    gastos = report.get("gastos_parlamentares", {})
    log(f"Parlamentares analisados: {gastos.get('total_parlamentares', 0)}")
    log(f"Média de gastos: R$ {gastos.get('media_gastos', 0):,.2f}")
    log(f"Parlamentares suspeitos (gastos): {len(gastos.get('suspicious', []))}")

    fornecedores = report.get("fornecedores", {})
    log(f"Fornecedores únicos: {fornecedores.get('total_fornecedores', 0)}")
    log(f"Fornecedores com múltiplos clientes: {fornecedores.get('fornecedores_multicliente', 0)}")

    emendas = report.get("emendas", {})
    log(f"Autores de emendas: {emendas.get('total_autores', 0)}")
    
    # New analyses summary
    if include_new_analyses:
        log("\n" + "-" * 40)
        log("RED FLAGS DETECTADOS:")
        log("-" * 40)
        
        empresas_jovens = report.get("empresas_jovens", {})
        if "error" not in empresas_jovens:
            log(f"🚨 Empresas jovens (<6 meses): {empresas_jovens.get('total_empresas_jovens', 0)}")
            log(f"   - Menos de 90 dias: {empresas_jovens.get('empresas_menos_90_dias', 0)}")
            log(f"   - Valor total: R$ {empresas_jovens.get('valor_total_empresas_jovens', 0):,.2f}")
        
        sancoes = report.get("sancoes", {})
        if "error" not in sancoes:
            log(f"⛔ Fornecedores sancionados: {sancoes.get('fornecedores_sancionados', 0)}")
            log(f"   - Valor recebido: R$ {sancoes.get('valor_total_sancionados', 0):,.2f}")
        
        enderecos = report.get("enderecos_compartilhados", {})
        if "error" not in enderecos:
            log(f"🏢 Endereços compartilhados: {enderecos.get('enderecos_compartilhados', 0)}")
            log(f"   - Com 5+ empresas: {enderecos.get('enderecos_5_ou_mais_empresas', 0)}")

    # Save report
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = DATA_DIR / "curated" / f"analise_suspeitos_{timestamp}.json"
    save_json(report, path)

    return report


def main():
    import argparse

    parser = argparse.ArgumentParser(
        description="PegaLadrão - Análise de padrões suspeitos",
        epilog="""
Exemplos:
  python analyze_suspicious.py --full          # Relatório completo
  python analyze_suspicious.py --idade         # Apenas análise de idade das empresas
  python analyze_suspicious.py --sancoes       # Apenas análise de sanções
  python analyze_suspicious.py --enderecos     # Apenas endereços compartilhados
        """,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--gastos", action="store_true", help="Analisar gastos")
    parser.add_argument("--fornecedores", action="store_true", help="Analisar fornecedores")
    parser.add_argument("--emendas", action="store_true", help="Analisar emendas")
    parser.add_argument("--idade", action="store_true", help="Analisar idade das empresas")
    parser.add_argument("--sancoes", action="store_true", help="Analisar sanções CEIS/CNEP")
    parser.add_argument("--enderecos", action="store_true", help="Analisar endereços compartilhados")
    parser.add_argument("--full", action="store_true", help="Relatório completo")

    args = parser.parse_args()

    # Check if any specific analysis was requested
    specific_analyses = [args.gastos, args.fornecedores, args.emendas, 
                         args.idade, args.sancoes, args.enderecos]
    
    if args.full or not any(specific_analyses):
        report = generate_report()
    else:
        if args.gastos:
            print(json.dumps(analyze_parlamentar_gastos(), indent=2, default=str))
        if args.fornecedores:
            print(json.dumps(analyze_fornecedores(), indent=2, default=str))
        if args.emendas:
            print(json.dumps(analyze_emendas(), indent=2, default=str))
        if args.idade:
            result = analyze_empresa_idade()
            print(json.dumps(result, indent=2, default=str))
        if args.sancoes:
            result = analyze_sancoes()
            print(json.dumps(result, indent=2, default=str))
        if args.enderecos:
            result = analyze_enderecos_compartilhados()
            print(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    main()


#!/usr/bin/env python3
"""
Análise de Preços e Superfaturamento.

Detecta possíveis superfaturamentos comparando:
1. Preços pagos vs média de mercado (outros parlamentares)
2. Variação de preços do mesmo fornecedor para diferentes clientes
3. Evolução temporal dos preços (aumentos suspeitos)
4. Concentração de gastos em poucos fornecedores

Padrão típico de superfaturamento:
- Parlamentar paga R$ 150 por serviço que outros pagam R$ 80
- Diferença de R$ 70 é dividida (kickback)
- Mesma empresa cobra preços diferentes para diferentes parlamentares
"""

import json
import statistics
from collections import defaultdict
from datetime import datetime
from pathlib import Path

# Paths
SCRIPT_DIR = Path(__file__).parent
PROJECT_DIR = SCRIPT_DIR.parent
DATA_DIR = PROJECT_DIR / "data"


def log(message: str, level: str = "INFO"):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{timestamp}] [{level}] {message}")


def save_json(data, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, default=str)
    log(f"Saved to {path}")


def load_all(dir_path: Path) -> list:
    """Load all JSON files from directory."""
    data = []
    if dir_path.exists():
        for f in dir_path.glob("*.json"):
            data.extend(json.load(open(f)))
    return data


def analyze_price_by_type(despesas: list) -> dict:
    """
    Analisa preços por tipo de despesa.
    Calcula média, mediana, desvio padrão e identifica outliers.
    """
    log("Analisando preços por tipo de despesa...")

    type_prices = defaultdict(list)

    for d in despesas:
        tipo = d.get("tipoDespesa", "OUTROS")
        valor = d.get("valorLiquido") or d.get("valorDocumento") or d.get("valor", 0)
        if valor > 0:
            type_prices[tipo].append({
                "valor": valor,
                "deputado_id": str(d.get("deputadoId", "")),
                "fornecedor": d.get("nomeFornecedor", ""),
                "cnpj_cpf": d.get("cnpjCpfFornecedor", ""),
            })

    analysis = {}

    for tipo, records in type_prices.items():
        valores = [r["valor"] for r in records]

        if len(valores) < 10:  # Precisa de amostra mínima
            continue

        media = statistics.mean(valores)
        mediana = statistics.median(valores)
        desvio = statistics.stdev(valores) if len(valores) > 1 else 0

        # Identifica outliers (> 2 desvios padrão acima da média)
        threshold = media + 2 * desvio
        outliers = [r for r in records if r["valor"] > threshold]

        # Agrupa outliers por deputado
        outliers_by_dep = defaultdict(list)
        for o in outliers:
            outliers_by_dep[o["deputado_id"]].append(o)

        analysis[tipo] = {
            "num_transacoes": len(records),
            "media": media,
            "mediana": mediana,
            "desvio_padrao": desvio,
            "min": min(valores),
            "max": max(valores),
            "threshold_outlier": threshold,
            "num_outliers": len(outliers),
            "deputados_com_outliers": len(outliers_by_dep),
            "top_outliers": sorted(outliers, key=lambda x: x["valor"], reverse=True)[:10],
        }

    return analysis


def analyze_price_by_supplier(despesas: list) -> dict:
    """
    Analisa variação de preços por fornecedor.
    Mesmo fornecedor cobrando preços muito diferentes = suspeito.
    """
    log("Analisando variação de preços por fornecedor...")

    supplier_prices = defaultdict(list)

    for d in despesas:
        cnpj = d.get("cnpjCpfFornecedor", "")
        if not cnpj:
            continue

        tipo = d.get("tipoDespesa", "OUTROS")
        valor = d.get("valorLiquido") or d.get("valorDocumento") or d.get("valor", 0)
        dep_id = str(d.get("deputadoId", ""))

        if valor > 0:
            key = f"{cnpj}|{tipo}"  # Mesmo fornecedor + mesmo tipo de serviço
            supplier_prices[key].append({
                "valor": valor,
                "deputado_id": dep_id,
                "nome_fornecedor": d.get("nomeFornecedor", ""),
                "cnpj": cnpj,
                "tipo": tipo,
            })

    # Analisa variação
    suspicious_suppliers = []

    for key, records in supplier_prices.items():
        if len(records) < 5:  # Precisa de amostra
            continue

        valores = [r["valor"] for r in records]
        media = statistics.mean(valores)
        desvio = statistics.stdev(valores) if len(valores) > 1 else 0

        # Coeficiente de variação (desvio / média) - alto = preços muito variados
        cv = desvio / media if media > 0 else 0

        if cv > 0.5:  # Variação maior que 50%
            # Agrupa por deputado para ver quem paga mais
            by_dep = defaultdict(list)
            for r in records:
                by_dep[r["deputado_id"]].append(r["valor"])

            dep_medias = {dep: statistics.mean(vals) for dep, vals in by_dep.items()}

            # Encontra quem paga mais que a média
            pagando_acima = {dep: m for dep, m in dep_medias.items() if m > media * 1.3}

            if pagando_acima:
                suspicious_suppliers.append({
                    "fornecedor_cnpj": records[0]["cnpj"],
                    "fornecedor_nome": records[0]["nome_fornecedor"],
                    "tipo_despesa": records[0]["tipo"],
                    "num_transacoes": len(records),
                    "preco_medio": media,
                    "preco_min": min(valores),
                    "preco_max": max(valores),
                    "coef_variacao": cv,
                    "deputados_pagando_acima": [
                        {"deputado_id": dep, "media_paga": m, "diferenca_pct": (m/media - 1) * 100}
                        for dep, m in sorted(pagando_acima.items(), key=lambda x: x[1], reverse=True)
                    ],
                })

    suspicious_suppliers.sort(key=lambda x: x["preco_max"] - x["preco_min"], reverse=True)

    return {
        "fornecedores_preco_variavel": len(suspicious_suppliers),
        "top_suspeitos": suspicious_suppliers[:50],
    }


def analyze_deputy_spending_patterns(despesas: list) -> dict:
    """
    Analisa padrões de gastos por deputado.
    Identifica deputados que consistentemente pagam acima da média.
    """
    log("Analisando padrões de gastos por deputado...")

    # Primeiro, calcula médias por tipo
    type_averages = defaultdict(lambda: {"sum": 0, "count": 0})
    for d in despesas:
        tipo = d.get("tipoDespesa", "OUTROS")
        valor = d.get("valorLiquido") or d.get("valorDocumento") or d.get("valor", 0)
        if valor > 0:
            type_averages[tipo]["sum"] += valor
            type_averages[tipo]["count"] += 1

    type_avg = {t: v["sum"]/v["count"] if v["count"] > 0 else 0 for t, v in type_averages.items()}

    # Agora analisa cada deputado
    deputy_analysis = defaultdict(lambda: {
        "total_gasto": 0,
        "num_transacoes": 0,
        "gastos_acima_media": 0,
        "valor_acima_media": 0,
        "tipos": defaultdict(lambda: {"count": 0, "total": 0, "acima_media": 0}),
    })

    for d in despesas:
        dep_id = str(d.get("deputadoId", ""))
        tipo = d.get("tipoDespesa", "OUTROS")
        valor = d.get("valorLiquido") or d.get("valorDocumento") or d.get("valor", 0)

        if not dep_id or valor <= 0:
            continue

        avg = type_avg.get(tipo, 0)
        acima = valor > avg * 1.3  # 30% acima da média

        deputy_analysis[dep_id]["total_gasto"] += valor
        deputy_analysis[dep_id]["num_transacoes"] += 1
        deputy_analysis[dep_id]["tipos"][tipo]["count"] += 1
        deputy_analysis[dep_id]["tipos"][tipo]["total"] += valor

        if acima:
            deputy_analysis[dep_id]["gastos_acima_media"] += 1
            deputy_analysis[dep_id]["valor_acima_media"] += valor - avg
            deputy_analysis[dep_id]["tipos"][tipo]["acima_media"] += 1

    # Calcula índice de superfaturamento
    results = []
    for dep_id, info in deputy_analysis.items():
        if info["num_transacoes"] < 10:
            continue

        pct_acima = info["gastos_acima_media"] / info["num_transacoes"] * 100

        # Score de superfaturamento
        score = 0
        score += min(50, pct_acima)  # % de transações acima da média (max 50)
        score += min(30, info["valor_acima_media"] / 10000)  # Valor excedente (max 30)

        # Tipos com mais gastos acima da média
        tipos_suspeitos = []
        for tipo, tinfo in info["tipos"].items():
            if tinfo["count"] >= 3 and tinfo["acima_media"] / tinfo["count"] > 0.5:
                tipos_suspeitos.append({
                    "tipo": tipo,
                    "transacoes": tinfo["count"],
                    "acima_media": tinfo["acima_media"],
                    "total": tinfo["total"],
                })

        results.append({
            "deputado_id": dep_id,
            "total_gasto": info["total_gasto"],
            "num_transacoes": info["num_transacoes"],
            "gastos_acima_media": info["gastos_acima_media"],
            "pct_acima_media": pct_acima,
            "valor_excedente_estimado": info["valor_acima_media"],
            "score_superfaturamento": score,
            "tipos_suspeitos": sorted(tipos_suspeitos, key=lambda x: x["acima_media"], reverse=True)[:5],
        })

    results.sort(key=lambda x: x["score_superfaturamento"], reverse=True)

    return {
        "deputados_analisados": len(results),
        "top_suspeitos": results[:30],
    }


def analyze_supplier_concentration(despesas: list) -> dict:
    """
    Analisa concentração de gastos em poucos fornecedores.
    Deputado que gasta muito com poucos fornecedores = suspeito.
    """
    log("Analisando concentração de fornecedores...")

    deputy_suppliers = defaultdict(lambda: defaultdict(float))

    for d in despesas:
        dep_id = str(d.get("deputadoId", ""))
        cnpj = d.get("cnpjCpfFornecedor", "")
        valor = d.get("valorLiquido") or d.get("valorDocumento") or d.get("valor", 0)

        if dep_id and cnpj and valor > 0:
            deputy_suppliers[dep_id][cnpj] += valor

    results = []
    for dep_id, suppliers in deputy_suppliers.items():
        if len(suppliers) < 3:
            continue

        total = sum(suppliers.values())
        sorted_suppliers = sorted(suppliers.items(), key=lambda x: x[1], reverse=True)

        # Concentração no top 3
        top3_value = sum(v for _, v in sorted_suppliers[:3])
        concentration = top3_value / total if total > 0 else 0

        # Índice HHI (Herfindahl-Hirschman Index)
        hhi = sum((v/total * 100) ** 2 for v in suppliers.values()) if total > 0 else 0

        if concentration > 0.7 or hhi > 3000:  # Alta concentração
            results.append({
                "deputado_id": dep_id,
                "total_gasto": total,
                "num_fornecedores": len(suppliers),
                "concentracao_top3": concentration,
                "hhi_index": hhi,
                "top_fornecedores": [
                    {"cnpj": cnpj, "valor": val, "pct": val/total*100}
                    for cnpj, val in sorted_suppliers[:5]
                ],
            })

    results.sort(key=lambda x: x["hhi_index"], reverse=True)

    return {
        "deputados_alta_concentracao": len(results),
        "top_concentracao": results[:30],
    }


def generate_price_report() -> dict:
    """Gera relatório completo de análise de preços."""
    log("=" * 60)
    log("ANÁLISE DE PREÇOS E SUPERFATURAMENTO")
    log("=" * 60)

    # Carrega despesas
    despesas = load_all(DATA_DIR / "raw" / "camara" / "despesas")
    if not despesas:
        despesas = load_all(DATA_DIR / "processed" / "despesas")

    if not despesas:
        return {"error": "No despesas data found"}

    log(f"Total de despesas carregadas: {len(despesas):,}")

    report = {
        "timestamp": datetime.now().isoformat(),
        "total_despesas": len(despesas),
        "preco_por_tipo": analyze_price_by_type(despesas),
        "variacao_fornecedor": analyze_price_by_supplier(despesas),
        "padrao_deputado": analyze_deputy_spending_patterns(despesas),
        "concentracao": analyze_supplier_concentration(despesas),
    }

    # Resumo
    report["resumo"] = {
        "tipos_analisados": len(report["preco_por_tipo"]),
        "fornecedores_suspeitos": report["variacao_fornecedor"]["fornecedores_preco_variavel"],
        "deputados_suspeitos": len([d for d in report["padrao_deputado"]["top_suspeitos"]
                                    if d["score_superfaturamento"] > 30]),
        "deputados_alta_concentracao": report["concentracao"]["deputados_alta_concentracao"],
    }

    # Salva
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = DATA_DIR / "curated" / f"analise_precos_superfaturamento_{timestamp}.json"
    save_json(report, path)

    return report


def main():
    report = generate_price_report()

    print(f"\n{'=' * 60}")
    print("RESUMO DA ANÁLISE DE PREÇOS")
    print(f"{'=' * 60}")

    for key, value in report.get("resumo", {}).items():
        print(f"  {key}: {value}")

    # Alertas de superfaturamento
    print(f"\n{'=' * 60}")
    print("DEPUTADOS COM POSSÍVEL SUPERFATURAMENTO")
    print(f"{'=' * 60}")

    for i, d in enumerate(report.get("padrao_deputado", {}).get("top_suspeitos", [])[:10], 1):
        print(f"\n{i}. Deputado ID: {d['deputado_id']}")
        print(f"   Total gasto: R$ {d['total_gasto']:,.2f}")
        print(f"   Transações acima da média: {d['pct_acima_media']:.1f}%")
        print(f"   Valor excedente estimado: R$ {d['valor_excedente_estimado']:,.2f}")
        print(f"   Score de superfaturamento: {d['score_superfaturamento']:.1f}")
        if d.get("tipos_suspeitos"):
            print(f"   Tipos mais suspeitos:")
            for t in d["tipos_suspeitos"][:3]:
                print(f"     - {t['tipo']}: {t['acima_media']}/{t['transacoes']} acima da média")

    # Fornecedores com preços muito variados
    print(f"\n{'=' * 60}")
    print("FORNECEDORES COM GRANDE VARIAÇÃO DE PREÇOS")
    print(f"{'=' * 60}")

    for i, f in enumerate(report.get("variacao_fornecedor", {}).get("top_suspeitos", [])[:5], 1):
        print(f"\n{i}. {f['fornecedor_nome']}")
        print(f"   CNPJ: {f['fornecedor_cnpj']}")
        print(f"   Tipo: {f['tipo_despesa']}")
        print(f"   Preço: R$ {f['preco_min']:,.2f} a R$ {f['preco_max']:,.2f}")
        print(f"   Variação: {f['coef_variacao']*100:.1f}%")
        if f.get("deputados_pagando_acima"):
            print(f"   Deputados pagando mais:")
            for d in f["deputados_pagando_acima"][:3]:
                print(f"     - {d['deputado_id']}: +{d['diferenca_pct']:.1f}% acima da média")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
Análise Geográfica - Normalização de Gastos por Distância.

Deputados de estados mais distantes naturalmente gastam mais com:
- Passagens aéreas
- Hospedagem
- Combustível (para viagens dentro do estado)

Este script normaliza os gastos considerando a distância da UF até Brasília.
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

# Distância aproximada de cada capital até Brasília (km)
# Fonte: Google Maps (distância rodoviária)
DISTANCIA_BRASILIA = {
    "AC": 3123,  # Rio Branco
    "AL": 2078,  # Maceió
    "AM": 3490,  # Manaus
    "AP": 2030,  # Macapá
    "BA": 1446,  # Salvador
    "CE": 2378,  # Fortaleza
    "DF": 0,     # Brasília
    "ES": 1238,  # Vitória
    "GO": 209,   # Goiânia
    "MA": 2157,  # São Luís
    "MG": 716,   # Belo Horizonte
    "MS": 1134,  # Campo Grande
    "MT": 1133,  # Cuiabá
    "PA": 2120,  # Belém
    "PB": 2245,  # João Pessoa
    "PE": 2220,  # Recife
    "PI": 1789,  # Teresina
    "PR": 1366,  # Curitiba
    "RJ": 1148,  # Rio de Janeiro
    "RN": 2422,  # Natal
    "RO": 2589,  # Porto Velho
    "RR": 4275,  # Boa Vista
    "RS": 2027,  # Porto Alegre
    "SC": 1673,  # Florianópolis
    "SE": 1855,  # Aracaju
    "SP": 1015,  # São Paulo
    "TO": 973,   # Palmas
}

# Categorias de distância
def get_distance_category(uf: str) -> str:
    dist = DISTANCIA_BRASILIA.get(uf.upper(), 1500)
    if dist == 0:
        return "LOCAL"  # Brasília
    elif dist < 500:
        return "PROXIMO"  # Goiás, entorno
    elif dist < 1200:
        return "MEDIO"  # MG, SP, MT, MS, TO
    elif dist < 2000:
        return "DISTANTE"  # PR, RJ, BA, etc
    else:
        return "MUITO_DISTANTE"  # Norte, Nordeste extremo


def log(message: str, level: str = "INFO"):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{timestamp}] [{level}] {message}")


def save_json(data, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, default=str)
    log(f"Saved to {path}")


def load_all_json(dir_path: Path) -> list:
    data = []
    if dir_path.exists():
        for f in dir_path.glob("*.json"):
            try:
                data.extend(json.load(open(f)))
            except:
                pass
    return data


def analyze_by_distance(despesas: list, parlamentares: dict) -> dict:
    """
    Analisa gastos normalizados pela distância.
    """
    log("Analisando gastos por distância...")

    # Tipos de despesa sensíveis à distância
    TIPOS_DISTANCIA = {
        "PASSAGEM AÉREA - SIGEPA": "MUITO_SENSIVEL",
        "PASSAGENS AÉREAS": "MUITO_SENSIVEL",
        "HOSPEDAGEM ,EXCETO DO PARLAMENTAR NO DISTRITO FEDERAL.": "SENSIVEL",
        "COMBUSTÍVEIS E LUBRIFICANTES.": "POUCO_SENSIVEL",
        "SERVIÇO DE TÁXI, PEDÁGIO E ESTACIONAMENTO": "POUCO_SENSIVEL",
    }

    # Agrupa gastos por deputado e tipo
    gastos_por_dep = defaultdict(lambda: defaultdict(float))
    dep_uf = {}

    for d in despesas:
        dep_id = str(d.get("deputadoId", ""))
        tipo = d.get("tipoDespesa", "OUTROS")
        valor = d.get("valorLiquido") or d.get("valorDocumento") or d.get("valor", 0)

        if dep_id and valor > 0:
            gastos_por_dep[dep_id][tipo] += valor

            # Pega UF do parlamentar
            if dep_id not in dep_uf:
                parl = parlamentares.get(dep_id, {})
                dep_uf[dep_id] = parl.get("siglaUf", parl.get("uf", "DF"))

    # Calcula médias por categoria de distância e tipo
    medias_por_categoria = defaultdict(lambda: defaultdict(list))

    for dep_id, gastos in gastos_por_dep.items():
        uf = dep_uf.get(dep_id, "DF")
        categoria = get_distance_category(uf)

        for tipo, valor in gastos.items():
            medias_por_categoria[categoria][tipo].append(valor)

    # Calcula estatísticas
    stats_por_categoria = {}
    for cat, tipos in medias_por_categoria.items():
        stats_por_categoria[cat] = {}
        for tipo, valores in tipos.items():
            if len(valores) >= 3:
                stats_por_categoria[cat][tipo] = {
                    "media": statistics.mean(valores),
                    "mediana": statistics.median(valores),
                    "desvio": statistics.stdev(valores) if len(valores) > 1 else 0,
                    "n": len(valores),
                }

    # Identifica anomalias normalizadas
    anomalias = []

    for dep_id, gastos in gastos_por_dep.items():
        uf = dep_uf.get(dep_id, "DF")
        categoria = get_distance_category(uf)
        parl = parlamentares.get(dep_id, {})

        for tipo, valor in gastos.items():
            # Pega estatísticas da categoria
            cat_stats = stats_por_categoria.get(categoria, {}).get(tipo)
            if not cat_stats or cat_stats["n"] < 3:
                continue

            media = cat_stats["media"]
            desvio = cat_stats["desvio"]

            # Verifica se está muito acima da média da MESMA categoria
            if desvio > 0 and valor > media + 2 * desvio:
                sensibilidade = TIPOS_DISTANCIA.get(tipo, "NAO_SENSIVEL")

                anomalias.append({
                    "deputado_id": dep_id,
                    "deputado_nome": parl.get("nome", f"ID {dep_id}"),
                    "deputado_partido": parl.get("siglaPartido", ""),
                    "deputado_uf": uf,
                    "categoria_distancia": categoria,
                    "tipo_despesa": tipo,
                    "sensibilidade_distancia": sensibilidade,
                    "valor": valor,
                    "media_categoria": media,
                    "desvios_acima": (valor - media) / desvio if desvio else 0,
                    "excedente": valor - media,
                    "explicacao": f"Gasto de R$ {valor:,.2f} em '{tipo}' está {((valor/media-1)*100):.0f}% acima " +
                                  f"da média de R$ {media:,.2f} para deputados da categoria '{categoria}' " +
                                  f"(estados a {DISTANCIA_BRASILIA.get(uf, 0):,}km de Brasília).",
                })

    anomalias.sort(key=lambda x: x["excedente"], reverse=True)

    return {
        "stats_por_categoria": stats_por_categoria,
        "anomalias_normalizadas": anomalias[:100],
        "distancias_uf": DISTANCIA_BRASILIA,
    }


def calculate_expected_spending(uf: str, tipo: str, stats_por_categoria: dict) -> float:
    """Calcula o gasto esperado para um deputado baseado na sua UF."""
    categoria = get_distance_category(uf)
    cat_stats = stats_por_categoria.get(categoria, {}).get(tipo, {})
    return cat_stats.get("media", 0)


def generate_geographic_report() -> dict:
    """Gera relatório de análise geográfica."""
    log("=" * 60)
    log("ANÁLISE GEOGRÁFICA - NORMALIZAÇÃO POR DISTÂNCIA")
    log("=" * 60)

    # Carrega dados
    despesas = load_all_json(DATA_DIR / "raw" / "camara" / "despesas")
    log(f"Despesas carregadas: {len(despesas)}")

    parlamentares_list = load_all_json(DATA_DIR / "raw" / "camara" / "deputados")
    parlamentares = {str(p["id"]): p for p in parlamentares_list if "id" in p}
    log(f"Parlamentares carregados: {len(parlamentares)}")

    # Análise
    analysis = analyze_by_distance(despesas, parlamentares)

    report = {
        "timestamp": datetime.now().isoformat(),
        "metodologia": {
            "descricao": "Gastos são comparados com a média de deputados da MESMA faixa de distância de Brasília",
            "categorias": {
                "LOCAL": "Brasília (0km)",
                "PROXIMO": "Até 500km (GO)",
                "MEDIO": "500-1200km (MG, SP, MT, MS, TO)",
                "DISTANTE": "1200-2000km (PR, RJ, BA, SC, RS)",
                "MUITO_DISTANTE": ">2000km (Norte, Nordeste)",
            },
            "tipos_sensiveis": {
                "MUITO_SENSIVEL": "Passagens aéreas - variam muito com distância",
                "SENSIVEL": "Hospedagem - deputados distantes precisam mais",
                "POUCO_SENSIVEL": "Combustível, táxi - alguma variação",
                "NAO_SENSIVEL": "Outros tipos - não deveriam variar com distância",
            },
        },
        **analysis,
    }

    # Resumo
    anomalias = analysis.get("anomalias_normalizadas", [])
    report["resumo"] = {
        "total_anomalias_normalizadas": len(anomalias),
        "valor_total_excedente": sum(a.get("excedente", 0) for a in anomalias),
        "top_tipos": defaultdict(int),
    }

    for a in anomalias:
        report["resumo"]["top_tipos"][a["tipo_despesa"]] += 1

    report["resumo"]["top_tipos"] = dict(report["resumo"]["top_tipos"])

    # Salva
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = DATA_DIR / "curated" / f"analise_geografica_{timestamp}.json"
    save_json(report, path)

    return report


def main():
    report = generate_geographic_report()

    print(f"\n{'=' * 60}")
    print("ANÁLISE GEOGRÁFICA - RESULTADOS")
    print(f"{'=' * 60}")

    resumo = report.get("resumo", {})
    print(f"\nAnomalias encontradas (após normalização): {resumo.get('total_anomalias_normalizadas', 0)}")
    print(f"Valor total excedente: R$ {resumo.get('valor_total_excedente', 0):,.2f}")

    print("\nTipos de despesa com mais anomalias:")
    for tipo, count in sorted(resumo.get("top_tipos", {}).items(), key=lambda x: x[1], reverse=True)[:5]:
        print(f"  {tipo}: {count}")

    print(f"\n{'=' * 60}")
    print("TOP ANOMALIAS (NORMALIZADAS POR DISTÂNCIA)")
    print(f"{'=' * 60}")

    for i, a in enumerate(report.get("anomalias_normalizadas", [])[:10], 1):
        print(f"\n{i}. {a['deputado_nome']} ({a['deputado_partido']}-{a['deputado_uf']})")
        print(f"   Categoria: {a['categoria_distancia']} ({DISTANCIA_BRASILIA.get(a['deputado_uf'], 0):,}km)")
        print(f"   Tipo: {a['tipo_despesa']}")
        print(f"   Valor: R$ {a['valor']:,.2f} (média categoria: R$ {a['media_categoria']:,.2f})")
        print(f"   Excedente: R$ {a['excedente']:,.2f} ({a['desvios_acima']:.1f} desvios acima)")


if __name__ == "__main__":
    main()

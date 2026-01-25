#!/usr/bin/env python3
"""
Análise de Funcionários de Gabinete - Detecção de Fraudes.

Detecta padrões suspeitos:

1. NEPOTISMO:
   - Funcionários com mesmo sobrenome do deputado
   - Funcionários com sobrenome de cônjuge (se disponível)

2. FUNCIONÁRIOS FANTASMAS:
   - Funcionários que aparecem em múltiplos gabinetes simultaneamente
   - Funcionários com salário muito acima da média para o cargo
   - Funcionários sem histórico de atuação

3. TROCA DE FAVORES:
   - Deputados que contratam parentes uns dos outros
   - Padrão: Deputado A contrata parente de B, e B contrata parente de A
   - Funcionários que "circulam" entre gabinetes de mesmo partido/região

4. ANÁLISE DE CARGOS:
   - Cargos técnicos ocupados por pessoas sem qualificação aparente
   - Salários incompatíveis com as funções

5. PADRÕES TEMPORAIS:
   - Contratações em massa próximas a eleições
   - Funcionários contratados e demitidos rapidamente
"""

import json
import re
import unicodedata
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


def load_all_json(dir_path: Path, pattern: str = "*.json") -> list:
    """Load all JSON files from directory, handling both list and dict formats."""
    data = []
    if dir_path.exists():
        for f in sorted(dir_path.glob(pattern), reverse=True):  # Newest first
            try:
                with open(f) as fp:
                    content = json.load(fp)

                # Handle dict-wrapped data (e.g., {"dados": [...]})
                if isinstance(content, dict):
                    # Look for common wrapper keys
                    for key in ["dados", "data", "items", "results"]:
                        if key in content and isinstance(content[key], list):
                            data.extend(content[key])
                            break
                elif isinstance(content, list):
                    data.extend(content)
            except Exception as e:
                log(f"  Error loading {f}: {e}", "WARN")
    return data


def load_funcionarios(dir_path: Path) -> list:
    """Load funcionarios data, preferring processed secretarios file."""
    # Prefer secretarios_parlamentares (processed) over funcionarios_camara (raw)
    for f in sorted(dir_path.glob("secretarios_parlamentares_*.json"), reverse=True):
        try:
            with open(f) as fp:
                data = json.load(fp)
                if isinstance(data, list) and len(data) > 0:
                    log(f"  Loaded from {f.name}")
                    return data
        except:
            pass

    # Fallback to general load
    return load_all_json(dir_path)


def normalize_text(text: str) -> str:
    if not text:
        return ""
    text = unicodedata.normalize('NFKD', str(text))
    text = text.encode('ASCII', 'ignore').decode('ASCII')
    return text.upper().strip()


def extract_surnames(name: str) -> set:
    """Extrai todos os sobrenomes de um nome."""
    name = normalize_text(name)
    parts = name.split()
    if len(parts) >= 2:
        # Ignora preposições e nomes muito curtos
        ignore = {'DE', 'DA', 'DO', 'DOS', 'DAS', 'E', 'DR', 'DRA', 'JR', 'JUNIOR', 'FILHO', 'NETO'}
        return set(p for p in parts[1:] if p not in ignore and len(p) > 2)
    return set()


def extract_first_surname(name: str) -> str:
    """Extrai o primeiro sobrenome significativo."""
    surnames = extract_surnames(name)
    if surnames:
        return sorted(surnames)[0]
    return ""


def detect_nepotism(funcionarios: list, deputados: dict) -> list:
    """
    Detecta possível nepotismo - funcionários com mesmo sobrenome do deputado.
    """
    log("Analisando nepotismo...")

    alerts = []

    # Agrupa funcionários por deputado
    by_deputado = defaultdict(list)
    for f in funcionarios:
        dep_id = str(f.get("deputadoId", ""))
        if dep_id:
            by_deputado[dep_id].append(f)

    for dep_id, funcs in by_deputado.items():
        dep_info = deputados.get(dep_id, {})
        dep_nome = dep_info.get("nome", "")
        dep_sobrenomes = extract_surnames(dep_nome)

        if not dep_sobrenomes:
            continue

        for func in funcs:
            func_nome = func.get("nome", "")
            func_sobrenomes = extract_surnames(func_nome)

            # Verifica sobrenomes em comum
            common = dep_sobrenomes & func_sobrenomes

            if common:
                # Calcula confiança baseada em quantos sobrenomes coincidem
                # e se são sobrenomes comuns ou raros
                sobrenomes_comuns = {'SILVA', 'SANTOS', 'SOUZA', 'OLIVEIRA', 'PEREIRA',
                                     'COSTA', 'RODRIGUES', 'ALMEIDA', 'NASCIMENTO', 'LIMA',
                                     'ARAUJO', 'FERNANDES', 'CARVALHO', 'GOMES', 'MARTINS',
                                     'RIBEIRO', 'ALVES', 'MONTEIRO', 'MENDES', 'BARROS'}

                # Se for sobrenome muito comum, menor confiança
                raros = common - sobrenomes_comuns
                confianca = 0.9 if raros else 0.5

                # Se mais de um sobrenome coincide, maior confiança
                if len(common) > 1:
                    confianca = min(0.95, confianca + 0.2)

                salario = func.get("remuneracaoBruta", 0) or func.get("salario", 0) or 0

                alerts.append({
                    "tipo": "NEPOTISMO",
                    "deputado_id": dep_id,
                    "deputado_nome": dep_nome,
                    "deputado_partido": dep_info.get("siglaPartido", func.get("deputadoPartido", "")),
                    "deputado_uf": dep_info.get("siglaUf", func.get("deputadoUf", "")),
                    "funcionario_nome": func_nome,
                    "funcionario_cargo": func.get("cargo", func.get("tipoCargo", "")),
                    "funcionario_salario": salario,
                    "sobrenomes_comuns": list(common),
                    "confianca": confianca,
                    "explicacao": f"Funcionário '{func_nome}' compartilha sobrenome(s) {list(common)} com o deputado '{dep_nome}'. " +
                                  ("Sobrenomes incomuns aumentam a probabilidade de parentesco." if raros else
                                   "Sobrenomes comuns na população - pode ser coincidência."),
                })

    # Ordena por confiança
    alerts.sort(key=lambda x: (x["confianca"], x.get("funcionario_salario", 0)), reverse=True)

    log(f"  Encontrados {len(alerts)} possíveis casos de nepotismo")
    return alerts


def detect_multi_office(funcionarios: list) -> list:
    """
    Detecta funcionários que aparecem em múltiplos gabinetes.
    """
    log("Analisando funcionários em múltiplos gabinetes...")

    # Agrupa por nome normalizado
    by_nome = defaultdict(list)
    for f in funcionarios:
        nome = normalize_text(f.get("nome", ""))
        if nome and len(nome) > 10:  # Nome precisa ter tamanho mínimo
            by_nome[nome].append(f)

    alerts = []
    for nome, ocorrencias in by_nome.items():
        if len(ocorrencias) > 1:
            # Verifica se são gabinetes diferentes
            gabinetes = set(str(o.get("deputadoId", "")) for o in ocorrencias)

            if len(gabinetes) > 1:
                total_salario = sum(o.get("remuneracaoBruta", 0) or o.get("salario", 0) or 0 for o in ocorrencias)

                deputados_info = []
                for o in ocorrencias:
                    deputados_info.append({
                        "deputado_id": str(o.get("deputadoId", "")),
                        "deputado_nome": o.get("deputadoNome", ""),
                        "deputado_partido": o.get("deputadoPartido", ""),
                        "cargo": o.get("cargo", o.get("tipoCargo", "")),
                        "salario": o.get("remuneracaoBruta", 0) or o.get("salario", 0) or 0,
                    })

                alerts.append({
                    "tipo": "MULTI_GABINETE",
                    "funcionario_nome": nome,
                    "num_gabinetes": len(gabinetes),
                    "salario_total": total_salario,
                    "gabinetes": deputados_info,
                    "confianca": 0.95 if len(gabinetes) > 2 else 0.8,
                    "explicacao": f"Funcionário '{nome}' aparece em {len(gabinetes)} gabinetes diferentes. " +
                                  f"Salário total: R$ {total_salario:,.2f}. Possível funcionário fantasma ou acúmulo irregular.",
                })

    alerts.sort(key=lambda x: x["num_gabinetes"], reverse=True)

    log(f"  Encontrados {len(alerts)} funcionários em múltiplos gabinetes")
    return alerts


def detect_favor_exchange(funcionarios: list, deputados: dict) -> list:
    """
    Detecta troca de favores - Deputado A contrata parente de B e vice-versa.
    """
    log("Analisando trocas de favor...")

    alerts = []

    # Mapeia sobrenomes dos deputados
    dep_sobrenomes = {}
    for dep_id, dep_info in deputados.items():
        dep_nome = dep_info.get("nome", "")
        sobrenomes = extract_surnames(dep_nome)
        if sobrenomes:
            dep_sobrenomes[dep_id] = {
                "nome": dep_nome,
                "sobrenomes": sobrenomes,
                "partido": dep_info.get("siglaPartido", ""),
                "uf": dep_info.get("siglaUf", ""),
            }

    # Agrupa funcionários por deputado
    funcs_by_dep = defaultdict(list)
    for f in funcionarios:
        dep_id = str(f.get("deputadoId", ""))
        if dep_id:
            funcs_by_dep[dep_id].append(f)

    # Para cada par de deputados, verifica se há troca
    dep_ids = list(dep_sobrenomes.keys())
    trocas = []

    for i, dep_a in enumerate(dep_ids):
        for dep_b in dep_ids[i+1:]:
            info_a = dep_sobrenomes[dep_a]
            info_b = dep_sobrenomes[dep_b]

            # Funcionários de A que têm sobrenome de B
            a_contrata_parente_b = []
            for f in funcs_by_dep.get(dep_a, []):
                func_sobrenomes = extract_surnames(f.get("nome", ""))
                common = func_sobrenomes & info_b["sobrenomes"]
                if common:
                    a_contrata_parente_b.append({
                        "nome": f.get("nome", ""),
                        "sobrenomes_comuns": list(common),
                    })

            # Funcionários de B que têm sobrenome de A
            b_contrata_parente_a = []
            for f in funcs_by_dep.get(dep_b, []):
                func_sobrenomes = extract_surnames(f.get("nome", ""))
                common = func_sobrenomes & info_a["sobrenomes"]
                if common:
                    b_contrata_parente_a.append({
                        "nome": f.get("nome", ""),
                        "sobrenomes_comuns": list(common),
                    })

            # Se ambos contratam parentes um do outro = troca de favores!
            if a_contrata_parente_b and b_contrata_parente_a:
                trocas.append({
                    "tipo": "TROCA_FAVORES",
                    "deputado_a": {
                        "id": dep_a,
                        "nome": info_a["nome"],
                        "partido": info_a["partido"],
                        "uf": info_a["uf"],
                        "contrata_parentes_de_b": a_contrata_parente_b,
                    },
                    "deputado_b": {
                        "id": dep_b,
                        "nome": info_b["nome"],
                        "partido": info_b["partido"],
                        "uf": info_b["uf"],
                        "contrata_parentes_de_a": b_contrata_parente_a,
                    },
                    "confianca": 0.85,
                    "explicacao": f"Possível troca de favores: {info_a['nome']} contrata pessoas com sobrenome de {info_b['nome']} e vice-versa.",
                })

    log(f"  Encontradas {len(trocas)} possíveis trocas de favor")
    return trocas


def detect_high_salary_outliers(funcionarios: list) -> list:
    """
    Detecta funcionários com salários muito acima da média para o cargo.
    """
    log("Analisando salários atípicos...")

    # Agrupa por cargo
    by_cargo = defaultdict(list)
    for f in funcionarios:
        cargo = normalize_text(f.get("cargo", f.get("tipoCargo", "OUTROS")))
        salario = f.get("remuneracaoBruta", 0) or f.get("salario", 0) or 0
        if salario > 0:
            by_cargo[cargo].append({
                "func": f,
                "salario": salario,
            })

    alerts = []

    for cargo, records in by_cargo.items():
        if len(records) < 5:
            continue

        salarios = [r["salario"] for r in records]
        import statistics
        media = statistics.mean(salarios)
        try:
            desvio = statistics.stdev(salarios)
        except:
            desvio = 0

        # Identifica outliers (> 2 desvios acima)
        threshold = media + 2 * desvio

        for r in records:
            if r["salario"] > threshold and r["salario"] > media * 1.5:
                f = r["func"]
                alerts.append({
                    "tipo": "SALARIO_ATIPICO",
                    "funcionario_nome": f.get("nome", ""),
                    "cargo": cargo,
                    "salario": r["salario"],
                    "media_cargo": media,
                    "desvios_acima": (r["salario"] - media) / desvio if desvio else 0,
                    "deputado_id": str(f.get("deputadoId", "")),
                    "deputado_nome": f.get("deputadoNome", ""),
                    "deputado_partido": f.get("deputadoPartido", ""),
                    "confianca": min(0.9, 0.5 + (r["salario"] - media) / media * 0.5),
                    "explicacao": f"Salário de R$ {r['salario']:,.2f} está {((r['salario']/media - 1)*100):.0f}% acima " +
                                  f"da média de R$ {media:,.2f} para o cargo '{cargo}'.",
                })

    alerts.sort(key=lambda x: x["salario"], reverse=True)

    log(f"  Encontrados {len(alerts)} salários atípicos")
    return alerts


def generate_report() -> dict:
    """Gera relatório completo de análise de funcionários."""
    log("=" * 60)
    log("ANÁLISE DE FUNCIONÁRIOS DE GABINETE")
    log("=" * 60)

    # Carrega dados
    funcionarios = load_funcionarios(DATA_DIR / "raw" / "camara" / "funcionarios")
    log(f"Funcionários carregados: {len(funcionarios)}")

    if not funcionarios:
        return {"error": "Sem dados de funcionários. Execute ingest_funcionarios.py primeiro."}

    # Carrega deputados
    deputados_list = load_all_json(DATA_DIR / "raw" / "camara" / "deputados")
    deputados = {str(d["id"]): d for d in deputados_list if "id" in d}
    log(f"Deputados carregados: {len(deputados)}")

    # Executa análises
    report = {
        "timestamp": datetime.now().isoformat(),
        "total_funcionarios": len(funcionarios),
        "total_deputados": len(deputados),
    }

    # 1. Nepotismo
    report["nepotismo"] = detect_nepotism(funcionarios, deputados)

    # 2. Múltiplos gabinetes
    report["multi_gabinete"] = detect_multi_office(funcionarios)

    # 3. Troca de favores
    report["troca_favores"] = detect_favor_exchange(funcionarios, deputados)

    # 4. Salários atípicos
    report["salarios_atipicos"] = detect_high_salary_outliers(funcionarios)

    # Resumo
    report["resumo"] = {
        "casos_nepotismo": len(report["nepotismo"]),
        "casos_nepotismo_alta_confianca": len([n for n in report["nepotismo"] if n["confianca"] >= 0.7]),
        "funcionarios_multi_gabinete": len(report["multi_gabinete"]),
        "trocas_favor": len(report["troca_favores"]),
        "salarios_atipicos": len(report["salarios_atipicos"]),
    }

    # Estatísticas por partido
    partido_stats = defaultdict(lambda: {"nepotismo": 0, "total_funcionarios": 0})
    for n in report["nepotismo"]:
        partido = n.get("deputado_partido", "?")
        partido_stats[partido]["nepotismo"] += 1

    for f in funcionarios:
        partido = f.get("deputadoPartido", "?")
        partido_stats[partido]["total_funcionarios"] += 1

    report["por_partido"] = dict(partido_stats)

    # Salva
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = DATA_DIR / "curated" / f"analise_funcionarios_{timestamp}.json"
    save_json(report, path)

    return report


def main():
    report = generate_report()

    print(f"\n{'=' * 60}")
    print("RESUMO DA ANÁLISE DE FUNCIONÁRIOS")
    print(f"{'=' * 60}")

    resumo = report.get("resumo", {})
    print(f"Total de funcionários: {report.get('total_funcionarios', 0):,}")
    print(f"Casos de nepotismo: {resumo.get('casos_nepotismo', 0)} ({resumo.get('casos_nepotismo_alta_confianca', 0)} alta confiança)")
    print(f"Funcionários em múltiplos gabinetes: {resumo.get('funcionarios_multi_gabinete', 0)}")
    print(f"Possíveis trocas de favor: {resumo.get('trocas_favor', 0)}")
    print(f"Salários atípicos: {resumo.get('salarios_atipicos', 0)}")

    # Top casos de nepotismo
    if report.get("nepotismo"):
        print(f"\n{'=' * 60}")
        print("TOP CASOS DE NEPOTISMO (ALTA CONFIANÇA)")
        print(f"{'=' * 60}")

        for i, n in enumerate([x for x in report["nepotismo"] if x["confianca"] >= 0.7][:10], 1):
            print(f"\n{i}. {n['deputado_nome']} ({n['deputado_partido']}-{n['deputado_uf']})")
            print(f"   Funcionário: {n['funcionario_nome']}")
            print(f"   Cargo: {n['funcionario_cargo']}")
            print(f"   Salário: R$ {n['funcionario_salario']:,.2f}")
            print(f"   Sobrenomes comuns: {', '.join(n['sobrenomes_comuns'])}")
            print(f"   Confiança: {n['confianca']*100:.0f}%")

    # Funcionários multi-gabinete
    if report.get("multi_gabinete"):
        print(f"\n{'=' * 60}")
        print("FUNCIONÁRIOS EM MÚLTIPLOS GABINETES")
        print(f"{'=' * 60}")

        for i, m in enumerate(report["multi_gabinete"][:5], 1):
            print(f"\n{i}. {m['funcionario_nome']}")
            print(f"   Gabinetes: {m['num_gabinetes']}")
            print(f"   Salário total: R$ {m['salario_total']:,.2f}")
            for g in m["gabinetes"]:
                print(f"     - {g['deputado_nome']} ({g['deputado_partido']}): {g['cargo']}")


if __name__ == "__main__":
    main()

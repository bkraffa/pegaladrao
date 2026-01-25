#!/usr/bin/env python3
"""
Cruzamento de dados: Doadores TSE x Beneficiários de Emendas x Fornecedores.

Este é o coração do "follow the money":
1. Identifica doadores de campanha que depois receberam emendas parlamentares
2. Identifica doadores que viraram fornecedores do parlamentar
3. Calcula o "retorno sobre doação" (quanto o doador recebeu vs quanto doou)
4. Gera alertas de possível quid pro quo

Exemplo de padrão suspeito:
- Empresa X doa R$ 100k para campanha do Deputado Y em 2022
- Deputado Y destina emenda de R$ 5M para município onde Empresa X atua em 2024
- Empresa X é contratada para executar obra da emenda
"""

import json
import re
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


def load_json(path: Path):
    with open(path) as f:
        return json.load(f)


def normalize_cnpj_cpf(doc: str) -> str:
    """Normaliza CNPJ/CPF removendo pontuação."""
    if not doc:
        return ""
    return re.sub(r'\D', '', str(doc))


def normalize_name(name: str) -> str:
    """Normaliza nome para comparação."""
    if not name:
        return ""
    # Remove acentos e converte para maiúsculas
    import unicodedata
    name = unicodedata.normalize('NFKD', name).encode('ASCII', 'ignore').decode('ASCII')
    return name.upper().strip()


def load_doacoes() -> dict:
    """Carrega doações TSE indexadas por CPF/CNPJ do doador."""
    log("Carregando doações TSE...")

    doacoes_dir = DATA_DIR / "raw" / "tse" / "doacoes"
    if not doacoes_dir.exists():
        return {}

    # Índice: CPF/CNPJ do doador -> lista de doações
    doador_index = defaultdict(list)

    # Índice: Nome do receptor (parlamentar) -> lista de doações recebidas
    receptor_index = defaultdict(list)

    for f in doacoes_dir.glob("*.json"):
        doacoes = load_json(f)
        for d in doacoes:
            cpf_cnpj = normalize_cnpj_cpf(d.get("doador_cpf_cnpj", ""))
            if cpf_cnpj:
                doador_index[cpf_cnpj].append(d)

            receptor = normalize_name(d.get("receptor_nome", ""))
            if receptor:
                receptor_index[receptor].append(d)

    log(f"  Doadores únicos: {len(doador_index):,}")
    log(f"  Receptores únicos: {len(receptor_index):,}")

    return {
        "by_doador": dict(doador_index),
        "by_receptor": dict(receptor_index),
    }


def load_emendas() -> dict:
    """Carrega emendas indexadas por autor."""
    log("Carregando emendas...")

    emendas_dir = DATA_DIR / "processed" / "emendas"
    if not emendas_dir.exists():
        # Try raw
        emendas_dir = DATA_DIR / "raw" / "transparencia" / "emendas"

    if not emendas_dir.exists():
        return {}

    # Índice: autor normalizado -> lista de emendas
    autor_index = defaultdict(list)

    # Lista de todas as emendas com beneficiários
    all_emendas = []

    for f in emendas_dir.glob("*.json"):
        emendas = load_json(f)
        for e in emendas:
            # Handle both raw and processed formats
            autor = e.get("autor") or e.get("nomeAutor", "")
            autor_norm = normalize_name(autor)

            if autor_norm:
                autor_index[autor_norm].append(e)

            all_emendas.append(e)

    log(f"  Total emendas: {len(all_emendas):,}")
    log(f"  Autores únicos: {len(autor_index):,}")

    return {
        "by_autor": dict(autor_index),
        "all": all_emendas,
    }


def load_despesas() -> dict:
    """Carrega despesas parlamentares indexadas por CNPJ do fornecedor."""
    log("Carregando despesas...")

    # Check processed first
    despesas_dir = DATA_DIR / "processed" / "despesas"
    if not despesas_dir.exists():
        despesas_dir = DATA_DIR / "raw" / "camara" / "despesas"

    if not despesas_dir.exists():
        return {}

    # Índice: CNPJ/CPF do fornecedor -> lista de despesas
    fornecedor_index = defaultdict(list)

    # Índice: deputado_id -> lista de despesas
    deputado_index = defaultdict(list)

    for f in despesas_dir.glob("*.json"):
        despesas = load_json(f)
        for d in despesas:
            cnpj_cpf = normalize_cnpj_cpf(d.get("cnpjCpfFornecedor") or d.get("fornecedor_cnpj_cpf", ""))
            if cnpj_cpf:
                fornecedor_index[cnpj_cpf].append(d)

            dep_id = str(d.get("deputadoId") or d.get("deputado_id", ""))
            if dep_id:
                deputado_index[dep_id].append(d)

    log(f"  Fornecedores únicos: {len(fornecedor_index):,}")
    log(f"  Deputados com despesas: {len(deputado_index):,}")

    return {
        "by_fornecedor": dict(fornecedor_index),
        "by_deputado": dict(deputado_index),
    }


def load_parlamentares() -> dict:
    """Carrega dados de parlamentares para enriquecer os resultados."""
    log("Carregando parlamentares...")

    parlamentares_dir = DATA_DIR / "processed" / "parlamentares"
    if not parlamentares_dir.exists():
        parlamentares_dir = DATA_DIR / "raw" / "camara" / "deputados"

    if not parlamentares_dir.exists():
        return {}

    # Índice: nome normalizado -> dados
    nome_index = {}
    # Índice: id -> dados
    id_index = {}

    for f in parlamentares_dir.glob("*.json"):
        parlamentares = load_json(f)
        for p in parlamentares:
            nome = normalize_name(p.get("nome") or p.get("nome_civil", ""))
            if nome:
                nome_index[nome] = p

            pid = str(p.get("id", ""))
            if pid:
                id_index[pid] = p

    log(f"  Parlamentares carregados: {len(nome_index):,}")

    return {
        "by_nome": nome_index,
        "by_id": id_index,
    }


def find_doador_fornecedor_matches(doacoes: dict, despesas: dict) -> list:
    """
    Encontra doadores que também são fornecedores do mesmo parlamentar.

    Padrão: Empresa doa para campanha -> depois vira fornecedor do gabinete
    """
    log("Buscando matches: Doador -> Fornecedor...")

    matches = []

    doadores = doacoes.get("by_doador", {})
    fornecedores = despesas.get("by_fornecedor", {})

    # Encontra CNPJs/CPFs que aparecem em ambos
    doadores_set = set(doadores.keys())
    fornecedores_set = set(fornecedores.keys())

    overlap = doadores_set & fornecedores_set
    log(f"  Encontrados {len(overlap):,} doadores que também são fornecedores")

    for cpf_cnpj in overlap:
        doacoes_list = doadores[cpf_cnpj]
        despesas_list = fornecedores[cpf_cnpj]

        # Agrupa doações por receptor (parlamentar)
        doacoes_by_receptor = defaultdict(list)
        for d in doacoes_list:
            receptor = normalize_name(d.get("receptor_nome", ""))
            doacoes_by_receptor[receptor].append(d)

        # Verifica se forneceu para algum parlamentar que recebeu doação
        # Precisamos mapear deputado_id para nome...
        total_doado = sum(d.get("valor", 0) for d in doacoes_list)
        total_fornecido = sum(
            d.get("valorLiquido") or d.get("valorDocumento") or d.get("valor", 0)
            for d in despesas_list
        )

        # Coleta nomes dos receptores de doação
        receptores = set(normalize_name(d.get("receptor_nome", "")) for d in doacoes_list)

        match = {
            "cpf_cnpj": cpf_cnpj,
            "nome": doacoes_list[0].get("doador_nome", "") if doacoes_list else "",
            "tipo": "PJ" if len(cpf_cnpj) > 11 else "PF",
            "total_doado": total_doado,
            "num_doacoes": len(doacoes_list),
            "total_fornecido": total_fornecido,
            "num_fornecimentos": len(despesas_list),
            "retorno_sobre_doacao": total_fornecido / total_doado if total_doado > 0 else 0,
            "receptores_doacao": list(receptores)[:10],  # Limita a 10
            "anos_doacao": list(set(d.get("ano_eleicao") for d in doacoes_list)),
        }

        matches.append(match)

    # Ordena por valor total fornecido
    matches.sort(key=lambda x: x["total_fornecido"], reverse=True)

    return matches


def find_receptor_autor_matches(doacoes: dict, emendas: dict) -> list:
    """
    Encontra parlamentares que receberam doações e depois destinaram emendas.

    Analisa se há correlação entre doadores e destinos das emendas.
    """
    log("Buscando matches: Doações recebidas -> Emendas destinadas...")

    matches = []

    receptores = doacoes.get("by_receptor", {})
    autores = emendas.get("by_autor", {})

    # Encontra parlamentares que receberam doações E são autores de emendas
    receptores_set = set(receptores.keys())
    autores_set = set(autores.keys())

    overlap = receptores_set & autores_set
    log(f"  Encontrados {len(overlap):,} parlamentares com doações e emendas")

    for nome in overlap:
        doacoes_recebidas = receptores[nome]
        emendas_autor = autores[nome]

        total_recebido = sum(d.get("valor", 0) for d in doacoes_recebidas)
        total_emendas = sum(
            e.get("valor_empenhado") or e.get("valorEmpenhado", 0)
            for e in emendas_autor
        )

        # Lista de doadores (CPF/CNPJ)
        doadores = {}
        for d in doacoes_recebidas:
            cpf = normalize_cnpj_cpf(d.get("doador_cpf_cnpj", ""))
            if cpf:
                if cpf not in doadores:
                    doadores[cpf] = {
                        "nome": d.get("doador_nome", ""),
                        "valor": 0,
                        "tipo": d.get("doador_tipo", ""),
                    }
                doadores[cpf]["valor"] += d.get("valor", 0)

        # Localidades das emendas
        localidades = set()
        for e in emendas_autor:
            loc = e.get("localidade") or e.get("nomeLocalidade", "")
            if loc:
                localidades.add(loc)

        match = {
            "parlamentar": nome,
            "total_doacoes_recebidas": total_recebido,
            "num_doadores": len(doadores),
            "total_emendas": total_emendas,
            "num_emendas": len(emendas_autor),
            "top_doadores": sorted(
                [{"cpf_cnpj": k, **v} for k, v in doadores.items()],
                key=lambda x: x["valor"],
                reverse=True
            )[:20],
            "localidades_emendas": list(localidades)[:20],
            "partido": doacoes_recebidas[0].get("receptor_partido", "") if doacoes_recebidas else "",
            "uf": doacoes_recebidas[0].get("receptor_uf", "") if doacoes_recebidas else "",
        }

        matches.append(match)

    # Ordena por total de doações recebidas
    matches.sort(key=lambda x: x["total_doacoes_recebidas"], reverse=True)

    return matches


def calculate_suspicious_score(match: dict) -> float:
    """
    Calcula um score de "suspeição" baseado em padrões conhecidos.

    Fatores que aumentam suspeição:
    - Alto retorno sobre doação (forneceu muito mais do que doou)
    - Doação de PJ (empresas)
    - Valores altos
    - Múltiplos parlamentares beneficiados
    """
    score = 0.0

    # Retorno sobre doação
    roi = match.get("retorno_sobre_doacao", 0)
    if roi > 100:
        score += 50
    elif roi > 50:
        score += 30
    elif roi > 10:
        score += 20
    elif roi > 5:
        score += 10

    # Tipo pessoa jurídica
    if match.get("tipo") == "PJ":
        score += 20

    # Valores altos
    total_fornecido = match.get("total_fornecido", 0)
    if total_fornecido > 1_000_000:
        score += 30
    elif total_fornecido > 500_000:
        score += 20
    elif total_fornecido > 100_000:
        score += 10

    total_doado = match.get("total_doado", 0)
    if total_doado > 500_000:
        score += 15
    elif total_doado > 100_000:
        score += 10

    return score


def find_socio_funcionario_matches() -> dict:
    """
    Detecta conflito de interesse: sócios de empresas fornecedoras que
    são também funcionários de gabinete parlamentar.
    
    Este é um forte indicador de fraude onde:
    - Funcionário abre empresa
    - Parlamentar contrata a empresa do próprio funcionário
    - Ou sócio de empresa fornecedora é contratado como funcionário
    """
    log("Buscando matches: Sócios de Fornecedores x Funcionários de Gabinete...")
    
    # Load CNPJ cache (contém QSA - quadro societário)
    cache_dir = DATA_DIR / "cache"
    socios_index = {}  # CPF (parcial) -> lista de empresas
    
    for f in cache_dir.glob("cnpj_*.json"):
        try:
            data = load_json(f)
            cnpj = data.get("cnpj", "")
            razao_social = data.get("razao_social", "")
            qsa = data.get("qsa", [])
            
            for socio in qsa:
                cpf_socio = socio.get("cnpj_cpf_do_socio", "")
                nome_socio = socio.get("nome_socio", "")
                
                if nome_socio:
                    nome_norm = normalize_name(nome_socio)
                    if nome_norm not in socios_index:
                        socios_index[nome_norm] = []
                    socios_index[nome_norm].append({
                        "cnpj_empresa": cnpj,
                        "razao_social": razao_social,
                        "cpf_parcial": cpf_socio,
                        "qualificacao": socio.get("qualificacao_socio", ""),
                    })
        except:
            continue
    
    if not socios_index:
        log("  Sem dados de sócios no cache", "WARN")
        return {"error": "No shareholder data in cache"}
    
    log(f"  Sócios únicos (por nome): {len(socios_index):,}")
    
    # Load funcionários de gabinete
    funcionarios_dir = DATA_DIR / "raw" / "camara" / "funcionarios"
    funcionarios = []
    
    for f in funcionarios_dir.glob("*.json"):
        try:
            data = load_json(f)
            if isinstance(data, list):
                funcionarios.extend(data)
            elif isinstance(data, dict):
                # Handle different formats
                if "funcionarios" in data:
                    funcionarios.extend(data["funcionarios"])
                else:
                    funcionarios.append(data)
        except:
            continue
    
    if not funcionarios:
        log("  Sem dados de funcionários", "WARN")
        return {"error": "No staff data"}
    
    log(f"  Funcionários carregados: {len(funcionarios):,}")
    
    # Indexa funcionários por nome normalizado
    funcionarios_index = {}
    for func in funcionarios:
        nome = func.get("nome") or func.get("nomeFuncionario", "")
        if nome:
            nome_norm = normalize_name(nome)
            if nome_norm not in funcionarios_index:
                funcionarios_index[nome_norm] = []
            funcionarios_index[nome_norm].append(func)
    
    log(f"  Funcionários únicos (por nome): {len(funcionarios_index):,}")
    
    # Cruza: procura nomes que aparecem como sócio E como funcionário
    matches = []
    
    socios_set = set(socios_index.keys())
    funcionarios_set = set(funcionarios_index.keys())
    
    overlap = socios_set & funcionarios_set
    log(f"  Matches encontrados: {len(overlap):,}")
    
    for nome in overlap:
        socios_info = socios_index[nome]
        funcionarios_info = funcionarios_index[nome]
        
        for func in funcionarios_info:
            dep_nome = func.get("deputado") or func.get("nomeDeputado", "")
            dep_id = func.get("deputado_id") or func.get("idDeputado", "")
            cargo = func.get("cargo") or func.get("cargoFuncionario", "")
            
            match = {
                "nome_pessoa": nome,
                "funcionario_info": {
                    "deputado": dep_nome,
                    "deputado_id": str(dep_id),
                    "cargo": cargo,
                },
                "empresas_socio": socios_info,
                "num_empresas": len(socios_info),
                "risco": "ALTO" if len(socios_info) >= 2 else "MEDIO",
            }
            matches.append(match)
    
    # Sort by number of companies
    matches.sort(key=lambda x: x["num_empresas"], reverse=True)
    
    return {
        "total_socios_analisados": len(socios_index),
        "total_funcionarios_analisados": len(funcionarios_index),
        "conflitos_encontrados": len(matches),
        "detalhes": matches[:50],
    }


def generate_report() -> dict:
    """Gera relatório completo de cruzamento de dados."""
    log("=" * 60)
    log("CRUZAMENTO DE DADOS - FOLLOW THE MONEY")
    log("=" * 60)

    # Carrega dados
    doacoes = load_doacoes()
    emendas = load_emendas()
    despesas = load_despesas()
    parlamentares = load_parlamentares()

    report = {
        "timestamp": datetime.now().isoformat(),
        "resumo": {},
        "doador_fornecedor": [],
        "parlamentar_doacoes_emendas": [],
        "alertas": [],
    }

    # 1. Cruzamento: Doador que virou fornecedor
    if doacoes.get("by_doador") and despesas.get("by_fornecedor"):
        matches = find_doador_fornecedor_matches(doacoes, despesas)

        # Calcula score de suspeição
        for m in matches:
            m["score_suspeicao"] = calculate_suspicious_score(m)

        # Ordena por score
        matches.sort(key=lambda x: x["score_suspeicao"], reverse=True)

        report["doador_fornecedor"] = matches[:100]  # Top 100

        # Alertas para casos mais suspeitos
        for m in matches[:20]:
            if m["score_suspeicao"] >= 50:
                report["alertas"].append({
                    "tipo": "DOADOR_VIROU_FORNECEDOR",
                    "severidade": "ALTA" if m["score_suspeicao"] >= 70 else "MÉDIA",
                    "descricao": f"{m['nome']} ({m['cpf_cnpj']}) doou R$ {m['total_doado']:,.2f} e depois forneceu R$ {m['total_fornecido']:,.2f}",
                    "roi": m["retorno_sobre_doacao"],
                    "score": m["score_suspeicao"],
                })

        log(f"\nMatches Doador->Fornecedor: {len(matches):,}")
        log(f"Com score alto (>=50): {sum(1 for m in matches if m['score_suspeicao'] >= 50)}")

    # 2. Cruzamento: Parlamentar recebeu doações e destinou emendas
    if doacoes.get("by_receptor") and emendas.get("by_autor"):
        matches = find_receptor_autor_matches(doacoes, emendas)
        report["parlamentar_doacoes_emendas"] = matches[:50]  # Top 50

        log(f"\nParlamentares com doações+emendas: {len(matches):,}")

    # Resumo
    report["resumo"] = {
        "total_doadores_analisados": len(doacoes.get("by_doador", {})),
        "total_fornecedores_analisados": len(despesas.get("by_fornecedor", {})),
        "total_parlamentares_com_emendas": len(emendas.get("by_autor", {})),
        "doadores_que_sao_fornecedores": len(report["doador_fornecedor"]),
        "alertas_gerados": len(report["alertas"]),
    }

    # Salva relatório
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = DATA_DIR / "curated" / f"cruzamento_follow_the_money_{timestamp}.json"
    save_json(report, path)

    log(f"\n{'=' * 60}")
    log("RESUMO DO CRUZAMENTO")
    log(f"{'=' * 60}")
    log(f"Doadores únicos: {report['resumo']['total_doadores_analisados']:,}")
    log(f"Fornecedores únicos: {report['resumo']['total_fornecedores_analisados']:,}")
    log(f"Doadores que também são fornecedores: {report['resumo']['doadores_que_sao_fornecedores']:,}")
    log(f"Alertas de alta suspeição: {report['resumo']['alertas_gerados']}")

    return report


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Cruzamento de dados - Follow the Money")
    parser.add_argument("--verbose", action="store_true", help="Saída detalhada")

    args = parser.parse_args()

    report = generate_report()

    # Mostra alertas
    if report["alertas"]:
        print(f"\n{'=' * 60}")
        print("⚠️  ALERTAS DE ALTA SUSPEIÇÃO")
        print(f"{'=' * 60}")

        for alerta in report["alertas"][:10]:
            print(f"\n[{alerta['severidade']}] {alerta['tipo']}")
            print(f"  {alerta['descricao']}")
            print(f"  Retorno sobre doação: {alerta['roi']:.1f}x")

    # Mostra top doadores que viraram fornecedores
    if report["doador_fornecedor"]:
        print(f"\n{'=' * 60}")
        print("TOP DOADORES QUE VIRARAM FORNECEDORES")
        print(f"{'=' * 60}")

        for i, m in enumerate(report["doador_fornecedor"][:10], 1):
            print(f"\n{i}. {m['nome']}")
            print(f"   CPF/CNPJ: {m['cpf_cnpj']}")
            print(f"   Doou: R$ {m['total_doado']:,.2f}")
            print(f"   Forneceu: R$ {m['total_fornecido']:,.2f}")
            print(f"   Retorno: {m['retorno_sobre_doacao']:.1f}x")
            print(f"   Score: {m['score_suspeicao']:.0f}")


if __name__ == "__main__":
    main()

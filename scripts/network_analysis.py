#!/usr/bin/env python3
"""
Análise de Rede Avançada - Detecção de Conexões Ocultas.

Vai além do óbvio (mesmo CPF/CNPJ) para encontrar:

1. LARANJAS (STRAW MEN):
   - Pessoas físicas que recebem muito de poucos parlamentares
   - Pessoas que doam para campanhas e depois são contratadas
   - CPFs que aparecem em múltiplas empresas fornecedoras

2. PARENTES E FAMÍLIA:
   - Mesmo sobrenome + mesma localidade
   - Endereços coincidentes
   - Padrões de transação similares

3. EMPRESAS DE FACHADA:
   - Mesmo endereço, diferentes CNPJs
   - CNPJs com raiz comum (mesmo grupo empresarial)
   - Empresas criadas recentemente antes de receber contratos
   - Empresas com poucos funcionários mas contratos milionários

4. CLUSTERS SUSPEITOS:
   - Grupos de fornecedores que sempre aparecem juntos
   - Fornecedores que só atendem um parlamentar
   - Fornecedores com nomes muito similares

5. PADRÕES TEMPORAIS:
   - Doação seguida de contrato em curto período
   - Emendas destinadas logo após eleição
   - Pagamentos concentrados em datas específicas
"""

import json
import re
import unicodedata
from collections import defaultdict
from datetime import datetime, timedelta
from difflib import SequenceMatcher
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


# =============================================================================
# NORMALIZAÇÃO E UTILIDADES
# =============================================================================

def normalize_text(text: str) -> str:
    """Remove acentos e normaliza para comparação."""
    if not text:
        return ""
    text = unicodedata.normalize('NFKD', str(text))
    text = text.encode('ASCII', 'ignore').decode('ASCII')
    return text.upper().strip()


def normalize_cnpj_cpf(doc: str) -> str:
    """Normaliza CNPJ/CPF removendo pontuação."""
    if not doc:
        return ""
    return re.sub(r'\D', '', str(doc))


def get_cnpj_root(cnpj: str) -> str:
    """Extrai raiz do CNPJ (8 primeiros dígitos - identifica o grupo empresarial)."""
    cnpj = normalize_cnpj_cpf(cnpj)
    if len(cnpj) >= 8:
        return cnpj[:8]
    return ""


def extract_surname(name: str) -> str:
    """Extrai o último sobrenome de um nome."""
    name = normalize_text(name)
    parts = name.split()
    if len(parts) >= 2:
        return parts[-1]
    return name


def extract_all_surnames(name: str) -> set:
    """Extrai todos os sobrenomes (exceto primeiro nome) de um nome."""
    name = normalize_text(name)
    parts = name.split()
    if len(parts) >= 2:
        # Ignora preposições comuns
        ignore = {'DE', 'DA', 'DO', 'DOS', 'DAS', 'E'}
        return set(p for p in parts[1:] if p not in ignore and len(p) > 2)
    return set()


def similar_names(name1: str, name2: str, threshold: float = 0.8) -> bool:
    """Verifica se dois nomes são similares usando fuzzy matching."""
    n1 = normalize_text(name1)
    n2 = normalize_text(name2)
    return SequenceMatcher(None, n1, n2).ratio() >= threshold


def extract_address_key(address: str) -> str:
    """Extrai uma chave normalizada do endereço para agrupamento."""
    if not address:
        return ""
    # Normaliza e remove números de porta
    addr = normalize_text(address)
    # Remove CEP
    addr = re.sub(r'\d{5}-?\d{3}', '', addr)
    # Remove números
    addr = re.sub(r'\d+', '', addr)
    # Remove palavras comuns
    for word in ['RUA', 'AVENIDA', 'AV', 'PRACA', 'ALAMEDA', 'AL', 'TRAVESSA',
                 'TV', 'RODOVIA', 'BR', 'KM', 'SALA', 'LOJA', 'ANDAR', 'BLOCO',
                 'CONJUNTO', 'CJ', 'EDIFICIO', 'ED']:
        addr = addr.replace(word, '')
    return ' '.join(addr.split())[:50]  # Primeiros 50 chars


# =============================================================================
# CARREGAMENTO DE DADOS
# =============================================================================

def load_all_data() -> dict:
    """Carrega todos os dados relevantes."""
    log("Carregando todos os dados...")

    data = {
        "doacoes": [],
        "emendas": [],
        "despesas": [],
        "parlamentares": [],
    }

    # Doações TSE
    doacoes_dir = DATA_DIR / "raw" / "tse" / "doacoes"
    if doacoes_dir.exists():
        for f in doacoes_dir.glob("*.json"):
            data["doacoes"].extend(load_json(f))
    log(f"  Doações: {len(data['doacoes']):,}")

    # Emendas
    for dir_path in [
        DATA_DIR / "processed" / "emendas",
        DATA_DIR / "raw" / "transparencia" / "emendas"
    ]:
        if dir_path.exists():
            for f in dir_path.glob("*.json"):
                data["emendas"].extend(load_json(f))
            break
    log(f"  Emendas: {len(data['emendas']):,}")

    # Despesas
    for dir_path in [
        DATA_DIR / "processed" / "despesas",
        DATA_DIR / "raw" / "camara" / "despesas"
    ]:
        if dir_path.exists():
            for f in dir_path.glob("*.json"):
                data["despesas"].extend(load_json(f))
            break
    log(f"  Despesas: {len(data['despesas']):,}")

    # Parlamentares
    for dir_path in [
        DATA_DIR / "processed" / "parlamentares",
        DATA_DIR / "raw" / "camara" / "deputados"
    ]:
        if dir_path.exists():
            for f in dir_path.glob("*.json"):
                data["parlamentares"].extend(load_json(f))
            break
    log(f"  Parlamentares: {len(data['parlamentares']):,}")

    return data


# =============================================================================
# DETECÇÃO DE GRUPOS EMPRESARIAIS (CNPJ RAIZ)
# =============================================================================

def detect_corporate_groups(data: dict) -> dict:
    """
    Agrupa empresas pelo mesmo CNPJ raiz (primeiros 8 dígitos).
    Empresas do mesmo grupo podem ser usadas para disfarçar concentração.
    """
    log("\nDetectando grupos empresariais...")

    groups = defaultdict(lambda: {
        "empresas": [],
        "total_recebido": 0,
        "total_doado": 0,
        "parlamentares_atendidos": set(),
        "parlamentares_doaram": set(),
    })

    # Analisa fornecedores (despesas)
    for d in data["despesas"]:
        cnpj = normalize_cnpj_cpf(d.get("cnpjCpfFornecedor") or d.get("fornecedor_cnpj_cpf", ""))
        if len(cnpj) == 14:  # CNPJ
            root = get_cnpj_root(cnpj)
            valor = d.get("valorLiquido") or d.get("valorDocumento") or d.get("valor", 0)
            nome = d.get("nomeFornecedor") or d.get("fornecedor_nome", "")
            dep_id = str(d.get("deputadoId") or d.get("deputado_id", ""))

            if cnpj not in [e["cnpj"] for e in groups[root]["empresas"]]:
                groups[root]["empresas"].append({"cnpj": cnpj, "nome": nome})

            groups[root]["total_recebido"] += valor
            groups[root]["parlamentares_atendidos"].add(dep_id)

    # Analisa doadores (TSE)
    for d in data["doacoes"]:
        cnpj = normalize_cnpj_cpf(d.get("doador_cpf_cnpj", ""))
        if len(cnpj) == 14:  # CNPJ
            root = get_cnpj_root(cnpj)
            valor = d.get("valor", 0)
            nome = d.get("doador_nome", "")
            receptor = normalize_text(d.get("receptor_nome", ""))

            if cnpj not in [e["cnpj"] for e in groups[root]["empresas"]]:
                groups[root]["empresas"].append({"cnpj": cnpj, "nome": nome})

            groups[root]["total_doado"] += valor
            groups[root]["parlamentares_doaram"].add(receptor)

    # Filtra grupos com múltiplas empresas
    suspicious_groups = []
    for root, info in groups.items():
        if len(info["empresas"]) > 1:
            suspicious_groups.append({
                "cnpj_raiz": root,
                "num_empresas": len(info["empresas"]),
                "empresas": info["empresas"][:10],
                "total_recebido": info["total_recebido"],
                "total_doado": info["total_doado"],
                "num_parlamentares_atendidos": len(info["parlamentares_atendidos"]),
                "num_parlamentares_doaram": len(info["parlamentares_doaram"]),
            })

    suspicious_groups.sort(key=lambda x: x["total_recebido"], reverse=True)

    log(f"  Grupos empresariais com múltiplos CNPJs: {len(suspicious_groups):,}")

    return {
        "total_grupos_multi_cnpj": len(suspicious_groups),
        "top_grupos": suspicious_groups[:50],
    }


# =============================================================================
# DETECÇÃO DE SOBRENOMES COINCIDENTES (POSSÍVEIS PARENTES)
# =============================================================================

def detect_family_connections(data: dict) -> dict:
    """
    Detecta possíveis conexões familiares entre:
    - Parlamentares e fornecedores
    - Parlamentares e doadores
    - Fornecedores e doadores
    """
    log("\nDetectando conexões familiares...")

    # Extrai sobrenomes dos parlamentares
    parlamentar_surnames = {}
    for p in data["parlamentares"]:
        nome = p.get("nome") or p.get("nome_civil", "")
        pid = str(p.get("id", ""))
        surnames = extract_all_surnames(nome)
        if surnames and pid:
            parlamentar_surnames[pid] = {
                "nome": nome,
                "sobrenomes": surnames,
                "partido": p.get("partido") or p.get("siglaPartido", ""),
                "uf": p.get("uf") or p.get("siglaUf", ""),
            }

    # Extrai sobrenomes dos fornecedores (PF)
    fornecedor_surnames = defaultdict(lambda: {
        "sobrenomes": set(),
        "nomes": set(),
        "total_recebido": 0,
        "deputados_fornecidos": set(),
    })

    for d in data["despesas"]:
        cpf = normalize_cnpj_cpf(d.get("cnpjCpfFornecedor") or d.get("fornecedor_cnpj_cpf", ""))
        if len(cpf) == 11:  # CPF (pessoa física)
            nome = d.get("nomeFornecedor") or d.get("fornecedor_nome", "")
            valor = d.get("valorLiquido") or d.get("valorDocumento") or d.get("valor", 0)
            dep_id = str(d.get("deputadoId") or d.get("deputado_id", ""))

            surnames = extract_all_surnames(nome)
            fornecedor_surnames[cpf]["sobrenomes"].update(surnames)
            fornecedor_surnames[cpf]["nomes"].add(nome)
            fornecedor_surnames[cpf]["total_recebido"] += valor
            fornecedor_surnames[cpf]["deputados_fornecidos"].add(dep_id)

    # Extrai sobrenomes dos doadores (PF)
    doador_surnames = defaultdict(lambda: {
        "sobrenomes": set(),
        "nomes": set(),
        "total_doado": 0,
        "receptores": set(),
    })

    for d in data["doacoes"]:
        cpf = normalize_cnpj_cpf(d.get("doador_cpf_cnpj", ""))
        if len(cpf) == 11:
            nome = d.get("doador_nome", "")
            valor = d.get("valor", 0)
            receptor = normalize_text(d.get("receptor_nome", ""))

            surnames = extract_all_surnames(nome)
            doador_surnames[cpf]["sobrenomes"].update(surnames)
            doador_surnames[cpf]["nomes"].add(nome)
            doador_surnames[cpf]["total_doado"] += valor
            doador_surnames[cpf]["receptores"].add(receptor)

    # Detecta fornecedores com mesmo sobrenome de parlamentares
    parlamentar_fornecedor_family = []
    for dep_id, parl_info in parlamentar_surnames.items():
        parl_surnames = parl_info["sobrenomes"]

        for cpf, forn_info in fornecedor_surnames.items():
            # Verifica se forneceu para este parlamentar
            if dep_id in forn_info["deputados_fornecidos"]:
                # Verifica sobrenomes em comum
                common_surnames = parl_surnames & forn_info["sobrenomes"]
                if common_surnames:
                    parlamentar_fornecedor_family.append({
                        "parlamentar_id": dep_id,
                        "parlamentar_nome": parl_info["nome"],
                        "parlamentar_partido": parl_info["partido"],
                        "fornecedor_cpf": cpf,
                        "fornecedor_nome": list(forn_info["nomes"])[0] if forn_info["nomes"] else "",
                        "sobrenomes_comum": list(common_surnames),
                        "valor_recebido": forn_info["total_recebido"],
                    })

    parlamentar_fornecedor_family.sort(key=lambda x: x["valor_recebido"], reverse=True)

    # Detecta doadores com mesmo sobrenome que viraram fornecedores
    doador_fornecedor_family = []
    for cpf_doador, doador_info in doador_surnames.items():
        doador_surnames_set = doador_info["sobrenomes"]

        for cpf_forn, forn_info in fornecedor_surnames.items():
            if cpf_doador == cpf_forn:
                continue  # Mesma pessoa, já tratado em outro lugar

            common_surnames = doador_surnames_set & forn_info["sobrenomes"]
            if common_surnames and len(common_surnames) >= 1:
                # Verifica se há overlap nos parlamentares
                receptores_doacao = doador_info["receptores"]

                doador_fornecedor_family.append({
                    "doador_cpf": cpf_doador,
                    "doador_nome": list(doador_info["nomes"])[0] if doador_info["nomes"] else "",
                    "fornecedor_cpf": cpf_forn,
                    "fornecedor_nome": list(forn_info["nomes"])[0] if forn_info["nomes"] else "",
                    "sobrenomes_comum": list(common_surnames),
                    "valor_doado": doador_info["total_doado"],
                    "valor_fornecido": forn_info["total_recebido"],
                })

    doador_fornecedor_family.sort(key=lambda x: x["valor_fornecido"], reverse=True)

    log(f"  Possíveis parentes parlamentar-fornecedor: {len(parlamentar_fornecedor_family):,}")
    log(f"  Possíveis parentes doador-fornecedor: {len(doador_fornecedor_family):,}")

    return {
        "parlamentar_fornecedor": parlamentar_fornecedor_family[:100],
        "doador_fornecedor": doador_fornecedor_family[:100],
    }


# =============================================================================
# DETECÇÃO DE FORNECEDORES EXCLUSIVOS (POSSÍVEIS LARANJAS)
# =============================================================================

def detect_exclusive_suppliers(data: dict) -> dict:
    """
    Detecta fornecedores que atendem exclusivamente a um único parlamentar.
    Padrão típico de laranjas.
    """
    log("\nDetectando fornecedores exclusivos (possíveis laranjas)...")

    fornecedor_stats = defaultdict(lambda: {
        "nome": "",
        "tipo": "",  # PF ou PJ
        "total_recebido": 0,
        "transacoes": 0,
        "parlamentares": set(),
    })

    for d in data["despesas"]:
        cpf_cnpj = normalize_cnpj_cpf(d.get("cnpjCpfFornecedor") or d.get("fornecedor_cnpj_cpf", ""))
        if not cpf_cnpj:
            continue

        nome = d.get("nomeFornecedor") or d.get("fornecedor_nome", "")
        valor = d.get("valorLiquido") or d.get("valorDocumento") or d.get("valor", 0)
        dep_id = str(d.get("deputadoId") or d.get("deputado_id", ""))

        fornecedor_stats[cpf_cnpj]["nome"] = nome
        fornecedor_stats[cpf_cnpj]["tipo"] = "PF" if len(cpf_cnpj) == 11 else "PJ"
        fornecedor_stats[cpf_cnpj]["total_recebido"] += valor
        fornecedor_stats[cpf_cnpj]["transacoes"] += 1
        fornecedor_stats[cpf_cnpj]["parlamentares"].add(dep_id)

    # Filtra fornecedores exclusivos (só atendem 1 parlamentar)
    exclusivos = []
    for cpf_cnpj, info in fornecedor_stats.items():
        if len(info["parlamentares"]) == 1 and info["total_recebido"] >= 10000:
            exclusivos.append({
                "cpf_cnpj": cpf_cnpj,
                "nome": info["nome"],
                "tipo": info["tipo"],
                "total_recebido": info["total_recebido"],
                "transacoes": info["transacoes"],
                "parlamentar_unico": list(info["parlamentares"])[0],
                "media_por_transacao": info["total_recebido"] / info["transacoes"] if info["transacoes"] > 0 else 0,
            })

    exclusivos.sort(key=lambda x: x["total_recebido"], reverse=True)

    # Pessoas físicas exclusivas são mais suspeitas
    pf_exclusivos = [e for e in exclusivos if e["tipo"] == "PF"]

    log(f"  Fornecedores exclusivos (>R$10k): {len(exclusivos):,}")
    log(f"  PFs exclusivos (>R$10k): {len(pf_exclusivos):,}")

    return {
        "total_exclusivos": len(exclusivos),
        "total_pf_exclusivos": len(pf_exclusivos),
        "top_pf_exclusivos": pf_exclusivos[:50],
        "top_pj_exclusivos": [e for e in exclusivos if e["tipo"] == "PJ"][:50],
    }


# =============================================================================
# DETECÇÃO DE NOMES SIMILARES (FUZZY MATCHING)
# =============================================================================

def detect_similar_names(data: dict) -> dict:
    """
    Detecta entidades com nomes muito similares que podem ser a mesma pessoa/empresa.
    """
    log("\nDetectando nomes similares...")

    # Coleta fornecedores únicos
    fornecedores = {}
    for d in data["despesas"]:
        cpf_cnpj = normalize_cnpj_cpf(d.get("cnpjCpfFornecedor") or d.get("fornecedor_cnpj_cpf", ""))
        nome = d.get("nomeFornecedor") or d.get("fornecedor_nome", "")
        if cpf_cnpj and nome:
            if cpf_cnpj not in fornecedores:
                fornecedores[cpf_cnpj] = normalize_text(nome)

    # Agrupa por nome similar (isto é O(n²), então limitamos)
    fornecedor_list = list(fornecedores.items())[:2000]  # Limita para performance

    name_clusters = []
    processed = set()

    for i, (cpf1, nome1) in enumerate(fornecedor_list):
        if cpf1 in processed:
            continue

        cluster = [{"cpf_cnpj": cpf1, "nome": nome1}]
        processed.add(cpf1)

        for j, (cpf2, nome2) in enumerate(fornecedor_list[i+1:], i+1):
            if cpf2 in processed:
                continue

            # Verifica similaridade (threshold 0.85)
            if similar_names(nome1, nome2, 0.85):
                cluster.append({"cpf_cnpj": cpf2, "nome": nome2})
                processed.add(cpf2)

        if len(cluster) > 1:
            name_clusters.append({
                "nome_base": nome1,
                "variantes": cluster,
                "num_variantes": len(cluster),
            })

    name_clusters.sort(key=lambda x: x["num_variantes"], reverse=True)

    log(f"  Clusters de nomes similares encontrados: {len(name_clusters):,}")

    return {
        "clusters": name_clusters[:50],
    }


# =============================================================================
# DETECÇÃO DE PADRÕES TEMPORAIS
# =============================================================================

def detect_temporal_patterns(data: dict) -> dict:
    """
    Detecta padrões temporais suspeitos:
    - Doação seguida de contrato em curto período
    - Concentração de pagamentos em datas específicas
    """
    log("\nDetectando padrões temporais...")

    # Indexa doações por CPF/CNPJ com data
    doacoes_por_cpf = defaultdict(list)
    for d in data["doacoes"]:
        cpf_cnpj = normalize_cnpj_cpf(d.get("doador_cpf_cnpj", ""))
        data_str = d.get("data", "")
        valor = d.get("valor", 0)
        receptor = normalize_text(d.get("receptor_nome", ""))
        ano = d.get("ano_eleicao", 0)

        if cpf_cnpj and data_str:
            try:
                # Tenta parsear data
                for fmt in ["%d/%m/%Y", "%Y-%m-%d"]:
                    try:
                        dt = datetime.strptime(data_str, fmt)
                        break
                    except:
                        dt = datetime(ano, 10, 1) if ano else None
            except:
                dt = datetime(ano, 10, 1) if ano else None

            if dt:
                doacoes_por_cpf[cpf_cnpj].append({
                    "data": dt,
                    "valor": valor,
                    "receptor": receptor,
                })

    # Indexa despesas por CPF/CNPJ com data
    despesas_por_cpf = defaultdict(list)
    for d in data["despesas"]:
        cpf_cnpj = normalize_cnpj_cpf(d.get("cnpjCpfFornecedor") or d.get("fornecedor_cnpj_cpf", ""))
        data_str = d.get("dataDocumento", "")
        valor = d.get("valorLiquido") or d.get("valorDocumento") or d.get("valor", 0)
        dep_id = str(d.get("deputadoId") or d.get("deputado_id", ""))

        if cpf_cnpj and data_str:
            try:
                dt = datetime.fromisoformat(data_str.replace("T", " ").split()[0])
            except:
                continue

            despesas_por_cpf[cpf_cnpj].append({
                "data": dt,
                "valor": valor,
                "deputado_id": dep_id,
            })

    # Encontra padrões: doação seguida de contrato
    doacao_contrato = []
    for cpf_cnpj in set(doacoes_por_cpf.keys()) & set(despesas_por_cpf.keys()):
        doacoes = doacoes_por_cpf[cpf_cnpj]
        despesas = despesas_por_cpf[cpf_cnpj]

        for doacao in doacoes:
            for despesa in despesas:
                # Verifica se despesa é depois da doação (até 2 anos)
                diff = (despesa["data"] - doacao["data"]).days
                if 30 <= diff <= 730:  # Entre 1 mês e 2 anos
                    doacao_contrato.append({
                        "cpf_cnpj": cpf_cnpj,
                        "data_doacao": doacao["data"].strftime("%Y-%m-%d"),
                        "valor_doacao": doacao["valor"],
                        "receptor_doacao": doacao["receptor"],
                        "data_despesa": despesa["data"].strftime("%Y-%m-%d"),
                        "valor_despesa": despesa["valor"],
                        "dias_entre": diff,
                        "deputado_id": despesa["deputado_id"],
                    })

    doacao_contrato.sort(key=lambda x: x["valor_despesa"], reverse=True)

    log(f"  Padrões doação->contrato encontrados: {len(doacao_contrato):,}")

    return {
        "doacao_seguida_contrato": doacao_contrato[:100],
    }


# =============================================================================
# RELATÓRIO PRINCIPAL
# =============================================================================

def generate_network_report() -> dict:
    """Gera relatório completo de análise de rede."""
    log("=" * 60)
    log("ANÁLISE DE REDE - CONEXÕES OCULTAS")
    log("=" * 60)

    # Carrega dados
    data = load_all_data()

    report = {
        "timestamp": datetime.now().isoformat(),
        "resumo": {},
    }

    # 1. Grupos empresariais
    report["grupos_empresariais"] = detect_corporate_groups(data)

    # 2. Conexões familiares
    report["conexoes_familiares"] = detect_family_connections(data)

    # 3. Fornecedores exclusivos
    report["fornecedores_exclusivos"] = detect_exclusive_suppliers(data)

    # 4. Nomes similares
    report["nomes_similares"] = detect_similar_names(data)

    # 5. Padrões temporais
    report["padroes_temporais"] = detect_temporal_patterns(data)

    # Resumo
    report["resumo"] = {
        "grupos_empresariais_multi_cnpj": report["grupos_empresariais"]["total_grupos_multi_cnpj"],
        "possiveis_parentes_parl_forn": len(report["conexoes_familiares"]["parlamentar_fornecedor"]),
        "fornecedores_exclusivos_pf": report["fornecedores_exclusivos"]["total_pf_exclusivos"],
        "clusters_nomes_similares": len(report["nomes_similares"]["clusters"]),
        "padroes_doacao_contrato": len(report["padroes_temporais"]["doacao_seguida_contrato"]),
    }

    # Salva
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = DATA_DIR / "curated" / f"analise_rede_conexoes_{timestamp}.json"
    save_json(report, path)

    return report


def main():
    report = generate_network_report()

    print(f"\n{'=' * 60}")
    print("RESUMO DA ANÁLISE DE REDE")
    print(f"{'=' * 60}")

    for key, value in report["resumo"].items():
        print(f"  {key}: {value}")

    # Alertas principais
    print(f"\n{'=' * 60}")
    print("ALERTAS PRINCIPAIS")
    print(f"{'=' * 60}")

    # Fornecedores PF exclusivos
    pf_exclusivos = report.get("fornecedores_exclusivos", {}).get("top_pf_exclusivos", [])
    if pf_exclusivos:
        print(f"\n⚠️  TOP PFs EXCLUSIVOS (possíveis laranjas):")
        for i, f in enumerate(pf_exclusivos[:5], 1):
            print(f"  {i}. {f['nome']}")
            print(f"     CPF: {f['cpf_cnpj']}")
            print(f"     Total recebido: R$ {f['total_recebido']:,.2f}")
            print(f"     Transações: {f['transacoes']}")

    # Possíveis parentes
    parentes = report.get("conexoes_familiares", {}).get("parlamentar_fornecedor", [])
    if parentes:
        print(f"\n⚠️  POSSÍVEIS PARENTES PARLAMENTAR-FORNECEDOR:")
        for i, p in enumerate(parentes[:5], 1):
            print(f"  {i}. {p['parlamentar_nome']} ({p['parlamentar_partido']})")
            print(f"     Fornecedor: {p['fornecedor_nome']}")
            print(f"     Sobrenomes em comum: {', '.join(p['sobrenomes_comum'])}")
            print(f"     Valor: R$ {p['valor_recebido']:,.2f}")


if __name__ == "__main__":
    main()

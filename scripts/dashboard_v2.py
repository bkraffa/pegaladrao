#!/usr/bin/env python3
"""
Dashboard v3 - Com Explicabilidade Máxima e Visualizações.

Melhorias v3:
- Gráficos de comparação parlamentar vs média da Câmara
- Gauge de risco visual
- Histograma de distribuição de risco
- Seções dedicadas para doações e emendas
- Análise geográfica apenas para passagens aéreas
- Cards visuais de nepotismo
"""

import json
import re
import unicodedata
from collections import defaultdict
from datetime import datetime
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse, parse_qs

SCRIPT_DIR = Path(__file__).parent
PROJECT_DIR = SCRIPT_DIR.parent
DATA_DIR = PROJECT_DIR / "data"

CACHE = {}

# Distâncias UF -> Brasília
DISTANCIA_BRASILIA = {
    "AC": 3123, "AL": 2078, "AM": 3490, "AP": 2030, "BA": 1446, "CE": 2378,
    "DF": 0, "ES": 1238, "GO": 209, "MA": 2157, "MG": 716, "MS": 1134,
    "MT": 1133, "PA": 2120, "PB": 2245, "PE": 2220, "PI": 1789, "PR": 1366,
    "RJ": 1148, "RN": 2422, "RO": 2589, "RR": 4275, "RS": 2027, "SC": 1673,
    "SE": 1855, "SP": 1015, "TO": 973,
}

# Tipos de despesa sensíveis à distância geográfica
TIPOS_SENSIVEIS_DISTANCIA = [
    "PASSAGEM AÉREA - SIGEPA",
    "PASSAGEM AÉREA - RPA",
    "PASSAGEM AÉREA - REEMBOLSO",
    "LOCAÇÃO OU FRETAMENTO DE AERONAVES",
    "HOSPEDAGEM ,EXCETO DO PARLAMENTAR NO DISTRITO FEDERAL.",
]


def log(message: str):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{timestamp}] {message}")


def normalize_text(text: str) -> str:
    if not text:
        return ""
    text = unicodedata.normalize('NFKD', str(text))
    text = text.encode('ASCII', 'ignore').decode('ASCII')
    return text.upper().strip()


def safe_float(val):
    if val is None:
        return 0.0
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, str):
        try:
            cleaned = val.replace(".", "").replace(",", ".").replace(" ", "")
            return float(cleaned)
        except:
            return 0.0
    return 0.0


def load_all_json(dir_path: Path) -> list:
    data = []
    if dir_path.exists():
        for f in dir_path.glob("*.json"):
            try:
                loaded = json.load(open(f))
                if isinstance(loaded, list):
                    data.extend(loaded)
                elif isinstance(loaded, dict):
                    data.append(loaded)
            except:
                pass
    return data


def load_most_recent_json(dir_path: Path, pattern: str = "*.json") -> dict:
    if not dir_path.exists():
        return {}
    files = sorted(dir_path.glob(pattern), key=lambda x: x.stat().st_mtime, reverse=True)
    if files:
        try:
            return json.load(open(files[0]))
        except:
            return {}
    return {}


def load_data():
    if CACHE.get("loaded"):
        return

    log("Carregando dados...")

    # Parlamentares (Câmara + Senado)
    CACHE["parlamentares"] = load_all_json(DATA_DIR / "raw" / "camara" / "deputados")
    CACHE["parlamentares"].extend(load_all_json(DATA_DIR / "raw" / "senado" / "senadores"))

    CACHE["parlamentares_by_id"] = {}
    CACHE["parlamentares_by_nome"] = {}
    for p in CACHE["parlamentares"]:
        pid = str(p.get("id", ""))
        nome = normalize_text(p.get("nome", ""))
        if pid:
            CACHE["parlamentares_by_id"][pid] = p
        if nome:
            CACHE["parlamentares_by_nome"][nome] = p

    # Despesas
    CACHE["despesas"] = load_all_json(DATA_DIR / "raw" / "camara" / "despesas")
    CACHE["despesas"].extend(load_all_json(DATA_DIR / "raw" / "senado" / "ceaps"))

    # Index despesas por parlamentar
    CACHE["despesas_by_parlamentar"] = defaultdict(list)
    for d in CACHE["despesas"]:
        dep_id = str(d.get("deputadoId", d.get("senadorId", "")))
        if dep_id:
            CACHE["despesas_by_parlamentar"][dep_id].append(d)

    # Emendas
    CACHE["emendas"] = load_all_json(DATA_DIR / "raw" / "transparencia" / "emendas")

    # Index emendas por autor
    CACHE["emendas_by_autor"] = defaultdict(list)
    for e in CACHE["emendas"]:
        autor = normalize_text(e.get("nomeAutor", e.get("autor", "")))
        if autor:
            CACHE["emendas_by_autor"][autor].append(e)

    # Doações TSE
    CACHE["doacoes"] = load_all_json(DATA_DIR / "raw" / "tse" / "doacoes")

    # Index doações por receptor
    CACHE["doacoes_by_receptor"] = defaultdict(list)
    for d in CACHE["doacoes"]:
        receptor = normalize_text(d.get("receptor_nome", ""))
        if receptor:
            CACHE["doacoes_by_receptor"][receptor].append(d)

    # Funcionários
    CACHE["funcionarios"] = load_all_json(DATA_DIR / "raw" / "camara" / "funcionarios")
    CACHE["funcionarios"].extend(load_all_json(DATA_DIR / "raw" / "senado" / "funcionarios"))

    # Análises
    CACHE["analise_precos"] = load_most_recent_json(DATA_DIR / "curated", "analise_precos_*.json")
    CACHE["analise_rede"] = load_most_recent_json(DATA_DIR / "curated", "analise_rede_*.json")
    CACHE["analise_geografica"] = load_most_recent_json(DATA_DIR / "curated", "analise_geografica_*.json")
    CACHE["analise_funcionarios"] = load_most_recent_json(DATA_DIR / "curated", "analise_funcionarios_*.json")

    # Index fornecedores
    CACHE["fornecedores"] = {}
    for d in CACHE["despesas"]:
        cnpj = d.get("cnpjCpfFornecedor", "")
        nome = d.get("nomeFornecedor", "")
        if cnpj:
            if cnpj not in CACHE["fornecedores"]:
                CACHE["fornecedores"][cnpj] = {"cnpj": cnpj, "nome": nome, "tipo": "PF" if len(cnpj) == 11 else "PJ"}

    # Calcula médias por tipo de despesa
    CACHE["medias_por_tipo"] = calcular_medias_por_tipo()

    CACHE["loaded"] = True
    log(f"Dados: {len(CACHE['parlamentares'])} parlamentares, {len(CACHE['despesas'])} despesas, {len(CACHE['funcionarios'])} funcionários")


def calcular_medias_por_tipo() -> dict:
    """Calcula médias de despesa por tipo para comparação."""
    totais_por_tipo = defaultdict(lambda: {"soma": 0, "count": 0, "deputados": set()})

    for d in CACHE["despesas"]:
        tipo = d.get("tipoDespesa", d.get("tipo", "OUTROS"))
        valor = safe_float(d.get("valorLiquido") or d.get("valorDocumento"))
        dep_id = str(d.get("deputadoId", d.get("senadorId", "")))

        if valor > 0 and dep_id:
            totais_por_tipo[tipo]["soma"] += valor
            totais_por_tipo[tipo]["count"] += 1
            totais_por_tipo[tipo]["deputados"].add(dep_id)

    medias = {}
    for tipo, dados in totais_por_tipo.items():
        num_deputados = len(dados["deputados"])
        if num_deputados > 0:
            medias[tipo] = {
                "media_total": dados["soma"] / num_deputados,
                "media_transacao": dados["soma"] / dados["count"] if dados["count"] > 0 else 0,
                "num_deputados": num_deputados,
                "num_transacoes": dados["count"],
            }
    return medias


def get_comparacao_parlamentar(dep_id: str) -> list:
    """Retorna dados de comparação do parlamentar vs média da Câmara."""
    load_data()

    despesas = CACHE["despesas_by_parlamentar"].get(dep_id, [])
    if not despesas:
        return []

    # Agrupa despesas do parlamentar por tipo
    gastos_por_tipo = defaultdict(lambda: {"soma": 0, "count": 0})
    for d in despesas:
        tipo = d.get("tipoDespesa", d.get("tipo", "OUTROS"))
        valor = safe_float(d.get("valorLiquido") or d.get("valorDocumento"))
        if valor > 0:
            gastos_por_tipo[tipo]["soma"] += valor
            gastos_por_tipo[tipo]["count"] += 1

    comparacoes = []
    for tipo, dados in gastos_por_tipo.items():
        media_camara = CACHE["medias_por_tipo"].get(tipo, {}).get("media_total", 0)
        valor_parlamentar = dados["soma"]

        if media_camara > 0:
            percentual_acima = ((valor_parlamentar - media_camara) / media_camara) * 100
            usar_media_regional = tipo in TIPOS_SENSIVEIS_DISTANCIA

            comparacoes.append({
                "tipo": tipo,
                "valor_parlamentar": valor_parlamentar,
                "media_camara": media_camara,
                "percentual_acima": round(percentual_acima, 1),
                "num_transacoes": dados["count"],
                "usar_media_regional": usar_media_regional,
            })

    # Ordena por percentual acima da média (maiores desvios primeiro)
    comparacoes.sort(key=lambda x: x["percentual_acima"], reverse=True)
    return comparacoes[:10]


def get_doacoes_parlamentar(dep_id: str) -> dict:
    """Retorna doações de campanha do parlamentar."""
    load_data()

    parl = CACHE["parlamentares_by_id"].get(dep_id, {})
    if not parl:
        return {"total": 0, "num_doadores": 0, "doadores": []}

    nome_norm = normalize_text(parl.get("nome", ""))
    doacoes = CACHE["doacoes_by_receptor"].get(nome_norm, [])

    # Agrupa por doador
    doadores_map = defaultdict(lambda: {"nome": "", "valor": 0, "count": 0, "tipo": "PF"})
    for d in doacoes:
        cpf_cnpj = d.get("doador_cpf_cnpj", "")
        if cpf_cnpj:
            doadores_map[cpf_cnpj]["nome"] = d.get("doador_nome", "")
            doadores_map[cpf_cnpj]["valor"] += safe_float(d.get("valor"))
            doadores_map[cpf_cnpj]["count"] += 1
            doadores_map[cpf_cnpj]["tipo"] = d.get("doador_tipo", "PF")

    # Verifica se doadores são também fornecedores
    despesas = CACHE["despesas_by_parlamentar"].get(dep_id, [])
    fornecedores_cpfs = set(d.get("cnpjCpfFornecedor", "") for d in despesas)
    valor_por_fornecedor = defaultdict(float)
    for d in despesas:
        cnpj = d.get("cnpjCpfFornecedor", "")
        if cnpj:
            valor_por_fornecedor[cnpj] += safe_float(d.get("valorLiquido") or d.get("valorDocumento"))

    doadores_list = []
    for cpf_cnpj, dados in doadores_map.items():
        eh_fornecedor = cpf_cnpj in fornecedores_cpfs
        doadores_list.append({
            "cpf_cnpj": cpf_cnpj,
            "nome": dados["nome"],
            "valor": dados["valor"],
            "tipo": dados["tipo"],
            "eh_fornecedor": eh_fornecedor,
            "valor_como_fornecedor": valor_por_fornecedor.get(cpf_cnpj, 0) if eh_fornecedor else 0,
        })

    doadores_list.sort(key=lambda x: x["valor"], reverse=True)

    return {
        "total": sum(d["valor"] for d in doadores_list),
        "num_doadores": len(doadores_list),
        "doadores": doadores_list[:15],
    }


def get_emendas_parlamentar(dep_id: str) -> dict:
    """Retorna emendas parlamentares do parlamentar."""
    load_data()

    parl = CACHE["parlamentares_by_id"].get(dep_id, {})
    if not parl:
        return {"total_empenhado": 0, "total_pago": 0, "num_emendas": 0, "emendas": []}

    nome_norm = normalize_text(parl.get("nome", ""))
    emendas = CACHE["emendas_by_autor"].get(nome_norm, [])

    emendas_list = []
    for e in emendas:
        emendas_list.append({
            "codigo": e.get("codigoEmenda", ""),
            "tipo": e.get("tipoEmenda", ""),
            "funcao": e.get("funcao", ""),
            "localidade": e.get("localidadeDoGasto", ""),
            "valor_empenhado": safe_float(e.get("valorEmpenhado")),
            "valor_pago": safe_float(e.get("valorPago")),
            "ano": e.get("ano", ""),
        })

    emendas_list.sort(key=lambda x: x["valor_empenhado"], reverse=True)

    return {
        "total_empenhado": sum(e["valor_empenhado"] for e in emendas_list),
        "total_pago": sum(e["valor_pago"] for e in emendas_list),
        "num_emendas": len(emendas_list),
        "emendas": emendas_list[:20],
    }


def get_distribuicao_risco() -> dict:
    """Retorna histograma de distribuição de risco."""
    load_data()

    precos = CACHE.get("analise_precos", {})
    suspeitos = precos.get("padrao_deputado", {}).get("top_suspeitos", [])

    buckets = {
        "0-20": {"count": 0, "nivel": "low"},
        "21-40": {"count": 0, "nivel": "low"},
        "41-60": {"count": 0, "nivel": "medium"},
        "61-80": {"count": 0, "nivel": "high"},
        "81-100": {"count": 0, "nivel": "critical"},
    }

    for s in suspeitos:
        score = s.get("score_superfaturamento", 0)
        if score <= 20:
            buckets["0-20"]["count"] += 1
        elif score <= 40:
            buckets["21-40"]["count"] += 1
        elif score <= 60:
            buckets["41-60"]["count"] += 1
        elif score <= 80:
            buckets["61-80"]["count"] += 1
        else:
            buckets["81-100"]["count"] += 1

    return {
        "buckets": [
            {"range": k, "count": v["count"], "nivel": v["nivel"]}
            for k, v in buckets.items()
        ],
        "total": len(suspeitos),
    }


def build_parlamentar_analysis(dep_id: str) -> dict:
    """Constrói análise completa com explicações para um parlamentar."""
    load_data()

    parl = CACHE["parlamentares_by_id"].get(dep_id, {})
    if not parl:
        return {"error": "Parlamentar não encontrado"}

    nome = parl.get("nome", "")
    partido = parl.get("siglaPartido", parl.get("partido", ""))
    uf = parl.get("siglaUf", parl.get("uf", ""))

    # Despesas deste parlamentar
    despesas = CACHE["despesas_by_parlamentar"].get(dep_id, [])

    # Funcionários
    funcionarios = [f for f in CACHE["funcionarios"]
                    if str(f.get("deputadoId")) == dep_id or str(f.get("senadorId")) == dep_id]

    # Doações recebidas
    nome_norm = normalize_text(nome)
    doacoes = CACHE["doacoes_by_receptor"].get(nome_norm, [])

    # Emendas
    emendas = CACHE["emendas_by_autor"].get(nome_norm, [])

    # === ANÁLISE DE SUSPEITAS ===
    suspeitas = []
    score_total = 0

    # 1. Análise de preços
    precos = CACHE.get("analise_precos", {})
    suspeitos_precos = precos.get("padrao_deputado", {}).get("top_suspeitos", [])
    analise_preco = next((s for s in suspeitos_precos if s.get("deputado_id") == dep_id), None)

    if analise_preco:
        score = analise_preco.get("score_superfaturamento", 0)
        if score > 30:
            score_total += score
            tipos_problema = analise_preco.get("tipos_suspeitos", [])
            tipos_str = ", ".join([t["tipo"] for t in tipos_problema[:3]])

            # Calcula comparações por tipo para evidências
            comparacoes_tipos = []
            for t in tipos_problema[:5]:
                tipo = t["tipo"]
                media = CACHE["medias_por_tipo"].get(tipo, {}).get("media_total", 0)
                if media > 0:
                    pct_acima = ((t["total"] - media) / media) * 100
                    comparacoes_tipos.append({
                        "tipo": tipo,
                        "valor_parlamentar": t["total"],
                        "media_camara": media,
                        "percentual_acima": round(pct_acima, 1),
                        "transacoes_acima": t["acima_media"],
                        "total_transacoes": t["transacoes"],
                    })

            suspeitas.append({
                "tipo": "SUPERFATURAMENTO",
                "severidade": "ALTA" if score > 60 else "MEDIA",
                "score": score,
                "titulo": "Gastos acima da média de mercado",
                "descricao": f"{analise_preco.get('pct_acima_media', 0):.1f}% das transações estão acima da média. " +
                            f"Valor excedente estimado: R$ {analise_preco.get('valor_excedente_estimado', 0):,.2f}",
                "detalhes": f"Tipos mais problemáticos: {tipos_str}",
                "evidencias": tipos_problema,
                "comparacoes": comparacoes_tipos,
            })

    # 2. Análise geográfica (apenas para tipos sensíveis à distância)
    geo = CACHE.get("analise_geografica", {})
    anomalias_geo = geo.get("anomalias_normalizadas", [])
    anomalias_parl = [a for a in anomalias_geo if a.get("deputado_id") == dep_id]

    # Filtra apenas anomalias em tipos sensíveis à distância
    anomalias_passagens = [a for a in anomalias_parl
                          if any(t in a.get("tipo_despesa", "") for t in ["PASSAGEM", "AERONAVE", "HOSPEDAGEM"])]

    if anomalias_passagens:
        total_excedente_geo = sum(a.get("excedente", 0) for a in anomalias_passagens)
        score_geo = min(30, len(anomalias_passagens) * 10)
        score_total += score_geo

        suspeitas.append({
            "tipo": "GASTO_GEOGRAFICO_ANOMALO",
            "severidade": "MEDIA" if score_geo < 20 else "ALTA",
            "score": score_geo,
            "titulo": "Gastos com deslocamento acima da média regional",
            "descricao": f"Parlamentar de {uf} ({DISTANCIA_BRASILIA.get(uf, 0):,}km de Brasília) " +
                        f"gasta mais que a média de parlamentares da mesma região.",
            "detalhes": f"Excedente em passagens/hospedagem: R$ {total_excedente_geo:,.2f}",
            "evidencias": anomalias_passagens[:5],
        })

    # 3. Análise de funcionários (nepotismo)
    func_analise = CACHE.get("analise_funcionarios", {})
    nepotismo = func_analise.get("nepotismo", [])
    casos_nepotismo = [n for n in nepotismo if n.get("deputado_id") == dep_id]

    if casos_nepotismo:
        casos_alta = [c for c in casos_nepotismo if c.get("confianca", 0) >= 0.7]
        if casos_alta:
            score_nep = min(50, len(casos_alta) * 20)
            score_total += score_nep

            suspeitas.append({
                "tipo": "NEPOTISMO",
                "severidade": "ALTA" if len(casos_alta) >= 2 else "MEDIA",
                "score": score_nep,
                "titulo": "Possíveis familiares contratados",
                "descricao": f"{len(casos_alta)} funcionário(s) com sobrenome coincidente com o parlamentar.",
                "detalhes": "Sobrenomes incomuns aumentam probabilidade de parentesco real.",
                "evidencias": casos_alta,
            })

    # 4. Análise de doadores/fornecedores
    if despesas and doacoes:
        doadores_cpfs = set(d.get("doador_cpf_cnpj", "") for d in doacoes)
        fornecedores_cpfs = set(d.get("cnpjCpfFornecedor", "") for d in despesas)

        overlap = doadores_cpfs & fornecedores_cpfs - {""}
        if overlap:
            score_total += 40

            # Detalhes dos doadores que viraram fornecedores
            doadores_fornecedores = []
            for cpf in overlap:
                doador_info = next((d for d in doacoes if d.get("doador_cpf_cnpj") == cpf), {})
                valor_doado = sum(safe_float(d.get("valor")) for d in doacoes if d.get("doador_cpf_cnpj") == cpf)
                valor_recebido = sum(safe_float(d.get("valorLiquido") or d.get("valorDocumento"))
                                    for d in despesas if d.get("cnpjCpfFornecedor") == cpf)
                doadores_fornecedores.append({
                    "cpf_cnpj": cpf,
                    "nome": doador_info.get("doador_nome", ""),
                    "valor_doado": valor_doado,
                    "valor_recebido": valor_recebido,
                })

            suspeitas.append({
                "tipo": "DOADOR_FORNECEDOR",
                "severidade": "ALTA",
                "score": 40,
                "titulo": "Doadores de campanha viraram fornecedores",
                "descricao": f"{len(overlap)} pessoa(s)/empresa(s) que doaram para a campanha " +
                            f"depois receberam pagamentos do gabinete.",
                "detalhes": "Padrão clássico de retribuição por doação.",
                "evidencias": doadores_fornecedores,
            })

    # Calcula score final (cap at 100)
    score_total = min(100, score_total)
    risk_level = "critical" if score_total > 80 else "high" if score_total > 60 else "medium" if score_total > 30 else "low"

    # Fornecedores deste parlamentar
    fornecedores_parl = defaultdict(lambda: {"nome": "", "valor": 0, "count": 0})
    for d in despesas:
        cnpj = d.get("cnpjCpfFornecedor", "")
        if cnpj:
            fornecedores_parl[cnpj]["nome"] = d.get("nomeFornecedor", "")
            fornecedores_parl[cnpj]["valor"] += safe_float(d.get("valorLiquido") or d.get("valorDocumento"))
            fornecedores_parl[cnpj]["count"] += 1

    top_fornecedores = sorted(
        [{"cnpj": k, **v} for k, v in fornecedores_parl.items()],
        key=lambda x: x["valor"], reverse=True
    )[:10]

    # Doadores
    doadores_parl = defaultdict(lambda: {"nome": "", "valor": 0, "count": 0})
    for d in doacoes:
        cpf = d.get("doador_cpf_cnpj", "")
        if cpf:
            doadores_parl[cpf]["nome"] = d.get("doador_nome", "")
            doadores_parl[cpf]["valor"] += safe_float(d.get("valor"))
            doadores_parl[cpf]["count"] += 1

    top_doadores = sorted(
        [{"cpf_cnpj": k, **v} for k, v in doadores_parl.items()],
        key=lambda x: x["valor"], reverse=True
    )[:10]

    # Comparação por tipo de despesa
    comparacao = get_comparacao_parlamentar(dep_id)

    return {
        "id": dep_id,
        "nome": nome,
        "partido": partido,
        "uf": uf,
        "foto": parl.get("urlFoto", parl.get("foto_url", "")),
        "email": parl.get("email", ""),
        "cargo": parl.get("cargo", "deputado_federal"),
        "distancia_brasilia": DISTANCIA_BRASILIA.get(uf, 0),

        "resumo": {
            "total_despesas": sum(safe_float(d.get("valorLiquido") or d.get("valorDocumento")) for d in despesas),
            "num_despesas": len(despesas),
            "total_doacoes": sum(safe_float(d.get("valor")) for d in doacoes),
            "num_doadores": len(doadores_parl),
            "total_emendas": sum(safe_float(e.get("valorEmpenhado") or e.get("valor_empenhado")) for e in emendas),
            "num_emendas": len(emendas),
            "num_funcionarios": len(funcionarios),
        },

        "risco": {
            "score_total": score_total,
            "nivel": risk_level,
            "num_alertas": len(suspeitas),
        },

        "suspeitas": suspeitas,
        "comparacao": comparacao,
        "top_fornecedores": top_fornecedores,
        "top_doadores": top_doadores,
        "funcionarios": funcionarios[:20],
        "casos_nepotismo": casos_nepotismo,
    }


def get_html_template():
    return '''<!DOCTYPE html>
<html lang="pt-BR">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>PegaLadrão v3 - Dashboard</title>
    <script src="https://cdn.tailwindcss.com"></script>
    <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
    <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
    <style>
        .card { @apply bg-white rounded-lg shadow-md p-6; }
        .badge-critical { @apply bg-red-600 text-white px-3 py-1 rounded-full text-sm font-bold; }
        .badge-high { @apply bg-orange-500 text-white px-3 py-1 rounded-full text-sm font-bold; }
        .badge-medium { @apply bg-yellow-500 text-white px-3 py-1 rounded-full text-sm font-bold; }
        .badge-low { @apply bg-green-500 text-white px-3 py-1 rounded-full text-sm font-bold; }
        .alert-critical { @apply border-l-4 border-red-600 bg-red-50 p-4 rounded; }
        .alert-high { @apply border-l-4 border-orange-500 bg-orange-50 p-4 rounded; }
        .alert-medium { @apply border-l-4 border-yellow-500 bg-yellow-50 p-4 rounded; }
        .tab-btn { @apply px-4 py-2 font-medium text-gray-300 border-b-2 border-transparent hover:text-white hover:border-white transition-all; }
        .tab-active { @apply text-white border-white; }
        .modal { @apply fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50; }
        .modal-content { @apply bg-white rounded-lg shadow-xl max-w-5xl w-full max-h-[90vh] overflow-y-auto; }
        .risk-bar { @apply h-2 rounded-full bg-gray-200 overflow-hidden; }
        .risk-fill { @apply h-full rounded-full transition-all duration-500; }
        .comparison-bar { @apply h-6 rounded transition-all; }
        .gauge-container { @apply relative w-32 h-16; }
    </style>
</head>
<body class="bg-gray-100 min-h-screen">
    <nav class="bg-gradient-to-r from-blue-900 to-blue-700 shadow-lg">
        <div class="max-w-7xl mx-auto px-4 py-4">
            <div class="flex items-center justify-between">
                <div class="flex items-center space-x-3">
                    <i class="fas fa-search-dollar text-white text-2xl"></i>
                    <h1 class="text-2xl font-bold text-white">PegaLadrão</h1>
                    <span class="bg-blue-500 text-white text-xs px-2 py-1 rounded">v3</span>
                </div>
                <div class="flex space-x-1">
                    <button onclick="showTab('dashboard')" class="tab-btn tab-active" id="tab-btn-dashboard">
                        <i class="fas fa-chart-line mr-1"></i> Dashboard
                    </button>
                    <button onclick="showTab('parlamentares')" class="tab-btn" id="tab-btn-parlamentares">
                        <i class="fas fa-user-tie mr-1"></i> Parlamentares
                    </button>
                    <button onclick="showTab('emendas')" class="tab-btn" id="tab-btn-emendas">
                        <i class="fas fa-file-invoice-dollar mr-1"></i> Emendas
                    </button>
                    <button onclick="showTab('doacoes')" class="tab-btn" id="tab-btn-doacoes">
                        <i class="fas fa-hand-holding-usd mr-1"></i> Doações
                    </button>
                    <button onclick="showTab('funcionarios')" class="tab-btn" id="tab-btn-funcionarios">
                        <i class="fas fa-users mr-1"></i> Funcionários
                    </button>
                </div>
            </div>
        </div>
    </nav>

    <main class="max-w-7xl mx-auto px-4 py-8">
        <!-- Dashboard Tab -->
        <div id="tab-dashboard">
            <!-- Cards de Resumo -->
            <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6 mb-8">
                <div class="card bg-gradient-to-br from-green-500 to-green-600 text-white">
                    <div class="flex justify-between items-start">
                        <div>
                            <p class="text-green-100 text-sm">Total em Despesas</p>
                            <p class="text-3xl font-bold" id="stat-despesas">-</p>
                            <p class="text-green-200 text-xs mt-1" id="stat-despesas-count">- transações</p>
                        </div>
                        <i class="fas fa-receipt text-green-300 text-2xl"></i>
                    </div>
                </div>
                <div class="card bg-gradient-to-br from-purple-500 to-purple-600 text-white">
                    <div class="flex justify-between items-start">
                        <div>
                            <p class="text-purple-100 text-sm">Doações TSE 2022</p>
                            <p class="text-3xl font-bold" id="stat-doacoes">-</p>
                            <p class="text-purple-200 text-xs mt-1" id="stat-doacoes-count">- doações</p>
                        </div>
                        <i class="fas fa-hand-holding-usd text-purple-300 text-2xl"></i>
                    </div>
                </div>
                <div class="card bg-gradient-to-br from-blue-500 to-blue-600 text-white">
                    <div class="flex justify-between items-start">
                        <div>
                            <p class="text-blue-100 text-sm">Total em Emendas</p>
                            <p class="text-3xl font-bold" id="stat-emendas">-</p>
                            <p class="text-blue-200 text-xs mt-1" id="stat-emendas-count">- emendas</p>
                        </div>
                        <i class="fas fa-file-invoice-dollar text-blue-300 text-2xl"></i>
                    </div>
                </div>
                <div class="card bg-gradient-to-br from-red-500 to-red-600 text-white">
                    <div class="flex justify-between items-start">
                        <div>
                            <p class="text-red-100 text-sm">Alertas Detectados</p>
                            <p class="text-3xl font-bold" id="stat-alertas">-</p>
                            <p class="text-red-200 text-xs mt-1" id="stat-alertas-criticos">- críticos</p>
                        </div>
                        <i class="fas fa-exclamation-triangle text-red-300 text-2xl"></i>
                    </div>
                </div>
            </div>

            <div class="grid grid-cols-1 lg:grid-cols-3 gap-8 mb-8">
                <!-- Distribuição de Risco -->
                <div class="card">
                    <h3 class="text-lg font-semibold mb-4 flex items-center">
                        <i class="fas fa-chart-bar text-blue-500 mr-2"></i>
                        Distribuição de Risco
                    </h3>
                    <div class="h-48">
                        <canvas id="chart-distribuicao-risco"></canvas>
                    </div>
                    <p class="text-xs text-gray-500 mt-2 text-center">Parlamentares por faixa de score de risco</p>
                </div>

                <!-- Top Suspeitos -->
                <div class="card lg:col-span-2">
                    <h3 class="text-lg font-semibold mb-4 flex items-center">
                        <i class="fas fa-exclamation-triangle text-red-500 mr-2"></i>
                        Parlamentares com Maior Risco
                    </h3>
                    <div id="ranking-parlamentares" class="space-y-3"></div>
                </div>
            </div>

            <div class="grid grid-cols-1 lg:grid-cols-2 gap-8">
                <!-- Fornecedores Suspeitos -->
                <div class="card">
                    <h3 class="text-lg font-semibold mb-4 flex items-center">
                        <i class="fas fa-building text-orange-500 mr-2"></i>
                        Fornecedores com Alta Variação de Preço
                    </h3>
                    <div id="ranking-empresas" class="space-y-3"></div>
                </div>

                <!-- Resumo por Tipo -->
                <div class="card">
                    <h3 class="text-lg font-semibold mb-4 flex items-center">
                        <i class="fas fa-chart-pie text-purple-500 mr-2"></i>
                        Alertas por Tipo
                    </h3>
                    <div class="h-48">
                        <canvas id="chart-alertas-tipo"></canvas>
                    </div>
                </div>
            </div>
        </div>

        <!-- Parlamentares Tab -->
        <div id="tab-parlamentares" class="hidden">
            <div class="card mb-6">
                <div class="flex items-center justify-between mb-4">
                    <h2 class="text-xl font-semibold">Ranking por Score de Risco</h2>
                    <div class="flex space-x-2">
                        <input type="text" id="search-parl" placeholder="Buscar parlamentar..."
                               class="border rounded px-3 py-1 text-sm" onkeyup="filterParlamentares()">
                        <select id="filter-partido" class="border rounded px-2 py-1 text-sm" onchange="filterParlamentares()">
                            <option value="">Todos partidos</option>
                        </select>
                        <select id="filter-uf" class="border rounded px-2 py-1 text-sm" onchange="filterParlamentares()">
                            <option value="">Todos estados</option>
                        </select>
                    </div>
                </div>
                <div class="overflow-x-auto">
                    <table class="w-full">
                        <thead class="bg-gray-50">
                            <tr>
                                <th class="text-left py-3 px-4">#</th>
                                <th class="text-left py-3 px-4">Parlamentar</th>
                                <th class="text-left py-3 px-4">Partido/UF</th>
                                <th class="text-right py-3 px-4">Total Gasto</th>
                                <th class="text-right py-3 px-4">Alertas</th>
                                <th class="text-center py-3 px-4">Score de Risco</th>
                                <th class="text-center py-3 px-4">Ações</th>
                            </tr>
                        </thead>
                        <tbody id="table-parlamentares"></tbody>
                    </table>
                </div>
            </div>
        </div>

        <!-- Emendas Tab -->
        <div id="tab-emendas" class="hidden">
            <div class="grid grid-cols-1 lg:grid-cols-3 gap-6 mb-6">
                <div class="card bg-gradient-to-br from-blue-500 to-blue-600 text-white">
                    <p class="text-blue-100">Total Empenhado</p>
                    <p class="text-3xl font-bold" id="emendas-total">-</p>
                </div>
                <div class="card bg-gradient-to-br from-green-500 to-green-600 text-white">
                    <p class="text-green-100">Total Pago</p>
                    <p class="text-3xl font-bold" id="emendas-pago">-</p>
                </div>
                <div class="card bg-gradient-to-br from-purple-500 to-purple-600 text-white">
                    <p class="text-purple-100">Número de Emendas</p>
                    <p class="text-3xl font-bold" id="emendas-count">-</p>
                </div>
            </div>
            <div class="card">
                <h3 class="text-lg font-semibold mb-4">Emendas por Função</h3>
                <div class="h-64">
                    <canvas id="chart-emendas-funcao"></canvas>
                </div>
            </div>
        </div>

        <!-- Doações Tab -->
        <div id="tab-doacoes" class="hidden">
            <div class="grid grid-cols-1 lg:grid-cols-3 gap-6 mb-6">
                <div class="card bg-gradient-to-br from-purple-500 to-purple-600 text-white">
                    <p class="text-purple-100">Total em Doações</p>
                    <p class="text-3xl font-bold" id="doacoes-total">-</p>
                </div>
                <div class="card bg-gradient-to-br from-orange-500 to-orange-600 text-white">
                    <p class="text-orange-100">Doadores PJ</p>
                    <p class="text-3xl font-bold" id="doacoes-pj">-</p>
                </div>
                <div class="card bg-gradient-to-br from-red-500 to-red-600 text-white">
                    <p class="text-red-100">Doadores que viraram Fornecedores</p>
                    <p class="text-3xl font-bold" id="doacoes-fornecedores">-</p>
                </div>
            </div>
            <div class="card">
                <h3 class="text-lg font-semibold mb-4">Maiores Doadores</h3>
                <div id="lista-doadores" class="space-y-2"></div>
            </div>
        </div>

        <!-- Funcionários Tab -->
        <div id="tab-funcionarios" class="hidden">
            <div class="grid grid-cols-1 lg:grid-cols-2 gap-6 mb-6">
                <div class="card">
                    <h3 class="text-lg font-semibold mb-4 flex items-center">
                        <i class="fas fa-user-friends text-red-500 mr-2"></i>
                        Possível Nepotismo
                    </h3>
                    <p class="text-sm text-gray-500 mb-4">
                        Funcionários com sobrenome coincidente com o parlamentar.
                        Sobrenomes incomuns têm maior probabilidade de parentesco real.
                    </p>
                    <div id="lista-nepotismo" class="space-y-3"></div>
                </div>
                <div class="card">
                    <h3 class="text-lg font-semibold mb-4 flex items-center">
                        <i class="fas fa-ghost text-purple-500 mr-2"></i>
                        Funcionários em Múltiplos Gabinetes
                    </h3>
                    <p class="text-sm text-gray-500 mb-4">
                        Funcionários que aparecem em mais de um gabinete simultaneamente.
                    </p>
                    <div id="lista-multi-gabinete" class="space-y-3"></div>
                </div>
            </div>
        </div>
    </main>

    <!-- Modal de Detalhes -->
    <div id="modal-detalhe" class="modal hidden">
        <div class="modal-content m-4">
            <div class="p-6" id="modal-content"></div>
        </div>
    </div>

    <script>
        const API = '';

        function formatCurrency(value) {
            return new Intl.NumberFormat('pt-BR', {
                style: 'currency', currency: 'BRL', notation: 'compact', maximumFractionDigits: 1
            }).format(value);
        }

        function formatCurrencyFull(value) {
            return new Intl.NumberFormat('pt-BR', {
                style: 'currency', currency: 'BRL'
            }).format(value);
        }

        function formatNumber(value) {
            return new Intl.NumberFormat('pt-BR').format(value);
        }

        function getBadgeClass(level) {
            return {
                'critical': 'badge-critical',
                'high': 'badge-high',
                'medium': 'badge-medium',
                'low': 'badge-low'
            }[level] || 'badge-medium';
        }

        function getRiskColor(score) {
            if (score > 80) return '#dc2626';
            if (score > 60) return '#f97316';
            if (score > 40) return '#eab308';
            if (score > 20) return '#84cc16';
            return '#22c55e';
        }

        function getAlertClass(sev) {
            return {
                'ALTA': 'alert-critical',
                'MEDIA': 'alert-high',
                'BAIXA': 'alert-medium'
            }[sev] || 'alert-medium';
        }

        function showTab(tabName) {
            document.querySelectorAll('[id^="tab-"]:not([id^="tab-btn"])').forEach(el => el.classList.add('hidden'));
            document.querySelectorAll('[id^="tab-btn-"]').forEach(el => el.classList.remove('tab-active'));
            document.getElementById('tab-' + tabName).classList.remove('hidden');
            document.getElementById('tab-btn-' + tabName).classList.add('tab-active');
        }

        // Gauge SVG component
        function createGaugeSVG(score, size = 120) {
            const color = getRiskColor(score);
            const angle = (score / 100) * 180;
            const rad = (angle - 90) * Math.PI / 180;
            const endX = 60 + 45 * Math.cos(rad);
            const endY = 60 + 45 * Math.sin(rad);
            const largeArc = angle > 90 ? 1 : 0;

            return `
                <svg viewBox="0 0 120 70" width="${size}" height="${size * 0.58}">
                    <defs>
                        <linearGradient id="gaugeGrad" x1="0%" y1="0%" x2="100%" y2="0%">
                            <stop offset="0%" style="stop-color:#22c55e"/>
                            <stop offset="25%" style="stop-color:#84cc16"/>
                            <stop offset="50%" style="stop-color:#eab308"/>
                            <stop offset="75%" style="stop-color:#f97316"/>
                            <stop offset="100%" style="stop-color:#dc2626"/>
                        </linearGradient>
                    </defs>
                    <!-- Background arc -->
                    <path d="M 15 60 A 45 45 0 0 1 105 60" fill="none" stroke="#e5e7eb" stroke-width="12" stroke-linecap="round"/>
                    <!-- Colored arc -->
                    <path d="M 15 60 A 45 45 0 ${largeArc} 1 ${endX} ${endY}" fill="none" stroke="url(#gaugeGrad)" stroke-width="12" stroke-linecap="round"/>
                    <!-- Needle -->
                    <line x1="60" y1="60" x2="${endX}" y2="${endY}" stroke="#1f2937" stroke-width="2"/>
                    <circle cx="60" cy="60" r="4" fill="#1f2937"/>
                    <!-- Score text -->
                    <text x="60" y="55" text-anchor="middle" font-size="18" font-weight="bold" fill="${color}">${score}</text>
                    <text x="60" y="68" text-anchor="middle" font-size="8" fill="#6b7280">SCORE</text>
                </svg>
            `;
        }

        // Comparison bar component
        function createComparisonBar(valor, media, maxVal) {
            const valWidth = Math.min(100, (valor / maxVal) * 100);
            const mediaWidth = Math.min(100, (media / maxVal) * 100);
            const color = valor > media ? '#ef4444' : '#22c55e';

            return `
                <div class="space-y-1">
                    <div class="flex items-center gap-2">
                        <div class="w-24 text-xs text-gray-600">Parlamentar:</div>
                        <div class="flex-1 bg-gray-100 rounded h-4 overflow-hidden">
                            <div class="h-full rounded" style="width: ${valWidth}%; background-color: ${color};"></div>
                        </div>
                        <div class="w-24 text-xs font-medium text-right">${formatCurrencyFull(valor)}</div>
                    </div>
                    <div class="flex items-center gap-2">
                        <div class="w-24 text-xs text-gray-600">Média Câmara:</div>
                        <div class="flex-1 bg-gray-100 rounded h-4 overflow-hidden">
                            <div class="h-full bg-gray-400 rounded" style="width: ${mediaWidth}%;"></div>
                        </div>
                        <div class="w-24 text-xs text-right">${formatCurrencyFull(media)}</div>
                    </div>
                </div>
            `;
        }

        let riskDistributionChart = null;
        let alertsTypeChart = null;

        async function loadDashboard() {
            const [statsRes, rankingRes, distRes] = await Promise.all([
                fetch(API + '/api/stats'),
                fetch(API + '/api/ranking'),
                fetch(API + '/api/stats/distribuicao-risco')
            ]);
            const stats = await statsRes.json();
            const ranking = await rankingRes.json();
            const dist = await distRes.json();

            // Update stats cards
            document.getElementById('stat-despesas').textContent = formatCurrency(stats.resumo?.valor_despesas || 0);
            document.getElementById('stat-despesas-count').textContent = formatNumber(stats.resumo?.total_despesas || 0) + ' transações';
            document.getElementById('stat-doacoes').textContent = formatCurrency(stats.resumo?.valor_doacoes || 0);
            document.getElementById('stat-doacoes-count').textContent = formatNumber(stats.resumo?.total_doacoes || 0) + ' doações';
            document.getElementById('stat-emendas').textContent = formatCurrency(stats.resumo?.valor_total || 0);
            document.getElementById('stat-emendas-count').textContent = formatNumber(stats.resumo?.total_emendas || 0) + ' emendas';

            const totalAlertas = ranking.top_parlamentares?.length || 0;
            const alertasCriticos = ranking.top_parlamentares?.filter(p => p.risk_level === 'critical').length || 0;
            document.getElementById('stat-alertas').textContent = formatNumber(totalAlertas);
            document.getElementById('stat-alertas-criticos').textContent = alertasCriticos + ' críticos';

            // Render risk distribution chart
            renderRiskDistributionChart(dist);

            // Render rankings
            renderRankingParlamentares(ranking.top_parlamentares || []);
            renderRankingEmpresas(ranking.top_empresas || []);
            loadTableParlamentares(ranking.top_parlamentares || []);

            // Render alerts type chart
            renderAlertsTypeChart(ranking.top_parlamentares || []);
        }

        function renderRiskDistributionChart(data) {
            const ctx = document.getElementById('chart-distribuicao-risco').getContext('2d');

            if (riskDistributionChart) {
                riskDistributionChart.destroy();
            }

            const buckets = data.buckets || [];
            riskDistributionChart = new Chart(ctx, {
                type: 'bar',
                data: {
                    labels: buckets.map(b => b.range),
                    datasets: [{
                        data: buckets.map(b => b.count),
                        backgroundColor: ['#22c55e', '#84cc16', '#eab308', '#f97316', '#ef4444'],
                        borderRadius: 4,
                    }]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: {
                        legend: { display: false },
                        tooltip: {
                            callbacks: {
                                label: (ctx) => ctx.raw + ' parlamentares'
                            }
                        }
                    },
                    scales: {
                        y: {
                            beginAtZero: true,
                            title: { display: true, text: 'Parlamentares' }
                        },
                        x: {
                            title: { display: true, text: 'Score de Risco' }
                        }
                    }
                }
            });
        }

        function renderAlertsTypeChart(parlamentares) {
            const ctx = document.getElementById('chart-alertas-tipo').getContext('2d');

            if (alertsTypeChart) {
                alertsTypeChart.destroy();
            }

            // Count by risk level
            const counts = { critical: 0, high: 0, medium: 0, low: 0 };
            parlamentares.forEach(p => {
                counts[p.risk_level] = (counts[p.risk_level] || 0) + 1;
            });

            alertsTypeChart = new Chart(ctx, {
                type: 'doughnut',
                data: {
                    labels: ['Crítico', 'Alto', 'Médio', 'Baixo'],
                    datasets: [{
                        data: [counts.critical, counts.high, counts.medium, counts.low],
                        backgroundColor: ['#dc2626', '#f97316', '#eab308', '#22c55e'],
                    }]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: {
                        legend: { position: 'right' }
                    }
                }
            });
        }

        function renderRankingParlamentares(parlamentares) {
            const div = document.getElementById('ranking-parlamentares');
            div.innerHTML = parlamentares.slice(0, 7).map((p, i) => `
                <div class="flex items-center justify-between p-3 bg-gray-50 rounded-lg hover:bg-gray-100 cursor-pointer transition-all"
                     onclick="showDetalhe('${p.id}')">
                    <div class="flex items-center gap-3">
                        <span class="text-lg font-bold text-gray-400 w-6">${i + 1}</span>
                        <div>
                            <p class="font-medium">${p.nome}</p>
                            <p class="text-sm text-gray-500">${p.partido}/${p.uf}</p>
                        </div>
                    </div>
                    <div class="flex items-center gap-4">
                        <div class="w-32">
                            <div class="risk-bar">
                                <div class="risk-fill" style="width: ${p.risk_score}%; background-color: ${getRiskColor(p.risk_score)};"></div>
                            </div>
                            <p class="text-xs text-gray-500 mt-1">${p.num_alertas || 0} alertas | ${formatCurrency(p.total_gasto || 0)}</p>
                        </div>
                        <span class="${getBadgeClass(p.risk_level)}">${p.risk_score?.toFixed(0) || 0}</span>
                    </div>
                </div>
            `).join('');
        }

        function renderRankingEmpresas(empresas) {
            const div = document.getElementById('ranking-empresas');
            div.innerHTML = empresas.slice(0, 5).map((e, i) => `
                <div class="flex items-center justify-between p-3 bg-gray-50 rounded-lg">
                    <div class="flex items-center gap-3">
                        <span class="text-lg font-bold text-gray-400 w-6">${i + 1}</span>
                        <div>
                            <p class="font-medium truncate max-w-xs">${e.razao_social}</p>
                            <p class="text-sm text-gray-500">${e.tipo || ''}</p>
                        </div>
                    </div>
                    <span class="${getBadgeClass(e.risk_level)}">${e.risk_score?.toFixed(0) || '-'}</span>
                </div>
            `).join('');
        }

        let allParlamentares = [];
        function loadTableParlamentares(parlamentares) {
            allParlamentares = parlamentares;

            const partidos = [...new Set(parlamentares.map(p => p.partido))].sort();
            const ufs = [...new Set(parlamentares.map(p => p.uf))].sort();

            document.getElementById('filter-partido').innerHTML =
                '<option value="">Todos partidos</option>' +
                partidos.map(p => `<option value="${p}">${p}</option>`).join('');

            document.getElementById('filter-uf').innerHTML =
                '<option value="">Todos estados</option>' +
                ufs.map(u => `<option value="${u}">${u}</option>`).join('');

            filterParlamentares();
        }

        function filterParlamentares() {
            const search = document.getElementById('search-parl').value.toUpperCase();
            const partido = document.getElementById('filter-partido').value;
            const uf = document.getElementById('filter-uf').value;

            const filtered = allParlamentares.filter(p =>
                (!search || p.nome.toUpperCase().includes(search)) &&
                (!partido || p.partido === partido) &&
                (!uf || p.uf === uf)
            );

            const tbody = document.getElementById('table-parlamentares');
            tbody.innerHTML = filtered.map((p, i) => `
                <tr class="border-b hover:bg-gray-50">
                    <td class="py-3 px-4">${i + 1}</td>
                    <td class="py-3 px-4 font-medium">${p.nome}</td>
                    <td class="py-3 px-4">${p.partido}/${p.uf}</td>
                    <td class="py-3 px-4 text-right">${formatCurrency(p.total_gasto || 0)}</td>
                    <td class="py-3 px-4 text-right">${p.num_alertas || 0}</td>
                    <td class="py-3 px-4">
                        <div class="flex items-center justify-center gap-2">
                            <div class="w-20 risk-bar">
                                <div class="risk-fill" style="width: ${p.risk_score}%; background-color: ${getRiskColor(p.risk_score)};"></div>
                            </div>
                            <span class="${getBadgeClass(p.risk_level)} text-xs">${p.risk_score?.toFixed(0) || 0}</span>
                        </div>
                    </td>
                    <td class="py-3 px-4 text-center">
                        <button onclick="showDetalhe('${p.id}')" class="text-blue-600 hover:text-blue-800">
                            <i class="fas fa-eye"></i> Ver
                        </button>
                    </td>
                </tr>
            `).join('');
        }

        async function loadFuncionarios() {
            const res = await fetch(API + '/api/analises/funcionarios');
            const data = await res.json();

            const nepDiv = document.getElementById('lista-nepotismo');
            const nepotismo = (data.nepotismo || []).filter(n => n.confianca >= 0.7);
            nepDiv.innerHTML = nepotismo.slice(0, 10).map(n => `
                <div class="p-4 bg-red-50 border border-red-200 rounded-lg">
                    <div class="flex justify-between items-start">
                        <div>
                            <p class="font-medium text-red-800">${n.funcionario_nome}</p>
                            <p class="text-sm text-gray-600">Cargo: ${n.funcionario_cargo}</p>
                        </div>
                        <span class="bg-red-100 text-red-800 text-xs px-2 py-1 rounded-full font-bold">
                            ${(n.confianca * 100).toFixed(0)}%
                        </span>
                    </div>
                    <p class="text-sm mt-2">
                        <span class="text-gray-500">Parlamentar:</span>
                        <a href="#" onclick="showDetalhe('${n.deputado_id}')" class="text-blue-600 hover:underline">
                            ${n.deputado_nome} (${n.deputado_partido}-${n.deputado_uf})
                        </a>
                    </p>
                    <p class="text-xs text-red-600 mt-1">
                        <i class="fas fa-exclamation-circle mr-1"></i>
                        Sobrenomes: ${n.sobrenomes_comuns?.join(', ')}
                    </p>
                </div>
            `).join('') || '<p class="text-gray-500">Nenhum caso de nepotismo detectado</p>';

            const multiDiv = document.getElementById('lista-multi-gabinete');
            const multi = data.multi_gabinete || [];
            multiDiv.innerHTML = multi.slice(0, 10).map(m => `
                <div class="p-3 bg-purple-50 border-l-4 border-purple-500 rounded">
                    <p class="font-medium">${m.funcionario_nome}</p>
                    <p class="text-sm text-purple-700">Em ${m.num_gabinetes} gabinetes</p>
                    <p class="text-sm">Salário total: ${formatCurrencyFull(m.salario_total)}</p>
                </div>
            `).join('') || '<p class="text-gray-500">Nenhum funcionário em múltiplos gabinetes</p>';
        }

        async function showDetalhe(id) {
            const modal = document.getElementById('modal-detalhe');
            const content = document.getElementById('modal-content');

            content.innerHTML = '<div class="text-center py-8"><i class="fas fa-spinner fa-spin text-4xl text-blue-500"></i></div>';
            modal.classList.remove('hidden');

            const [analiseRes, doacoesRes, emendasRes] = await Promise.all([
                fetch(API + '/api/parlamentares/' + id + '/analise'),
                fetch(API + '/api/parlamentares/' + id + '/doacoes'),
                fetch(API + '/api/parlamentares/' + id + '/emendas')
            ]);

            const data = await analiseRes.json();
            const doacoes = await doacoesRes.json();
            const emendas = await emendasRes.json();

            // Find max value for comparison bars
            const maxComparison = Math.max(
                ...data.comparacao?.map(c => Math.max(c.valor_parlamentar, c.media_camara)) || [100000]
            );

            content.innerHTML = `
                <!-- Header with Gauge -->
                <div class="flex justify-between items-start mb-6 pb-4 border-b">
                    <div class="flex items-center gap-4">
                        ${data.foto ? `<img src="${data.foto}" class="w-20 h-20 rounded-full border-2 border-gray-200">` : '<div class="w-20 h-20 rounded-full bg-gray-200 flex items-center justify-center"><i class="fas fa-user text-3xl text-gray-400"></i></div>'}
                        <div>
                            <h2 class="text-2xl font-bold">${data.nome}</h2>
                            <p class="text-gray-600">${data.partido}/${data.uf} - ${data.cargo}</p>
                            <p class="text-sm text-gray-500">
                                <i class="fas fa-map-marker-alt mr-1"></i>
                                ${data.distancia_brasilia?.toLocaleString()}km de Brasília
                            </p>
                        </div>
                    </div>
                    <div class="text-center">
                        ${createGaugeSVG(data.risco?.score_total || 0, 140)}
                        <p class="text-xs mt-1 font-medium ${data.risco?.nivel === 'critical' ? 'text-red-600' : data.risco?.nivel === 'high' ? 'text-orange-500' : data.risco?.nivel === 'medium' ? 'text-yellow-600' : 'text-green-600'}">
                            RISCO ${data.risco?.nivel?.toUpperCase() || 'BAIXO'}
                        </p>
                        <button onclick="closeModal()" class="mt-2 text-gray-400 hover:text-gray-600">
                            <i class="fas fa-times"></i> Fechar
                        </button>
                    </div>
                </div>

                <!-- Summary Cards -->
                <div class="grid grid-cols-4 gap-4 mb-6">
                    <div class="bg-green-50 p-4 rounded-lg text-center border border-green-200">
                        <p class="text-sm text-green-600">Despesas</p>
                        <p class="text-xl font-bold text-green-700">${formatCurrency(data.resumo?.total_despesas || 0)}</p>
                        <p class="text-xs text-green-500">${formatNumber(data.resumo?.num_despesas || 0)} transações</p>
                    </div>
                    <div class="bg-purple-50 p-4 rounded-lg text-center border border-purple-200">
                        <p class="text-sm text-purple-600">Doações</p>
                        <p class="text-xl font-bold text-purple-700">${formatCurrency(doacoes.total || 0)}</p>
                        <p class="text-xs text-purple-500">${doacoes.num_doadores || 0} doadores</p>
                    </div>
                    <div class="bg-blue-50 p-4 rounded-lg text-center border border-blue-200">
                        <p class="text-sm text-blue-600">Emendas</p>
                        <p class="text-xl font-bold text-blue-700">${formatCurrency(emendas.total_empenhado || 0)}</p>
                        <p class="text-xs text-blue-500">${emendas.num_emendas || 0} emendas</p>
                    </div>
                    <div class="bg-gray-50 p-4 rounded-lg text-center border border-gray-200">
                        <p class="text-sm text-gray-600">Gabinete</p>
                        <p class="text-xl font-bold text-gray-700">${data.resumo?.num_funcionarios || 0}</p>
                        <p class="text-xs text-gray-500">funcionários</p>
                    </div>
                </div>

                <!-- Alerts Section -->
                ${data.suspeitas?.length > 0 ? `
                    <div class="mb-6">
                        <h3 class="text-lg font-semibold mb-3 flex items-center">
                            <i class="fas fa-exclamation-triangle text-red-500 mr-2"></i>
                            Alertas Identificados (${data.suspeitas.length})
                        </h3>
                        <div class="space-y-4">
                            ${data.suspeitas.map(s => `
                                <div class="border rounded-lg overflow-hidden">
                                    <div class="flex justify-between items-center p-4 ${s.severidade === 'ALTA' ? 'bg-red-50' : 'bg-yellow-50'}">
                                        <div class="flex items-center gap-2">
                                            <i class="fas fa-${s.tipo === 'SUPERFATURAMENTO' ? 'chart-line' : s.tipo === 'NEPOTISMO' ? 'users' : s.tipo === 'DOADOR_FORNECEDOR' ? 'handshake' : 'map-marker-alt'} text-${s.severidade === 'ALTA' ? 'red' : 'yellow'}-500"></i>
                                            <span class="font-medium">${s.tipo.replace(/_/g, ' ')}</span>
                                        </div>
                                        <span class="px-2 py-1 text-xs font-bold rounded ${s.severidade === 'ALTA' ? 'bg-red-600 text-white' : 'bg-yellow-500 text-white'}">
                                            ${s.severidade}
                                        </span>
                                    </div>
                                    <div class="p-4 bg-white">
                                        <h4 class="font-medium mb-2">${s.titulo}</h4>
                                        <p class="text-sm text-gray-600 mb-3">${s.descricao}</p>

                                        ${s.comparacoes && s.comparacoes.length > 0 ? `
                                            <div class="mt-4 space-y-4">
                                                <p class="text-sm font-medium text-gray-700">Comparação por tipo de gasto:</p>
                                                ${s.comparacoes.slice(0, 4).map(c => `
                                                    <div class="bg-gray-50 p-3 rounded">
                                                        <div class="flex justify-between items-center mb-2">
                                                            <span class="text-sm font-medium">${c.tipo}</span>
                                                            <span class="text-xs ${c.percentual_acima > 0 ? 'text-red-600' : 'text-green-600'} font-bold">
                                                                ${c.percentual_acima > 0 ? '+' : ''}${c.percentual_acima}%
                                                            </span>
                                                        </div>
                                                        ${createComparisonBar(c.valor_parlamentar, c.media_camara, Math.max(c.valor_parlamentar, c.media_camara) * 1.1)}
                                                    </div>
                                                `).join('')}
                                            </div>
                                        ` : ''}

                                        ${s.tipo === 'DOADOR_FORNECEDOR' && s.evidencias ? `
                                            <div class="mt-3 space-y-2">
                                                ${s.evidencias.slice(0, 3).map(e => `
                                                    <div class="flex justify-between items-center p-2 bg-red-50 rounded text-sm">
                                                        <span>${e.nome || e.cpf_cnpj}</span>
                                                        <span class="text-red-600">
                                                            Doou: ${formatCurrencyFull(e.valor_doado)} | Recebeu: ${formatCurrencyFull(e.valor_recebido)}
                                                        </span>
                                                    </div>
                                                `).join('')}
                                            </div>
                                        ` : ''}

                                        ${s.tipo === 'NEPOTISMO' && s.evidencias ? `
                                            <div class="mt-3 space-y-2">
                                                ${s.evidencias.slice(0, 3).map(e => `
                                                    <div class="p-2 bg-red-50 rounded text-sm">
                                                        <div class="flex justify-between">
                                                            <span class="font-medium">${e.funcionario_nome}</span>
                                                            <span class="text-red-600 font-bold">${(e.confianca * 100).toFixed(0)}%</span>
                                                        </div>
                                                        <p class="text-xs text-gray-600">Cargo: ${e.funcionario_cargo} | Sobrenomes: ${e.sobrenomes_comuns?.join(', ')}</p>
                                                    </div>
                                                `).join('')}
                                            </div>
                                        ` : ''}
                                    </div>
                                </div>
                            `).join('')}
                        </div>
                    </div>
                ` : '<p class="text-green-600 mb-6 p-4 bg-green-50 rounded-lg"><i class="fas fa-check-circle mr-2"></i>Nenhum alerta identificado para este parlamentar.</p>'}

                <!-- Donations Section -->
                ${doacoes.doadores?.length > 0 ? `
                    <div class="mb-6">
                        <h3 class="text-lg font-semibold mb-3 flex items-center">
                            <i class="fas fa-hand-holding-usd text-purple-500 mr-2"></i>
                            Doações de Campanha (2022)
                        </h3>
                        <p class="text-sm text-gray-600 mb-3">
                            Total: <strong>${formatCurrencyFull(doacoes.total)}</strong> de <strong>${doacoes.num_doadores}</strong> doadores
                        </p>
                        <div class="space-y-2 max-h-64 overflow-y-auto">
                            ${doacoes.doadores.slice(0, 10).map(d => `
                                <div class="p-3 ${d.eh_fornecedor ? 'bg-red-50 border border-red-200' : 'bg-gray-50'} rounded-lg">
                                    <div class="flex justify-between items-start">
                                        <div>
                                            <p class="font-medium">${d.nome || 'Nome não informado'}</p>
                                            <p class="text-xs text-gray-500">${d.tipo === 'PJ' ? 'CNPJ' : 'CPF'}: ${d.cpf_cnpj}</p>
                                        </div>
                                        <div class="text-right">
                                            <p class="font-bold text-purple-600">${formatCurrencyFull(d.valor)}</p>
                                            ${d.eh_fornecedor ? `
                                                <span class="inline-flex items-center text-xs text-red-600 bg-red-100 px-2 py-1 rounded mt-1">
                                                    <i class="fas fa-exclamation-triangle mr-1"></i>
                                                    Fornecedor (${formatCurrency(d.valor_como_fornecedor)})
                                                </span>
                                            ` : ''}
                                        </div>
                                    </div>
                                </div>
                            `).join('')}
                        </div>
                    </div>
                ` : ''}

                <!-- Amendments Section -->
                ${emendas.emendas?.length > 0 ? `
                    <div class="mb-6">
                        <h3 class="text-lg font-semibold mb-3 flex items-center">
                            <i class="fas fa-file-invoice-dollar text-blue-500 mr-2"></i>
                            Emendas Parlamentares
                        </h3>
                        <p class="text-sm text-gray-600 mb-3">
                            Total empenhado: <strong>${formatCurrencyFull(emendas.total_empenhado)}</strong> |
                            Pago: <strong>${formatCurrencyFull(emendas.total_pago)}</strong>
                        </p>
                        <div class="space-y-2 max-h-64 overflow-y-auto">
                            ${emendas.emendas.slice(0, 8).map(e => `
                                <div class="p-3 bg-blue-50 rounded-lg">
                                    <div class="flex justify-between items-start">
                                        <div>
                                            <p class="font-medium text-sm">${e.codigo} - ${e.tipo}</p>
                                            <p class="text-xs text-gray-600">
                                                ${e.funcao} | ${e.localidade} | ${e.ano}
                                            </p>
                                        </div>
                                        <div class="text-right text-sm">
                                            <p class="text-blue-600">Empenhado: ${formatCurrencyFull(e.valor_empenhado)}</p>
                                            <p class="text-green-600">Pago: ${formatCurrencyFull(e.valor_pago)}</p>
                                        </div>
                                    </div>
                                </div>
                            `).join('')}
                        </div>
                    </div>
                ` : ''}

                <!-- Employees Section -->
                ${data.casos_nepotismo?.length > 0 || data.funcionarios?.length > 0 ? `
                    <div class="mb-6">
                        <h3 class="text-lg font-semibold mb-3 flex items-center">
                            <i class="fas fa-users text-gray-500 mr-2"></i>
                            Secretários Parlamentares (${data.resumo?.num_funcionarios || 0} funcionários)
                        </h3>

                        ${data.casos_nepotismo?.length > 0 ? `
                            <div class="mb-4">
                                <p class="text-sm text-red-600 font-medium mb-2">
                                    <i class="fas fa-exclamation-triangle mr-1"></i>
                                    Alertas de Nepotismo (${data.casos_nepotismo.filter(c => c.confianca >= 0.7).length} casos de alta confiança)
                                </p>
                                <div class="space-y-2">
                                    ${data.casos_nepotismo.filter(c => c.confianca >= 0.7).slice(0, 5).map(c => `
                                        <div class="p-3 bg-red-50 border border-red-200 rounded-lg">
                                            <div class="flex justify-between items-center">
                                                <div>
                                                    <p class="font-medium">${c.funcionario_nome}</p>
                                                    <p class="text-xs text-gray-600">Cargo: ${c.funcionario_cargo}</p>
                                                </div>
                                                <span class="bg-red-600 text-white text-xs px-2 py-1 rounded-full font-bold">
                                                    ${(c.confianca * 100).toFixed(0)}%
                                                </span>
                                            </div>
                                            <p class="text-xs text-red-600 mt-1">
                                                Sobrenome comum: ${c.sobrenomes_comuns?.join(', ')}
                                            </p>
                                        </div>
                                    `).join('')}
                                </div>
                            </div>
                        ` : ''}

                        <details class="bg-gray-50 rounded-lg">
                            <summary class="p-3 cursor-pointer font-medium text-gray-700">
                                Ver lista completa de funcionários
                            </summary>
                            <div class="p-3 space-y-2 max-h-48 overflow-y-auto">
                                ${data.funcionarios?.slice(0, 15).map(f => `
                                    <div class="flex justify-between text-sm p-2 bg-white rounded">
                                        <span>${f.nome}</span>
                                        <span class="text-gray-500">${f.cargo || f.tipoVinculo || '-'}</span>
                                    </div>
                                `).join('') || '<p class="text-gray-500">Nenhum funcionário encontrado</p>'}
                            </div>
                        </details>
                    </div>
                ` : ''}

                <!-- Top Suppliers -->
                ${data.top_fornecedores?.length > 0 ? `
                    <div>
                        <h3 class="text-lg font-semibold mb-3 flex items-center">
                            <i class="fas fa-building text-gray-500 mr-2"></i>
                            Principais Fornecedores
                        </h3>
                        <div class="overflow-x-auto">
                            <table class="w-full text-sm">
                                <thead class="bg-gray-50">
                                    <tr>
                                        <th class="text-left py-2 px-3">Fornecedor</th>
                                        <th class="text-right py-2 px-3">Valor Total</th>
                                        <th class="text-right py-2 px-3">Transações</th>
                                    </tr>
                                </thead>
                                <tbody>
                                    ${data.top_fornecedores.slice(0, 5).map(f => `
                                        <tr class="border-b">
                                            <td class="py-2 px-3">${f.nome}<br><span class="text-xs text-gray-500">${f.cnpj}</span></td>
                                            <td class="py-2 px-3 text-right font-medium">${formatCurrencyFull(f.valor)}</td>
                                            <td class="py-2 px-3 text-right">${f.count}</td>
                                        </tr>
                                    `).join('')}
                                </tbody>
                            </table>
                        </div>
                    </div>
                ` : ''}
            `;
        }

        function closeModal() {
            document.getElementById('modal-detalhe').classList.add('hidden');
        }

        document.getElementById('modal-detalhe').addEventListener('click', function(e) {
            if (e.target === this) closeModal();
        });

        document.addEventListener('DOMContentLoaded', () => {
            loadDashboard();
            loadFuncionarios();
        });
    </script>
</body>
</html>'''


class DashboardHandler(BaseHTTPRequestHandler):
    def _set_headers(self, status=200, content_type="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()

    def _send_json(self, data, status=200):
        self._set_headers(status)
        self.wfile.write(json.dumps(data, ensure_ascii=False, default=str).encode())

    def _send_html(self, html, status=200):
        self._set_headers(status, "text/html; charset=utf-8")
        self.wfile.write(html.encode())

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path

        try:
            if path == "/" or path == "/index.html":
                self._send_html(get_html_template())

            elif path == "/api/stats":
                load_data()
                valor_emendas = sum(safe_float(e.get("valorEmpenhado") or e.get("valor_empenhado")) for e in CACHE["emendas"])
                valor_despesas = sum(safe_float(d.get("valorLiquido") or d.get("valorDocumento")) for d in CACHE["despesas"])
                valor_doacoes = sum(safe_float(d.get("valor")) for d in CACHE["doacoes"])

                self._send_json({
                    "resumo": {
                        "valor_total": valor_emendas,
                        "total_emendas": len(CACHE["emendas"]),
                        "total_parlamentares": len(CACHE["parlamentares"]),
                        "valor_despesas": valor_despesas,
                        "total_despesas": len(CACHE["despesas"]),
                        "valor_doacoes": valor_doacoes,
                        "total_doacoes": len(CACHE["doacoes"]),
                        "total_funcionarios": len(CACHE["funcionarios"]),
                    },
                    "alertas": {
                        "total": len(CACHE.get("analise_precos", {}).get("padrao_deputado", {}).get("top_suspeitos", [])),
                    }
                })

            elif path == "/api/stats/distribuicao-risco":
                self._send_json(get_distribuicao_risco())

            elif path == "/api/ranking":
                load_data()
                top_parlamentares = []
                precos = CACHE.get("analise_precos", {})
                suspeitos = precos.get("padrao_deputado", {}).get("top_suspeitos", [])

                for s in suspeitos[:50]:
                    dep_id = s.get("deputado_id", "")
                    dep = CACHE["parlamentares_by_id"].get(dep_id, {})
                    score = s.get("score_superfaturamento", 0)
                    risk_level = "critical" if score > 80 else "high" if score > 60 else "medium" if score > 30 else "low"

                    top_parlamentares.append({
                        "id": dep_id,
                        "nome": dep.get("nome", f"ID {dep_id}"),
                        "partido": dep.get("siglaPartido", dep.get("partido", "?")),
                        "uf": dep.get("siglaUf", dep.get("uf", "?")),
                        "risk_score": score,
                        "risk_level": risk_level,
                        "total_gasto": s.get("total_gasto", 0),
                        "num_alertas": len(s.get("tipos_suspeitos", [])),
                    })

                top_empresas = []
                variacao = precos.get("variacao_fornecedor", {}).get("top_suspeitos", [])
                for v in variacao[:20]:
                    score = v.get("coef_variacao", 0) * 100
                    top_empresas.append({
                        "cnpj": v.get("fornecedor_cnpj", ""),
                        "razao_social": v.get("fornecedor_nome", ""),
                        "tipo": v.get("tipo_despesa", ""),
                        "risk_score": score,
                        "risk_level": "critical" if score > 80 else "high" if score > 50 else "medium",
                    })

                self._send_json({"top_parlamentares": top_parlamentares, "top_empresas": top_empresas})

            elif path.startswith("/api/parlamentares/") and path.endswith("/analise"):
                dep_id = path.split("/")[3]
                self._send_json(build_parlamentar_analysis(dep_id))

            elif path.startswith("/api/parlamentares/") and path.endswith("/doacoes"):
                dep_id = path.split("/")[3]
                self._send_json(get_doacoes_parlamentar(dep_id))

            elif path.startswith("/api/parlamentares/") and path.endswith("/emendas"):
                dep_id = path.split("/")[3]
                self._send_json(get_emendas_parlamentar(dep_id))

            elif path.startswith("/api/parlamentares/") and path.endswith("/comparacao"):
                dep_id = path.split("/")[3]
                self._send_json({"categorias": get_comparacao_parlamentar(dep_id)})

            elif path == "/api/analises/geografica":
                load_data()
                self._send_json(CACHE.get("analise_geografica", {}))

            elif path == "/api/analises/funcionarios":
                load_data()
                self._send_json(CACHE.get("analise_funcionarios", {}))

            elif path == "/api/analises/precos":
                load_data()
                self._send_json(CACHE.get("analise_precos", {}))

            else:
                self._send_json({"error": "Not found"}, 404)

        except Exception as e:
            log(f"Error: {e}")
            import traceback
            traceback.print_exc()
            self._send_json({"error": str(e)}, 500)

    def log_message(self, format, *args):
        pass


def main(port=8080):
    server = HTTPServer(("", port), DashboardHandler)
    log("=" * 60)
    log("PegaLadrão Dashboard v3")
    log("=" * 60)
    log(f"Acesse: http://localhost:{port}")
    log("=" * 60)
    server.serve_forever()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    main(args.port)

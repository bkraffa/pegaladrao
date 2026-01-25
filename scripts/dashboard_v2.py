#!/usr/bin/env python3
"""
Dashboard v3.1 - Com Explicabilidade Máxima e Visualizações.

Melhorias v3.1:
- Consulta CNPJ via BrasilAPI (sócios, tempo de operação)
- Comparação de gastos por UF
- Tabela de salários por cargo de funcionários
- Análise detalhada de fornecedores com preços de mercado
- Score de suspeita para emendas
"""

import json
import re
import unicodedata
from collections import defaultdict
from datetime import datetime
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse, parse_qs

# Import explainability module
try:
    from explainability_module import (
        fetch_cnpj_data, enrich_cnpj_data, calcular_medias_por_uf,
        comparar_parlamentar_com_uf, enriquecer_funcionario, analisar_gabinete,
        analisar_emenda, analisar_fornecedor_detalhado, SALARIOS_CARGO
    )
    EXPLAINABILITY_AVAILABLE = True
except ImportError:
    EXPLAINABILITY_AVAILABLE = False
    SALARIOS_CARGO = {}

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

# Categorias de despesa com labels amigáveis e explicações
CATEGORIA_LABELS = {
    "MANUTENÇÃO DE ESCRITÓRIO DE APOIO À ATIVIDADE PARLAMENTAR": {
        "label": "Escritório",
        "emoji": "🏢",
        "desc": "Aluguel, condomínio e manutenção de escritório político"
    },
    "COMBUSTÍVEIS E LUBRIFICANTES.": {
        "label": "Combustível",
        "emoji": "⛽",
        "desc": "Gasolina, etanol e diesel para veículos oficiais"
    },
    "CONSULTORIAS, PESQUISAS E TRABALHOS TÉCNICOS.": {
        "label": "Consultorias",
        "emoji": "📊",
        "desc": "Assessorias técnicas, pesquisas e estudos"
    },
    "DIVULGAÇÃO DA ATIVIDADE PARLAMENTAR.": {
        "label": "Divulgação",
        "emoji": "📢",
        "desc": "Publicidade, redes sociais e comunicação"
    },
    "PASSAGEM AÉREA - SIGEPA": {
        "label": "Passagens Aéreas",
        "emoji": "✈️",
        "desc": "Bilhetes de avião para viagens oficiais"
    },
    "PASSAGEM AÉREA - RPA": {
        "label": "Passagens Aéreas",
        "emoji": "✈️",
        "desc": "Bilhetes de avião para viagens oficiais"
    },
    "PASSAGEM AÉREA - REEMBOLSO": {
        "label": "Reembolso Passagens",
        "emoji": "✈️",
        "desc": "Reembolso de passagens aéreas"
    },
    "TELEFONIA": {
        "label": "Telefonia",
        "emoji": "📱",
        "desc": "Contas de telefone fixo e celular"
    },
    "SERVIÇOS POSTAIS": {
        "label": "Correios",
        "emoji": "📬",
        "desc": "Envio de correspondências e malotes"
    },
    "HOSPEDAGEM ,EXCETO DO PARLAMENTAR NO DISTRITO FEDERAL.": {
        "label": "Hospedagem",
        "emoji": "🏨",
        "desc": "Hotéis e pousadas em viagens oficiais"
    },
    "LOCAÇÃO OU FRETAMENTO DE VEÍCULOS AUTOMOTORES": {
        "label": "Locação de Veículos",
        "emoji": "🚗",
        "desc": "Aluguel de carros para uso parlamentar"
    },
    "LOCAÇÃO OU FRETAMENTO DE AERONAVES": {
        "label": "Fretamento de Aeronaves",
        "emoji": "🛩️",
        "desc": "Aluguel de jatos e helicópteros particulares"
    },
    "SERVIÇO DE TÁXI, PEDÁGIO E ESTACIONAMENTO": {
        "label": "Táxi e Pedágios",
        "emoji": "🚕",
        "desc": "Corridas de táxi, pedágios e estacionamentos"
    },
    "SERVIÇO DE SEGURANÇA PRESTADO POR EMPRESA ESPECIALIZADA.": {
        "label": "Segurança",
        "emoji": "🛡️",
        "desc": "Serviços de segurança privada"
    },
    "ALIMENTAÇÃO DO PARLAMENTAR": {
        "label": "Alimentação",
        "emoji": "🍽️",
        "desc": "Refeições durante atividade parlamentar"
    },
    "ASSINATURA DE PUBLICAÇÕES": {
        "label": "Assinaturas",
        "emoji": "📰",
        "desc": "Jornais, revistas e publicações"
    },
    "FORNECIMENTO DE ALIMENTAÇÃO DO PARLAMENTAR": {
        "label": "Alimentação",
        "emoji": "🍽️",
        "desc": "Refeições durante atividade parlamentar"
    },
    "PARTICIPAÇÃO EM CURSO, PALESTRA OU EVENTO SIMILAR": {
        "label": "Cursos e Eventos",
        "emoji": "🎓",
        "desc": "Participação em eventos e capacitações"
    },
}

def get_categoria_info(tipo_despesa: str) -> dict:
    """Retorna informações amigáveis sobre uma categoria de despesa."""
    info = CATEGORIA_LABELS.get(tipo_despesa, {})
    if not info:
        # Tentar match parcial
        tipo_upper = tipo_despesa.upper()
        if "PASSAGEM" in tipo_upper or "AÉREA" in tipo_upper:
            return {"label": "Passagens", "emoji": "✈️", "desc": "Viagens aéreas"}
        elif "COMBUSTÍVEL" in tipo_upper or "COMBUSTÍVEIS" in tipo_upper:
            return {"label": "Combustível", "emoji": "⛽", "desc": "Abastecimento de veículos"}
        elif "HOSPEDAGEM" in tipo_upper or "HOTEL" in tipo_upper:
            return {"label": "Hospedagem", "emoji": "🏨", "desc": "Acomodação em viagens"}
        elif "VEÍCULO" in tipo_upper or "LOCAÇÃO" in tipo_upper:
            return {"label": "Veículos", "emoji": "🚗", "desc": "Locação de veículos"}
        elif "TELEFON" in tipo_upper:
            return {"label": "Telefonia", "emoji": "📱", "desc": "Comunicação telefônica"}
        elif "ESCRITÓRIO" in tipo_upper or "MANUTENÇÃO" in tipo_upper:
            return {"label": "Escritório", "emoji": "🏢", "desc": "Manutenção de escritório"}
        elif "DIVULGAÇÃO" in tipo_upper or "PUBLICIDADE" in tipo_upper:
            return {"label": "Divulgação", "emoji": "📢", "desc": "Comunicação e mídia"}
        elif "ALIMENTAÇÃO" in tipo_upper or "REFEIÇÃO" in tipo_upper:
            return {"label": "Alimentação", "emoji": "🍽️", "desc": "Refeições"}
        elif "CONSULTORIA" in tipo_upper or "PESQUISA" in tipo_upper:
            return {"label": "Consultorias", "emoji": "📊", "desc": "Assessoria técnica"}
        elif "SEGURANÇA" in tipo_upper:
            return {"label": "Segurança", "emoji": "🛡️", "desc": "Serviços de proteção"}
        else:
            # Default
            return {"label": tipo_despesa[:20], "emoji": "💰", "desc": tipo_despesa}
    return info


def log(message: str):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{timestamp}] {message}")


def parse_currency(value: str) -> float:
    """Parse Brazilian currency string to float."""
    if not value:
        return 0.0
    try:
        # Remove "R$", spaces, and handle Brazilian format (1.234,56)
        clean = str(value).replace('R$', '').replace(' ', '').strip()
        # Replace thousand separator (.) and decimal separator (,)
        clean = clean.replace('.', '').replace(',', '.')
        return float(clean)
    except:
        return 0.0


def normalize_text(text: str) -> str:
    if not text:
        return ""
    text = unicodedata.normalize('NFKD', str(text))
    text = text.encode('ASCII', 'ignore').decode('ASCII')
    # Remove punctuation for better matching
    text = ''.join(c for c in text if c.isalnum() or c.isspace())
    return ' '.join(text.upper().split())  # Normalize whitespace too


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

    # Graph data
    CACHE["graph"] = load_most_recent_json(DATA_DIR / "graph", "graph_*.json")
    # Index graph nodes by id
    CACHE["graph_nodes_by_id"] = {}
    for node in CACHE.get("graph", {}).get("nodes", []):
        CACHE["graph_nodes_by_id"][node.get("id", "")] = node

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

    # Calcula médias por UF (se módulo disponível)
    if EXPLAINABILITY_AVAILABLE:
        log("Calculando médias por UF...")
        CACHE["medias_por_uf"] = calcular_medias_por_uf(CACHE["despesas"], CACHE["parlamentares_by_id"])

    # Index despesas por fornecedor
    CACHE["despesas_by_fornecedor"] = defaultdict(list)
    for d in CACHE["despesas"]:
        cnpj = d.get("cnpjCpfFornecedor", "")
        if cnpj:
            CACHE["despesas_by_fornecedor"][cnpj].append(d)

    # Load enriched emenda data (beneficiaries, documents) if available
    emendas_detalhadas_path = DATA_DIR / "raw" / "transparencia" / "emendas_detalhadas"
    CACHE["emendas_detalhadas"] = {}
    if emendas_detalhadas_path.exists():
        for f in emendas_detalhadas_path.glob("emenda_*.json"):
            try:
                with open(f, 'r', encoding='utf-8') as fp:
                    data = json.load(fp)
                    codigo = data.get('codigo', f.stem.replace('emenda_', ''))
                    CACHE["emendas_detalhadas"][codigo] = data
            except:
                pass
        log(f"Loaded {len(CACHE['emendas_detalhadas'])} detailed emendas")

    # Also load from scraped emendas (Playwright scraper output)
    emendas_scraped_path = DATA_DIR / "raw" / "transparencia" / "emendas_detalhes"
    if emendas_scraped_path.exists():
        scraped_count = 0
        for f in emendas_scraped_path.glob("emenda_*_detalhe.json"):
            try:
                with open(f, 'r', encoding='utf-8') as fp:
                    data = json.load(fp)
                    codigo = data.get('codigo_emenda', f.stem.replace('emenda_', '').replace('_detalhe', ''))

                    # Skip if already loaded from emendas_detalhadas
                    if codigo in CACHE["emendas_detalhadas"]:
                        continue

                    # Transform scraped data to expected format
                    docs = data.get('documentos', [])
                    info = data.get('info_basica', {})

                    # Extract favorecidos from documents
                    favorecidos = {}
                    for doc in docs:
                        fav_raw = doc.get('Favorecido', '')
                        if not fav_raw or 'Nenhum registro' in fav_raw:
                            continue

                        # Parse "CNPJ - NOME" format
                        parts = fav_raw.split(' - ', 1)
                        cnpj = parts[0].strip() if parts else ''
                        nome = parts[1].strip() if len(parts) > 1 else fav_raw

                        valor_str = doc.get('Valor (R$)', '0')
                        valor = parse_currency(valor_str) if valor_str else 0

                        if cnpj not in favorecidos:
                            favorecidos[cnpj] = {
                                'cpf_cnpj': cnpj,
                                'nome': nome,
                                'valor_total': 0,
                                'num_docs': 0,
                                'fases': {}
                            }

                        favorecidos[cnpj]['valor_total'] += valor
                        favorecidos[cnpj]['num_docs'] += 1

                        fase = doc.get('Fase', 'Desconhecido')
                        if fase not in favorecidos[cnpj]['fases']:
                            favorecidos[cnpj]['fases'][fase] = {'valor': 0, 'count': 0}
                        favorecidos[cnpj]['fases'][fase]['valor'] += valor
                        favorecidos[cnpj]['fases'][fase]['count'] += 1

                    # Build money flow data
                    autor = info.get('Autor/Emenda', info.get('autor', 'Parlamentar'))
                    fluxo_dinheiro = []
                    for cnpj, fav in favorecidos.items():
                        fluxo_dinheiro.append({
                            'de': autor,
                            'para': fav['nome'],
                            'valor': fav['valor_total'],
                            'tipo': 'emenda',
                            'cnpj': cnpj
                        })

                    # Store in cache
                    CACHE["emendas_detalhadas"][codigo] = {
                        'codigo': codigo,
                        'documentos': docs,
                        'favorecidos': list(favorecidos.values()),
                        'fluxo_dinheiro': fluxo_dinheiro,
                        'info_basica': info,
                        'data_extracao': data.get('scraped_at'),
                        'total_empenhado': parse_currency(info.get('Valor da Emenda (Empenhado)', info.get('Valor da Emenda Empenhado', '0'))),
                        'total_liquidado': parse_currency(info.get('Valor da Emenda (Liquidado)', info.get('Valor da Emenda Liquidado', '0'))),
                        'total_pago': parse_currency(info.get('Valor da Emenda (Pago)', info.get('Valor da Emenda Pago', '0')))
                    }
                    scraped_count += 1
            except Exception as e:
                log(f"Error loading scraped emenda {f}: {e}")
        if scraped_count > 0:
            log(f"Loaded {scraped_count} scraped emendas from Playwright")

    # Load enriched emenda summary if available
    emendas_by_author_path = DATA_DIR / "curated" / "emendas_by_author.json"
    if emendas_by_author_path.exists():
        try:
            with open(emendas_by_author_path, 'r', encoding='utf-8') as f:
                CACHE["emendas_enriched_by_author"] = json.load(f)
            log(f"Loaded enriched emendas for {len(CACHE.get('emendas_enriched_by_author', {}))} authors")
        except:
            CACHE["emendas_enriched_by_author"] = {}

    # Load suspicious beneficiaries if available
    suspicious_path = DATA_DIR / "curated" / "emendas_suspicious_favorecidos.json"
    if suspicious_path.exists():
        try:
            with open(suspicious_path, 'r', encoding='utf-8') as f:
                CACHE["emendas_suspicious"] = json.load(f)
            log(f"Loaded {len(CACHE.get('emendas_suspicious', []))} suspicious beneficiaries")
        except:
            CACHE["emendas_suspicious"] = []

    # Index emendas by code for quick lookup
    CACHE["emendas_by_codigo"] = {}
    for e in CACHE.get("emendas", []):
        codigo = e.get("codigoEmenda", "")
        if codigo:
            CACHE["emendas_by_codigo"][codigo] = e

    CACHE["loaded"] = True
    log(f"Dados: {len(CACHE['parlamentares'])} parlamentares, {len(CACHE['despesas'])} despesas, {len(CACHE['funcionarios'])} funcionários, {len(CACHE['emendas'])} emendas")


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


def get_despesas_fluxo_parlamentar(dep_id: str) -> dict:
    """
    Retorna despesas agrupadas por tipo com seus fornecedores.
    Estrutura para o Sankey: Parlamentar → Tipo → Fornecedor
    """
    load_data()

    despesas = CACHE["despesas_by_parlamentar"].get(dep_id, [])
    if not despesas:
        return {"tipos": [], "total": 0}

    # Agrupa por tipo, e dentro de cada tipo por fornecedor
    por_tipo = defaultdict(lambda: {
        "total": 0,
        "count": 0,
        "fornecedores": defaultdict(lambda: {"nome": "", "valor": 0, "count": 0})
    })

    for d in despesas:
        tipo = d.get("tipoDespesa", d.get("tipo", "OUTROS"))
        valor = safe_float(d.get("valorLiquido") or d.get("valorDocumento"))
        cnpj = d.get("cnpjCpfFornecedor", "")
        nome_forn = d.get("nomeFornecedor", "")

        if valor > 0:
            por_tipo[tipo]["total"] += valor
            por_tipo[tipo]["count"] += 1

            if cnpj:
                por_tipo[tipo]["fornecedores"][cnpj]["nome"] = nome_forn
                por_tipo[tipo]["fornecedores"][cnpj]["valor"] += valor
                por_tipo[tipo]["fornecedores"][cnpj]["count"] += 1

    # Converte para lista ordenada
    tipos_list = []
    for tipo, dados in por_tipo.items():
        # Ordena fornecedores por valor
        top_fornecedores = sorted(
            [{"cnpj": k, **v} for k, v in dados["fornecedores"].items()],
            key=lambda x: x["valor"],
            reverse=True
        )[:5]  # Top 5 fornecedores por tipo

        tipos_list.append({
            "tipo": tipo,
            "valor": dados["total"],
            "num_transacoes": dados["count"],
            "fornecedores": top_fornecedores,
        })

    # Ordena tipos por valor
    tipos_list.sort(key=lambda x: x["valor"], reverse=True)

    return {
        "tipos": tipos_list[:10],  # Top 10 tipos
        "total": sum(t["valor"] for t in tipos_list),
    }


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
    """Retorna emendas parlamentares do parlamentar, incluindo favorecidos quando disponíveis."""
    load_data()

    parl = CACHE["parlamentares_by_id"].get(dep_id, {})
    if not parl:
        return {"total_empenhado": 0, "total_pago": 0, "num_emendas": 0, "emendas": []}

    nome_norm = normalize_text(parl.get("nome", ""))
    emendas = CACHE["emendas_by_autor"].get(nome_norm, [])

    # Get detailed emenda data from scraped cache
    emendas_detalhadas = CACHE.get("emendas_detalhadas", {})

    emendas_list = []
    for e in emendas:
        codigo = e.get("codigoEmenda", "")
        emenda_data = {
            "codigo": codigo,
            "tipo": e.get("tipoEmenda", ""),
            "funcao": e.get("funcao", ""),
            "localidade": e.get("localidadeDoGasto", ""),
            "valor_empenhado": safe_float(e.get("valorEmpenhado")),
            "valor_pago": safe_float(e.get("valorPago")),
            "ano": e.get("ano", ""),
            "favorecidos": [],
            "tem_detalhes": False,
        }

        # Check if we have detailed data with favorecidos
        if codigo in emendas_detalhadas:
            detalhe = emendas_detalhadas[codigo]
            favorecidos = detalhe.get("favorecidos", [])
            if favorecidos:
                emenda_data["favorecidos"] = [
                    {
                        "cnpj": f.get("cpf_cnpj", ""),
                        "nome": f.get("nome", ""),
                        "valor": f.get("valor_total", 0),
                        "fases": f.get("fases", {}),
                    }
                    for f in favorecidos[:10]  # Top 10 favorecidos per emenda
                ]
                emenda_data["tem_detalhes"] = True
                emenda_data["data_extracao"] = detalhe.get("data_extracao")

        emendas_list.append(emenda_data)

    emendas_list.sort(key=lambda x: x["valor_empenhado"], reverse=True)

    # Aggregate all favorecidos for Sankey
    todos_favorecidos = {}
    for e in emendas_list:
        for f in e.get("favorecidos", []):
            cnpj = f.get("cnpj", "")
            if cnpj:
                if cnpj not in todos_favorecidos:
                    todos_favorecidos[cnpj] = {
                        "cnpj": cnpj,
                        "nome": f.get("nome", ""),
                        "valor": 0,
                        "num_emendas": 0,
                    }
                todos_favorecidos[cnpj]["valor"] += f.get("valor", 0)
                todos_favorecidos[cnpj]["num_emendas"] += 1

    top_favorecidos = sorted(todos_favorecidos.values(), key=lambda x: x["valor"], reverse=True)[:20]

    return {
        "total_empenhado": sum(e["valor_empenhado"] for e in emendas_list),
        "total_pago": sum(e["valor_pago"] for e in emendas_list),
        "num_emendas": len(emendas_list),
        "emendas": emendas_list[:20],
        "top_favorecidos": top_favorecidos,
        "num_emendas_com_detalhes": sum(1 for e in emendas_list if e.get("tem_detalhes")),
    }


def get_distribuicao_risco() -> dict:
    """Retorna histograma de distribuição de risco para TODOS os parlamentares."""
    load_data()

    precos = CACHE.get("analise_precos", {})
    suspeitos = precos.get("padrao_deputado", {}).get("top_suspeitos", [])
    suspeitos_by_id = {str(s.get("deputado_id")): s.get("score_superfaturamento", 0) for s in suspeitos}

    buckets = {
        "0-20": {"count": 0, "nivel": "low"},
        "21-40": {"count": 0, "nivel": "low"},
        "41-60": {"count": 0, "nivel": "medium"},
        "61-80": {"count": 0, "nivel": "high"},
        "81-100": {"count": 0, "nivel": "critical"},
    }

    # Calculate risk for ALL parlamentares
    for parl in CACHE.get("parlamentares", []):
        parl_id = str(parl.get("id", ""))

        # If in suspeitos list, use that score
        if parl_id in suspeitos_by_id:
            score = suspeitos_by_id[parl_id]
        else:
            # Calculate basic risk score from spending
            despesas = CACHE.get("despesas_by_parlamentar", {}).get(parl_id, [])
            total_gasto = sum(safe_float(d.get("valorLiquido", 0)) for d in despesas)

            # Simple risk calculation: higher spending = higher risk, capped at 50 for non-suspicious
            if total_gasto > 1500000:
                score = 40 + min(20, (total_gasto - 1500000) / 100000)
            elif total_gasto > 1000000:
                score = 25 + (total_gasto - 1000000) / 50000
            elif total_gasto > 500000:
                score = 10 + (total_gasto - 500000) / 50000
            elif total_gasto > 100000:
                score = 5 + (total_gasto - 100000) / 100000
            else:
                score = total_gasto / 20000  # 0-5 for low spenders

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


def get_comparacao_uf_parlamentar(dep_id: str) -> dict:
    """Retorna comparação do parlamentar com a média de seu estado."""
    load_data()

    if not EXPLAINABILITY_AVAILABLE:
        return {"error": "Módulo de explicabilidade não disponível"}

    parl = CACHE["parlamentares_by_id"].get(dep_id, {})
    if not parl:
        return {"error": "Parlamentar não encontrado"}

    uf = parl.get("siglaUf", parl.get("uf", ""))
    despesas = CACHE["despesas_by_parlamentar"].get(dep_id, [])

    comparacao = comparar_parlamentar_com_uf(
        dep_id, uf, despesas,
        CACHE.get("medias_por_uf", {}),
        CACHE.get("medias_por_tipo", {})
    )

    return {
        "parlamentar": parl.get("nome", ""),
        "uf": uf,
        "comparacoes": comparacao,
    }


def get_gabinete_detalhado(dep_id: str) -> dict:
    """Retorna análise detalhada do gabinete com salários."""
    load_data()

    parl = CACHE["parlamentares_by_id"].get(dep_id, {})
    if not parl:
        return {"error": "Parlamentar não encontrado"}

    funcionarios = [f for f in CACHE["funcionarios"]
                   if str(f.get("deputadoId")) == dep_id or str(f.get("senadorId")) == dep_id]

    if EXPLAINABILITY_AVAILABLE:
        analise = analisar_gabinete(funcionarios, parl.get("nome", ""))
        return analise
    else:
        # Fallback sem módulo
        funcionarios_com_salario = []
        for f in funcionarios:
            cargo = f.get("cargo", "")
            salario = SALARIOS_CARGO.get(cargo, 0)
            funcionarios_com_salario.append({
                **f,
                "salario_estimado": salario,
            })
        return {
            "num_funcionarios": len(funcionarios_com_salario),
            "total_salarios_estimado": sum(f["salario_estimado"] for f in funcionarios_com_salario),
            "funcionarios": funcionarios_com_salario,
        }


def get_fornecedor_detalhado(cnpj: str) -> dict:
    """Retorna análise detalhada de um fornecedor."""
    load_data()

    despesas = CACHE["despesas_by_fornecedor"].get(cnpj, [])
    if not despesas:
        return {"error": "Fornecedor não encontrado"}

    if EXPLAINABILITY_AVAILABLE:
        return analisar_fornecedor_detalhado(
            cnpj, despesas, CACHE.get("medias_por_tipo", {}), fetch_cnpj=True
        )
    else:
        # Fallback sem módulo
        total = sum(safe_float(d.get("valorLiquido") or d.get("valorDocumento")) for d in despesas)
        return {
            "cnpj": cnpj,
            "nome": despesas[0].get("nomeFornecedor", "") if despesas else "",
            "total_gasto": total,
            "num_transacoes": len(despesas),
        }


def get_cnpj_data(cnpj: str) -> dict:
    """Retorna dados de CNPJ via BrasilAPI."""
    if not EXPLAINABILITY_AVAILABLE:
        return {"error": "Módulo de explicabilidade não disponível"}

    data = fetch_cnpj_data(cnpj)
    return enrich_cnpj_data(data)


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

            const [analiseRes, doacoesRes, emendasRes, comparacaoUfRes, gabineteRes] = await Promise.all([
                fetch(API + '/api/parlamentares/' + id + '/analise'),
                fetch(API + '/api/parlamentares/' + id + '/doacoes'),
                fetch(API + '/api/parlamentares/' + id + '/emendas'),
                fetch(API + '/api/parlamentares/' + id + '/comparacao-uf'),
                fetch(API + '/api/parlamentares/' + id + '/gabinete')
            ]);

            const data = await analiseRes.json();
            const doacoes = await doacoesRes.json();
            const emendas = await emendasRes.json();
            const comparacaoUf = await comparacaoUfRes.json();
            const gabinete = await gabineteRes.json();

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

                <!-- State Comparison Section -->
                ${comparacaoUf.comparacoes?.length > 0 ? `
                    <div class="mb-6">
                        <h3 class="text-lg font-semibold mb-3 flex items-center">
                            <i class="fas fa-map-marked-alt text-green-500 mr-2"></i>
                            Comparação com ${comparacaoUf.uf || 'Estado'}
                        </h3>
                        <p class="text-sm text-gray-600 mb-3">
                            Como este parlamentar se compara com outros do mesmo estado
                        </p>
                        <div class="grid grid-cols-2 gap-3 max-h-64 overflow-y-auto">
                            ${comparacaoUf.comparacoes.slice(0, 8).map(c => `
                                <div class="p-3 bg-gray-50 rounded-lg">
                                    <p class="font-medium text-sm truncate" title="${c.tipo}">${c.tipo}</p>
                                    <div class="flex justify-between mt-1">
                                        <span class="text-xs text-gray-500">vs UF:</span>
                                        <span class="text-xs font-bold ${c.pct_vs_uf > 20 ? 'text-red-600' : c.pct_vs_uf < -20 ? 'text-green-600' : 'text-gray-600'}">
                                            ${c.pct_vs_uf !== null ? (c.pct_vs_uf > 0 ? '+' : '') + c.pct_vs_uf + '%' : 'N/A'}
                                        </span>
                                    </div>
                                    <div class="flex justify-between">
                                        <span class="text-xs text-gray-500">vs Nacional:</span>
                                        <span class="text-xs font-bold ${c.pct_vs_nacional > 20 ? 'text-red-600' : c.pct_vs_nacional < -20 ? 'text-green-600' : 'text-gray-600'}">
                                            ${c.pct_vs_nacional !== null ? (c.pct_vs_nacional > 0 ? '+' : '') + c.pct_vs_nacional + '%' : 'N/A'}
                                        </span>
                                    </div>
                                    <p class="text-xs text-gray-400 mt-1">${formatCurrencyFull(c.valor_parlamentar)}</p>
                                </div>
                            `).join('')}
                        </div>
                    </div>
                ` : ''}

                <!-- Employees Section with Salaries -->
                ${gabinete.funcionarios?.length > 0 || data.casos_nepotismo?.length > 0 ? `
                    <div class="mb-6">
                        <h3 class="text-lg font-semibold mb-3 flex items-center">
                            <i class="fas fa-users text-gray-500 mr-2"></i>
                            Gabinete (${gabinete.num_funcionarios || data.resumo?.num_funcionarios || 0} funcionários)
                        </h3>

                        ${gabinete.total_salarios_estimado ? `
                            <div class="grid grid-cols-3 gap-4 mb-4">
                                <div class="bg-indigo-50 p-3 rounded-lg text-center">
                                    <p class="text-xs text-indigo-600">Folha Mensal Estimada</p>
                                    <p class="text-lg font-bold text-indigo-700">${formatCurrencyFull(gabinete.total_salarios_estimado)}</p>
                                </div>
                                <div class="bg-indigo-50 p-3 rounded-lg text-center">
                                    <p class="text-xs text-indigo-600">Média Salarial</p>
                                    <p class="text-lg font-bold text-indigo-700">${formatCurrencyFull(gabinete.media_salario || 0)}</p>
                                </div>
                                <div class="bg-indigo-50 p-3 rounded-lg text-center">
                                    <p class="text-xs text-indigo-600">Folha Anual</p>
                                    <p class="text-lg font-bold text-indigo-700">${formatCurrencyFull((gabinete.total_salarios_estimado || 0) * 13)}</p>
                                </div>
                            </div>
                        ` : ''}

                        ${gabinete.alertas?.length > 0 ? `
                            <div class="mb-3">
                                ${gabinete.alertas.map(a => `
                                    <div class="p-2 bg-yellow-50 border-l-4 border-yellow-400 rounded mb-2">
                                        <p class="text-sm text-yellow-800"><i class="fas fa-exclamation-triangle mr-1"></i> ${a.descricao}</p>
                                    </div>
                                `).join('')}
                            </div>
                        ` : ''}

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
                                Ver lista completa com salários
                            </summary>
                            <div class="p-3 max-h-64 overflow-y-auto">
                                <table class="w-full text-sm">
                                    <thead class="bg-gray-100">
                                        <tr>
                                            <th class="text-left py-2 px-2">Nome</th>
                                            <th class="text-left py-2 px-2">Cargo</th>
                                            <th class="text-right py-2 px-2">Salário Est.</th>
                                            <th class="text-right py-2 px-2">Tempo</th>
                                        </tr>
                                    </thead>
                                    <tbody>
                                        ${(gabinete.funcionarios || data.funcionarios || []).slice(0, 20).map(f => `
                                            <tr class="border-b">
                                                <td class="py-2 px-2">${f.nome}</td>
                                                <td class="py-2 px-2 text-xs">${f.cargo || '-'}</td>
                                                <td class="py-2 px-2 text-right font-medium">
                                                    ${f.salario_estimado ? formatCurrencyFull(f.salario_estimado) : '-'}
                                                </td>
                                                <td class="py-2 px-2 text-right text-xs">
                                                    ${f.tempo_cargo_anos ? f.tempo_cargo_anos + ' anos' : '-'}
                                                </td>
                                            </tr>
                                        `).join('')}
                                    </tbody>
                                </table>
                            </div>
                        </details>
                    </div>
                ` : ''}

                <!-- Top Suppliers with Details -->
                ${data.top_fornecedores?.length > 0 ? `
                    <div>
                        <h3 class="text-lg font-semibold mb-3 flex items-center">
                            <i class="fas fa-building text-gray-500 mr-2"></i>
                            Principais Fornecedores
                            <span class="ml-2 text-xs text-gray-400">(clique para detalhes)</span>
                        </h3>
                        <div class="space-y-3">
                            ${data.top_fornecedores.slice(0, 5).map(f => `
                                <div class="p-3 bg-gray-50 rounded-lg hover:bg-gray-100 cursor-pointer" onclick="showFornecedor('${f.cnpj}')">
                                    <div class="flex justify-between items-start">
                                        <div>
                                            <p class="font-medium">${f.nome}</p>
                                            <p class="text-xs text-gray-500">CNPJ: ${f.cnpj}</p>
                                        </div>
                                        <div class="text-right">
                                            <p class="font-bold text-green-600">${formatCurrencyFull(f.valor)}</p>
                                            <p class="text-xs text-gray-500">${f.count} transações</p>
                                        </div>
                                    </div>
                                </div>
                            `).join('')}
                        </div>
                    </div>
                ` : ''}
            `;

            // Load supplier details asynchronously
            data.top_fornecedores?.slice(0, 3).forEach(async (f) => {
                if (f.cnpj && f.cnpj.length >= 11) {
                    try {
                        const res = await fetch(API + '/api/fornecedores/' + f.cnpj);
                        const details = await res.json();
                        if (details.dados_empresa?.razao_social) {
                            // Update UI with company details if available
                            console.log('Fornecedor details:', details);
                        }
                    } catch (e) { }
                }
            });
        }

        function closeModal() {
            document.getElementById('modal-detalhe').classList.add('hidden');
        }

        async function showFornecedor(cnpj) {
            const modal = document.getElementById('modal-detalhe');
            const content = document.getElementById('modal-content');

            content.innerHTML = '<div class="text-center py-8"><i class="fas fa-spinner fa-spin text-4xl text-blue-500"></i><p class="mt-2 text-gray-500">Consultando dados do CNPJ...</p></div>';
            modal.classList.remove('hidden');

            try {
                const res = await fetch(API + '/api/fornecedores/' + cnpj);
                const data = await res.json();

                const empresa = data.dados_empresa || {};
                const comparacoes = data.comparacoes_preco || [];

                content.innerHTML = `
                    <div class="flex justify-between items-start mb-6 pb-4 border-b">
                        <div>
                            <h2 class="text-2xl font-bold">${data.nome || empresa.razao_social || 'Fornecedor'}</h2>
                            <p class="text-gray-600">CNPJ: ${cnpj}</p>
                            ${empresa.nome_fantasia ? `<p class="text-sm text-gray-500">${empresa.nome_fantasia}</p>` : ''}
                        </div>
                        <button onclick="closeModal()" class="text-gray-400 hover:text-gray-600">
                            <i class="fas fa-times text-xl"></i>
                        </button>
                    </div>

                    ${empresa.razao_social ? `
                        <div class="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
                            <div class="bg-blue-50 p-3 rounded-lg">
                                <p class="text-xs text-blue-600">Idade da Empresa</p>
                                <p class="text-lg font-bold text-blue-700">${empresa.idade_anos || '?'} anos</p>
                            </div>
                            <div class="bg-green-50 p-3 rounded-lg">
                                <p class="text-xs text-green-600">Situação</p>
                                <p class="text-lg font-bold ${empresa.situacao === 'ATIVA' ? 'text-green-700' : 'text-red-700'}">${empresa.situacao || '?'}</p>
                            </div>
                            <div class="bg-purple-50 p-3 rounded-lg">
                                <p class="text-xs text-purple-600">Capital Social</p>
                                <p class="text-lg font-bold text-purple-700">${empresa.capital_social ? formatCurrencyFull(empresa.capital_social) : '?'}</p>
                            </div>
                            <div class="bg-orange-50 p-3 rounded-lg">
                                <p class="text-xs text-orange-600">Sócios</p>
                                <p class="text-lg font-bold text-orange-700">${empresa.num_socios || '?'}</p>
                            </div>
                        </div>

                        ${empresa.socios?.length > 0 ? `
                            <div class="mb-6">
                                <h3 class="text-lg font-semibold mb-3">
                                    <i class="fas fa-user-tie text-gray-500 mr-2"></i>
                                    Quadro Societário
                                </h3>
                                <div class="space-y-2">
                                    ${empresa.socios.map(s => `
                                        <div class="p-3 bg-gray-50 rounded-lg">
                                            <p class="font-medium">${s.nome}</p>
                                            <p class="text-xs text-gray-500">${s.qualificacao || 'Sócio'}</p>
                                            ${s.data_entrada ? `<p class="text-xs text-gray-400">Desde: ${s.data_entrada}</p>` : ''}
                                        </div>
                                    `).join('')}
                                </div>
                            </div>
                        ` : ''}

                        ${empresa.alertas?.length > 0 ? `
                            <div class="mb-6">
                                <h3 class="text-lg font-semibold mb-3 text-red-600">
                                    <i class="fas fa-exclamation-triangle mr-2"></i>
                                    Alertas
                                </h3>
                                <div class="space-y-2">
                                    ${empresa.alertas.map(a => `
                                        <div class="p-3 ${a.severidade === 'ALTA' ? 'bg-red-50 border-red-200' : a.severidade === 'MEDIA' ? 'bg-yellow-50 border-yellow-200' : 'bg-gray-50 border-gray-200'} border rounded-lg">
                                            <p class="font-medium">${a.tipo.replace(/_/g, ' ')}</p>
                                            <p class="text-sm text-gray-600">${a.descricao}</p>
                                        </div>
                                    `).join('')}
                                </div>
                            </div>
                        ` : ''}
                    ` : ''}

                    <div class="mb-6">
                        <h3 class="text-lg font-semibold mb-3">
                            <i class="fas fa-chart-bar text-blue-500 mr-2"></i>
                            Resumo de Transações
                        </h3>
                        <div class="grid grid-cols-3 gap-4 mb-4">
                            <div class="bg-green-50 p-3 rounded-lg text-center">
                                <p class="text-xs text-green-600">Total Recebido</p>
                                <p class="text-xl font-bold text-green-700">${formatCurrencyFull(data.total_gasto || 0)}</p>
                            </div>
                            <div class="bg-blue-50 p-3 rounded-lg text-center">
                                <p class="text-xs text-blue-600">Transações</p>
                                <p class="text-xl font-bold text-blue-700">${data.num_transacoes || 0}</p>
                            </div>
                            <div class="bg-purple-50 p-3 rounded-lg text-center">
                                <p class="text-xs text-purple-600">Parlamentares</p>
                                <p class="text-xl font-bold text-purple-700">${data.num_deputados || 0}</p>
                            </div>
                        </div>
                    </div>

                    ${comparacoes.length > 0 ? `
                        <div class="mb-6">
                            <h3 class="text-lg font-semibold mb-3">
                                <i class="fas fa-balance-scale text-orange-500 mr-2"></i>
                                Comparação com Preços de Mercado
                            </h3>
                            <p class="text-sm text-gray-500 mb-3">
                                Comparação com a média paga por outros parlamentares pelo mesmo tipo de serviço
                            </p>
                            <div class="space-y-3">
                                ${comparacoes.slice(0, 6).map(c => `
                                    <div class="p-3 ${c.acima_media ? 'bg-red-50' : 'bg-green-50'} rounded-lg">
                                        <div class="flex justify-between items-center mb-2">
                                            <span class="font-medium text-sm">${c.tipo}</span>
                                            <span class="text-sm font-bold ${c.pct_diferenca > 0 ? 'text-red-600' : 'text-green-600'}">
                                                ${c.pct_diferenca > 0 ? '+' : ''}${c.pct_diferenca}%
                                            </span>
                                        </div>
                                        <div class="grid grid-cols-2 gap-4 text-sm">
                                            <div>
                                                <span class="text-gray-500">Média cobrada:</span>
                                                <span class="font-medium ml-1">${formatCurrencyFull(c.media_transacao)}</span>
                                            </div>
                                            <div>
                                                <span class="text-gray-500">Média mercado:</span>
                                                <span class="font-medium ml-1">${formatCurrencyFull(c.media_mercado)}</span>
                                            </div>
                                        </div>
                                    </div>
                                `).join('')}
                            </div>
                        </div>
                    ` : ''}

                    ${empresa.atividade_principal ? `
                        <div class="text-sm text-gray-500 mt-4 pt-4 border-t">
                            <p><strong>Atividade:</strong> ${empresa.atividade_principal}</p>
                            ${empresa.endereco?.municipio ? `<p><strong>Local:</strong> ${empresa.endereco.municipio}/${empresa.endereco.uf}</p>` : ''}
                        </div>
                    ` : ''}
                `;
            } catch (e) {
                content.innerHTML = `
                    <div class="text-center py-8">
                        <i class="fas fa-exclamation-triangle text-4xl text-red-500"></i>
                        <p class="mt-2 text-gray-600">Erro ao carregar dados do fornecedor</p>
                        <button onclick="closeModal()" class="mt-4 px-4 py-2 bg-gray-200 rounded hover:bg-gray-300">Fechar</button>
                    </div>
                `;
            }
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
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_OPTIONS(self):
        """Handle CORS preflight requests"""
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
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

                suspeitos = CACHE.get("analise_precos", {}).get("padrao_deputado", {}).get("top_suspeitos", [])
                total_alertas = len(suspeitos)
                alertas_criticos = len([s for s in suspeitos if s.get("score_superfaturamento", 0) > 70])

                self._send_json({
                    "resumo": {
                        "valor_total": valor_despesas,
                        "total_emendas": len(CACHE["emendas"]),
                        "total_parlamentares": len(CACHE["parlamentares"]),
                        "valor_despesas": valor_despesas,
                        "total_despesas": len(CACHE["despesas"]),
                        "total_transacoes": len(CACHE["despesas"]),
                        "valor_doacoes": valor_doacoes,
                        "total_doacoes": len(CACHE["doacoes"]),
                        "total_funcionarios": len(CACHE["funcionarios"]),
                        "total_alertas": total_alertas,
                        "alertas_criticos": alertas_criticos,
                    },
                    "alertas": {
                        "total": total_alertas,
                        "criticos": alertas_criticos,
                    }
                })

            elif path == "/api/stats/distribuicao-risco":
                self._send_json(get_distribuicao_risco())

            # ===== EMENDAS DETALHADAS =====
            elif path.startswith("/api/emendas/") and "/detalhe" in path:
                # Get detailed emenda with documents and beneficiaries
                codigo = path.split("/")[3]
                load_data()

                # Get basic emenda info
                emenda = CACHE.get("emendas_by_codigo", {}).get(codigo, {})

                # Get detailed info if available
                detalhes = CACHE.get("emendas_detalhadas", {}).get(codigo, {})

                if detalhes:
                    # Merge with detailed data
                    response = {
                        **emenda,
                        "documentos": detalhes.get("documentos", []),
                        "favorecidos": detalhes.get("favorecidos", []),
                        "fluxo_dinheiro": detalhes.get("fluxo_dinheiro", []),
                        "data_extracao": detalhes.get("data_extracao"),
                    }
                elif emenda:
                    # Return basic info with suggestion to scrape
                    response = {
                        **emenda,
                        "documentos": [],
                        "favorecidos": [],
                        "fluxo_dinheiro": [],
                        "mensagem": "Dados detalhados não disponíveis. Execute scrape_emenda_docs.py para enriquecer.",
                    }
                else:
                    self._send_json({"error": "Emenda não encontrada"}, 404)
                    return

                self._send_json(response)

            elif path == "/api/emendas/suspeitos" or path.startswith("/api/emendas/suspeitos?"):
                # Return suspicious beneficiaries
                load_data()
                query = parse_qs(parsed.query)
                limit = int(query.get("limit", [50])[0])

                suspeitos = CACHE.get("emendas_suspicious", [])

                self._send_json({
                    "total": len(suspeitos),
                    "suspeitos": suspeitos[:limit]
                })

            elif path == "/api/emendas/favorecidos" or path.startswith("/api/emendas/favorecidos?"):
                # Return emenda beneficiaries grouped by CPF/CNPJ
                load_data()
                query = parse_qs(parsed.query)
                limit = int(query.get("limit", [50])[0])
                cpf_cnpj = query.get("cpf_cnpj", [None])[0]

                # Build favorecidos from enriched data or aggregate from emendas
                favorecidos = []

                if cpf_cnpj:
                    # Filter by specific CPF/CNPJ
                    cpf_cnpj_clean = re.sub(r'\D', '', cpf_cnpj)
                    for codigo, detalhes in CACHE.get("emendas_detalhadas", {}).items():
                        for fav in detalhes.get("favorecidos", []):
                            if re.sub(r'\D', '', fav.get("cpf_cnpj", "")) == cpf_cnpj_clean:
                                favorecidos.append({
                                    **fav,
                                    "emenda_codigo": codigo,
                                })
                else:
                    # Return all favorecidos
                    seen = set()
                    for codigo, detalhes in CACHE.get("emendas_detalhadas", {}).items():
                        for fav in detalhes.get("favorecidos", []):
                            cpf = fav.get("cpf_cnpj", "")
                            if cpf and cpf not in seen:
                                seen.add(cpf)
                                favorecidos.append(fav)

                self._send_json({
                    "total": len(favorecidos),
                    "favorecidos": favorecidos[:limit]
                })

            elif path == "/api/emendas/fluxo" or path.startswith("/api/emendas/fluxo?"):
                # Return money flow data for Sankey visualization
                load_data()
                query = parse_qs(parsed.query)
                autor = query.get("autor", [None])[0]
                limit = int(query.get("limit", [100])[0])

                fluxos = []

                if autor:
                    # Filter by author
                    autor_norm = normalize_text(autor)
                    for codigo, detalhes in CACHE.get("emendas_detalhadas", {}).items():
                        for fluxo in detalhes.get("fluxo_dinheiro", []):
                            if autor_norm in fluxo.get("de", ""):
                                fluxos.append(fluxo)
                else:
                    # All flows
                    for codigo, detalhes in CACHE.get("emendas_detalhadas", {}).items():
                        fluxos.extend(detalhes.get("fluxo_dinheiro", []))

                # Aggregate for Sankey
                nodes = []
                links = []
                node_ids = set()

                for fluxo in fluxos[:limit]:
                    de = fluxo.get("de", "")
                    para = fluxo.get("para", "")
                    valor = fluxo.get("valor", 0)

                    if de and para and valor > 0:
                        if de not in node_ids:
                            node_ids.add(de)
                            tipo = de.split("#")[0] if "#" in de else "OUTROS"
                            nodes.append({
                                "id": de,
                                "label": de.split("#")[1] if "#" in de else de,
                                "type": tipo,
                            })
                        if para not in node_ids:
                            node_ids.add(para)
                            tipo = para.split("#")[0] if "#" in para else "OUTROS"
                            nodes.append({
                                "id": para,
                                "label": para.split("#")[1] if "#" in para else para,
                                "type": tipo,
                            })
                        links.append({
                            "source": de,
                            "target": para,
                            "value": valor,
                        })

                self._send_json({
                    "nodes": nodes,
                    "links": links,
                    "total_fluxos": len(fluxos),
                })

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

            elif path.startswith("/api/parlamentares/") and path.endswith("/despesas-fluxo"):
                dep_id = path.split("/")[3]
                self._send_json(get_despesas_fluxo_parlamentar(dep_id))

            elif path.startswith("/api/parlamentares/") and path.endswith("/comparacao-uf"):
                dep_id = path.split("/")[3]
                self._send_json(get_comparacao_uf_parlamentar(dep_id))

            elif path.startswith("/api/parlamentares/") and path.endswith("/gabinete"):
                dep_id = path.split("/")[3]
                self._send_json(get_gabinete_detalhado(dep_id))

            elif path.startswith("/api/fornecedores/"):
                cnpj = path.split("/")[3]
                self._send_json(get_fornecedor_detalhado(cnpj))

            elif path.startswith("/api/cnpj/"):
                cnpj = path.split("/")[3]
                self._send_json(get_cnpj_data(cnpj))

            elif path == "/api/analises/geografica":
                load_data()
                self._send_json(CACHE.get("analise_geografica", {}))

            elif path == "/api/analises/funcionarios":
                load_data()
                self._send_json(CACHE.get("analise_funcionarios", {}))

            elif path == "/api/analises/precos":
                load_data()
                self._send_json(CACHE.get("analise_precos", {}))

            elif path == "/api/ranking/parlamentares" or path.startswith("/api/ranking/parlamentares?"):
                load_data()
                query = parse_qs(parsed.query)
                limit = int(query.get("limit", [50])[0])
                offset = int(query.get("offset", [0])[0])
                partido_filter = query.get("partido", [None])[0]
                uf_filter = query.get("uf", [None])[0]

                precos = CACHE.get("analise_precos", {})
                suspeitos = precos.get("padrao_deputado", {}).get("top_suspeitos", [])

                ranking_list = []
                for s in suspeitos:
                    dep_id = s.get("deputado_id", "")
                    dep = CACHE.get("parlamentares_by_id", {}).get(str(dep_id), {})
                    partido = dep.get("siglaPartido", dep.get("partido", "?"))
                    uf = dep.get("siglaUf", dep.get("uf", "?"))

                    # Apply filters
                    if partido_filter and partido != partido_filter:
                        continue
                    if uf_filter and uf != uf_filter:
                        continue

                    score = s.get("score_superfaturamento", 0)
                    ranking_list.append({
                        "id": str(dep_id),
                        "nome": dep.get("nome", f"ID {dep_id}"),
                        "partido": partido,
                        "uf": uf,
                        "risk_score": score,
                        "risk_level": "critical" if score > 80 else "high" if score > 60 else "medium" if score > 30 else "low",
                        "total_gasto": s.get("total_gasto", 0),
                        "num_alertas": len(s.get("tipos_suspeitos", [])),
                    })

                total = len(ranking_list)
                ranking = ranking_list[offset:offset+limit]

                self._send_json({
                    "total": total,
                    "offset": offset,
                    "limit": limit,
                    "ranking": ranking
                })

            elif path == "/api/ranking/empresas" or path.startswith("/api/ranking/empresas?"):
                load_data()
                query = parse_qs(parsed.query)
                limit = int(query.get("limit", [50])[0])
                offset = int(query.get("offset", [0])[0])

                # Build empresa ranking from despesas with risk analysis
                empresas = {}
                for d in CACHE.get("despesas", []):
                    cnpj = d.get("cnpjCpfFornecedor", "")
                    if len(cnpj) == 14:  # CNPJ
                        valor = safe_float(d.get("valorLiquido", 0))
                        tipo = d.get("tipoDespesa", "")
                        if cnpj not in empresas:
                            empresas[cnpj] = {
                                "cnpj": cnpj,
                                "nome": d.get("nomeFornecedor", ""),
                                "total": 0,
                                "count": 0,
                                "deputados": set(),
                                "valores": [],
                                "tipos": set(),
                            }
                        empresas[cnpj]["total"] += valor
                        empresas[cnpj]["count"] += 1
                        empresas[cnpj]["deputados"].add(d.get("deputadoId"))
                        empresas[cnpj]["valores"].append(valor)
                        if tipo:
                            empresas[cnpj]["tipos"].add(tipo)

                # Get doadores set for cross-check
                doadores_cnpj = set()
                for d in CACHE.get("doacoes", []):
                    cpf_cnpj = d.get("cpfCnpjDoador", "") or d.get("NR_CPF_CNPJ_DOADOR", "")
                    cpf_cnpj = re.sub(r'\D', '', str(cpf_cnpj))
                    if len(cpf_cnpj) == 14:
                        doadores_cnpj.add(cpf_cnpj)

                # Calculate global averages for risk scoring
                all_valores = []
                for e in empresas.values():
                    all_valores.extend(e["valores"])
                media_global = sum(all_valores) / len(all_valores) if all_valores else 0
                media_por_empresa = sum(e["total"] for e in empresas.values()) / len(empresas) if empresas else 0

                # Calculate risk score for each empresa
                for cnpj, e in empresas.items():
                    score = 0
                    alerts = []

                    # Factor 1: Volume risk (0-25 points)
                    # Companies receiving much more than average
                    if media_por_empresa > 0:
                        volume_ratio = e["total"] / media_por_empresa
                        if volume_ratio > 10:
                            score += 25
                            alerts.append("Volume 10x+ acima da média")
                        elif volume_ratio > 5:
                            score += 15
                            alerts.append("Volume 5x+ acima da média")
                        elif volume_ratio > 2:
                            score += 10

                    # Factor 2: Concentration risk (0-25 points)
                    # Companies that serve many different parliamentarians may be ok,
                    # but high value to few parliamentarians is suspicious
                    num_deps = len(e["deputados"])
                    if num_deps > 0:
                        avg_per_dep = e["total"] / num_deps
                        if num_deps == 1 and e["total"] > 500000:
                            score += 25
                            alerts.append(f"R$ {e['total']/1e6:.1f}M de um único parlamentar")
                        elif num_deps <= 3 and e["total"] > 1000000:
                            score += 20
                            alerts.append(f"Alta concentração: {num_deps} parlamentares")
                        elif avg_per_dep > 200000:
                            score += 15
                            alerts.append(f"Alto valor por parlamentar")

                    # Factor 3: Transaction size risk (0-25 points)
                    if e["valores"]:
                        avg_transaction = sum(e["valores"]) / len(e["valores"])
                        max_transaction = max(e["valores"])
                        if media_global > 0:
                            if avg_transaction > media_global * 5:
                                score += 25
                                alerts.append("Transações muito acima da média")
                            elif avg_transaction > media_global * 2:
                                score += 15
                            if max_transaction > 100000:
                                score += 5
                                alerts.append(f"Transação máx R$ {max_transaction/1e3:.0f}k")

                    # Factor 4: Doador-Fornecedor conflict (0-25 points)
                    if cnpj in doadores_cnpj:
                        score += 25
                        alerts.append("Também é doador de campanha")

                    # Normalize score to 0-100
                    e["risk_score"] = min(100, score)
                    e["risk_level"] = "critical" if score >= 70 else "high" if score >= 50 else "medium" if score >= 30 else "low"
                    e["alerts"] = alerts

                ranking = sorted(empresas.values(), key=lambda x: x["total"], reverse=True)
                total = len(ranking)
                ranking = ranking[offset:offset+limit]

                self._send_json({
                    "total": total,
                    "offset": offset,
                    "limit": limit,
                    "ranking": [{
                        "cnpj": e["cnpj"],
                        "nome": e["nome"],
                        "razao_social": e["nome"],
                        "total_recebido": e["total"],
                        "num_transacoes": e["count"],
                        "num_parlamentares": len(e["deputados"]),
                        "risk_score": e.get("risk_score", 0),
                        "risk_level": e.get("risk_level", "low"),
                        "alerts": e.get("alerts", []),
                    } for e in ranking]
                })

            elif path == "/api/search" or path.startswith("/api/search?"):
                load_data()
                query = parse_qs(parsed.query)
                q = query.get("q", [""])[0].lower()
                limit = int(query.get("limit", [20])[0])

                results = []

                # Search parlamentares
                for p in CACHE.get("parlamentares", []):
                    nome = (p.get("nome") or "").lower()
                    if q in nome:
                        results.append({
                            "type": "PARLAMENTAR",
                            "id": str(p.get("id")),
                            "nome": p.get("nome"),
                            "partido": p.get("siglaPartido"),
                            "uf": p.get("siglaUf"),
                        })

                # Search fornecedores
                seen_cnpj = set()
                for d in CACHE.get("despesas", []):
                    nome = (d.get("nomeFornecedor") or "").lower()
                    cnpj = d.get("cnpjCpfFornecedor", "")
                    if q in nome and len(cnpj) == 14 and cnpj not in seen_cnpj:
                        seen_cnpj.add(cnpj)
                        results.append({
                            "type": "EMPRESA",
                            "cnpj": cnpj,
                            "nome": d.get("nomeFornecedor"),
                            "razao_social": d.get("nomeFornecedor"),
                        })

                self._send_json({
                    "query": q,
                    "total": len(results),
                    "results": results[:limit]
                })

            elif path.startswith("/api/empresas/") and "/emendas" in path:
                cnpj = path.split("/")[3]
                load_data()
                # We don't have direct empresa-emenda relationship in current data
                # Return empty for now
                self._send_json({
                    "cnpj": cnpj,
                    "total": 0,
                    "emendas": []
                })

            elif path.startswith("/api/empresas/") and "/socios" in path:
                cnpj = path.split("/")[3]
                # Try to get socios from CNPJ lookup
                socios = []
                if EXPLAINABILITY_AVAILABLE:
                    try:
                        cnpj_data = get_cnpj_data(cnpj)
                        socios = cnpj_data.get("socios", [])
                    except:
                        pass
                self._send_json({
                    "cnpj": cnpj,
                    "total": len(socios),
                    "socios": socios
                })

            elif path.startswith("/api/empresas/") and not "/grafo" in path:
                cnpj = path.split("/")[3]
                load_data()

                # Find empresa info from despesas
                empresa_info = None
                total = 0
                count = 0
                deputados = set()
                for d in CACHE.get("despesas", []):
                    if d.get("cnpjCpfFornecedor") == cnpj:
                        if not empresa_info:
                            empresa_info = {
                                "cnpj": cnpj,
                                "razao_social": d.get("nomeFornecedor"),
                                "nome_fantasia": d.get("nomeFornecedor"),
                            }
                        total += safe_float(d.get("valorLiquido", 0))
                        count += 1
                        deputados.add(d.get("deputadoId"))

                if empresa_info:
                    empresa_info["total_recebido"] = total
                    empresa_info["num_transacoes"] = count
                    empresa_info["num_parlamentares"] = len(deputados)
                    # Try to enrich with CNPJ data
                    if EXPLAINABILITY_AVAILABLE:
                        try:
                            cnpj_data = get_cnpj_data(cnpj)
                            empresa_info["situacao"] = cnpj_data.get("situacao")
                            empresa_info["data_abertura"] = cnpj_data.get("data_abertura")
                            empresa_info["cnae_principal"] = cnpj_data.get("atividade_principal")
                            empresa_info["uf"] = cnpj_data.get("endereco", {}).get("uf")
                            empresa_info["municipio"] = cnpj_data.get("endereco", {}).get("municipio")
                        except:
                            pass
                    self._send_json(empresa_info)
                else:
                    self._send_json({"error": "Empresa não encontrada"}, 404)

            elif path.startswith("/api/parlamentares/") and "/grafo" in path:
                dep_id = path.split("/")[3]
                load_data()
                parl = CACHE.get("parlamentares_by_id", {}).get(dep_id, {})
                if not parl:
                    self._send_json({"error": "Parlamentar não encontrado"}, 404)
                else:
                    # Find related nodes in graph
                    node_id = f"PARLAMENTAR#DEP_{dep_id}"
                    graph = CACHE.get("graph", {})
                    edges = graph.get("edges", [])

                    # Get connected nodes
                    connected_ids = set()
                    relevant_edges = []
                    for edge in edges:
                        if edge.get("source") == node_id or edge.get("target") == node_id:
                            connected_ids.add(edge.get("source"))
                            connected_ids.add(edge.get("target"))
                            relevant_edges.append(edge)

                    # Build subgraph
                    nodes = []
                    node_lookup = CACHE.get("graph_nodes_by_id", {})
                    for nid in connected_ids:
                        if nid in node_lookup:
                            nodes.append(node_lookup[nid])

                    self._send_json({
                        "center": node_id,
                        "nodes": nodes[:100],  # Limit for performance
                        "edges": relevant_edges[:200]
                    })

            elif path.startswith("/api/empresas/") and "/grafo" in path:
                cnpj = path.split("/")[3]
                load_data()
                node_id = f"EMPRESA#{cnpj}"
                graph = CACHE.get("graph", {})
                edges = graph.get("edges", [])

                connected_ids = set()
                relevant_edges = []
                for edge in edges:
                    if edge.get("source") == node_id or edge.get("target") == node_id:
                        connected_ids.add(edge.get("source"))
                        connected_ids.add(edge.get("target"))
                        relevant_edges.append(edge)

                nodes = []
                node_lookup = CACHE.get("graph_nodes_by_id", {})
                for nid in connected_ids:
                    if nid in node_lookup:
                        nodes.append(node_lookup[nid])

                self._send_json({
                    "center": node_id,
                    "nodes": nodes[:100],
                    "edges": relevant_edges[:200]
                })

            elif path == "/api/grafo" or path.startswith("/api/grafo?"):
                load_data()
                query = parse_qs(parsed.query)
                entity = query.get("entity", [""])[0]

                graph = CACHE.get("graph", {})
                edges = graph.get("edges", [])

                connected_ids = set()
                relevant_edges = []
                for edge in edges:
                    if edge.get("source") == entity or edge.get("target") == entity:
                        connected_ids.add(edge.get("source"))
                        connected_ids.add(edge.get("target"))
                        relevant_edges.append(edge)

                nodes = []
                node_lookup = CACHE.get("graph_nodes_by_id", {})
                for nid in connected_ids:
                    if nid in node_lookup:
                        nodes.append(node_lookup[nid])

                self._send_json({
                    "center": entity,
                    "nodes": nodes[:100],
                    "edges": relevant_edges[:200]
                })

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
    log("PegaLadrão Dashboard v3.1 - Explicabilidade Máxima")
    log("=" * 60)
    if EXPLAINABILITY_AVAILABLE:
        log("Módulo de explicabilidade: ATIVO")
    else:
        log("Módulo de explicabilidade: INDISPONÍVEL")
    log(f"Acesse: http://localhost:{port}")
    log("=" * 60)
    server.serve_forever()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    main(args.port)

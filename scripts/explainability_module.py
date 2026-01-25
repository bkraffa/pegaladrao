#!/usr/bin/env python3
"""
Módulo de Explicabilidade - Tatu v3.1

Adiciona:
- Consulta CNPJ via BrasilAPI (gratuita)
- Comparação de gastos por UF
- Tabela de salários por cargo
- Análise detalhada de fornecedores
- Score de suspeita para emendas
"""

import json
import time
import hashlib
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import HTTPError, URLError

SCRIPT_DIR = Path(__file__).parent
PROJECT_DIR = SCRIPT_DIR.parent
DATA_DIR = PROJECT_DIR / "data"
CACHE_DIR = DATA_DIR / "cache"

# Criar diretório de cache
CACHE_DIR.mkdir(parents=True, exist_ok=True)

# ============================================================
# TABELA DE SALÁRIOS POR CARGO (Secretários Parlamentares)
# Fonte: Resolução da Câmara dos Deputados
# ============================================================

SALARIOS_CARGO = {
    # Secretários Parlamentares - Comissionados
    "SP01C": 1412.00,   # Nível 1
    "SP02C": 1695.00,   # Nível 2
    "SP03C": 2034.00,   # Nível 3
    "SP04C": 2441.00,   # Nível 4
    "SP05C": 2929.00,   # Nível 5
    "SP06C": 3515.00,   # Nível 6
    "SP07C": 4218.00,   # Nível 7
    "SP08C": 5062.00,   # Nível 8
    "SP09C": 6074.00,   # Nível 9
    "SP10C": 7289.00,   # Nível 10
    "SP11C": 8747.00,   # Nível 11
    "SP12C": 10496.00,  # Nível 12
    "SP13C": 12595.00,  # Nível 13
    "SP14C": 15114.00,  # Nível 14
    "SP15C": 18137.00,  # Nível 15
    "SP16C": 19044.00,  # Nível 16
    "SP17C": 19996.00,  # Nível 17
    "SP18C": 20996.00,  # Nível 18
    "SP19C": 22046.00,  # Nível 19
    "SP20C": 23148.00,  # Nível 20
    "SP21C": 24305.00,  # Nível 21
    "SP22C": 25520.00,  # Nível 22
    "SP23C": 26796.00,  # Nível 23
    "SP24C": 28136.00,  # Nível 24
    "SP25C": 29543.00,  # Nível 25
    # Secretários Parlamentares - Servidores
    "SP01S": 1412.00,
    "SP02S": 1695.00,
    "SP03S": 2034.00,
    "SP04S": 2441.00,
    "SP05S": 2929.00,
    "SP06S": 3515.00,
    "SP07S": 4218.00,
    "SP08S": 5062.00,
    "SP09S": 6074.00,
    "SP10S": 7289.00,
    "SP11S": 8747.00,
    "SP12S": 10496.00,
    "SP13S": 12595.00,
    "SP14S": 15114.00,
    "SP15S": 18137.00,
    "SP16S": 19044.00,
    "SP17S": 19996.00,
    "SP18S": 20996.00,
    "SP19S": 22046.00,
    "SP20S": 23148.00,
    "SP21S": 24305.00,
    "SP22S": 25520.00,
    "SP23S": 26796.00,
    "SP24S": 28136.00,
    "SP25S": 29543.00,
}


def log(message: str):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{timestamp}] {message}")


# ============================================================
# CNPJ LOOKUP - BrasilAPI
# ============================================================

def get_cache_path(cnpj: str) -> Path:
    """Retorna o caminho do arquivo de cache para um CNPJ."""
    clean_cnpj = ''.join(filter(str.isdigit, cnpj))
    return CACHE_DIR / f"cnpj_{clean_cnpj}.json"


def fetch_cnpj_data(cnpj: str, use_cache: bool = True, cache_days: int = 30) -> dict:
    """
    Busca dados de um CNPJ via BrasilAPI.

    Args:
        cnpj: CNPJ a ser consultado (com ou sem formatação)
        use_cache: Se deve usar cache local
        cache_days: Dias de validade do cache

    Returns:
        Dict com dados da empresa ou {"error": "mensagem"} em caso de erro
    """
    clean_cnpj = ''.join(filter(str.isdigit, cnpj))

    if len(clean_cnpj) != 14:
        return {"error": "CNPJ inválido", "cnpj": cnpj}

    cache_path = get_cache_path(clean_cnpj)

    # Verifica cache
    if use_cache and cache_path.exists():
        try:
            cache_data = json.load(open(cache_path))
            cache_time = datetime.fromisoformat(cache_data.get("_cache_time", "2000-01-01"))
            if datetime.now() - cache_time < timedelta(days=cache_days):
                return cache_data
        except:
            pass

    # Busca na API
    url = f"https://brasilapi.com.br/api/cnpj/v1/{clean_cnpj}"

    try:
        req = Request(url, headers={"User-Agent": "Tatu/1.0"})
        with urlopen(req, timeout=10) as response:
            data = json.loads(response.read().decode())
            data["_cache_time"] = datetime.now().isoformat()

            # Salva no cache
            if use_cache:
                json.dump(data, open(cache_path, "w"), ensure_ascii=False, indent=2)

            return data

    except HTTPError as e:
        if e.code == 404:
            return {"error": "CNPJ não encontrado", "cnpj": clean_cnpj}
        return {"error": f"Erro HTTP {e.code}", "cnpj": clean_cnpj}

    except URLError as e:
        return {"error": f"Erro de conexão: {e.reason}", "cnpj": clean_cnpj}

    except Exception as e:
        return {"error": str(e), "cnpj": clean_cnpj}


def enrich_cnpj_data(cnpj_data: dict) -> dict:
    """
    Enriquece dados de CNPJ com análise de risco.
    """
    if "error" in cnpj_data:
        return cnpj_data

    # Calcula idade da empresa
    data_abertura = cnpj_data.get("data_inicio_atividade", "")
    idade_anos = 0
    if data_abertura:
        try:
            dt = datetime.strptime(data_abertura, "%Y-%m-%d")
            idade_anos = (datetime.now() - dt).days / 365.25
        except:
            pass

    # Extrai sócios
    socios = []
    for socio in cnpj_data.get("qsa", []):
        socios.append({
            "nome": socio.get("nome_socio", ""),
            "qualificacao": socio.get("qualificacao_socio", ""),
            "data_entrada": socio.get("data_entrada_sociedade", ""),
        })

    # Análise de risco
    alertas = []
    score_risco = 0

    # Empresa muito nova (< 2 anos)
    if 0 < idade_anos < 2:
        alertas.append({
            "tipo": "EMPRESA_NOVA",
            "descricao": f"Empresa aberta há apenas {idade_anos:.1f} anos",
            "severidade": "MEDIA"
        })
        score_risco += 20

    # Situação cadastral não ativa
    situacao = cnpj_data.get("descricao_situacao_cadastral", "").upper()
    if situacao and situacao != "ATIVA":
        alertas.append({
            "tipo": "SITUACAO_IRREGULAR",
            "descricao": f"Situação cadastral: {situacao}",
            "severidade": "ALTA"
        })
        score_risco += 40

    # Capital social muito baixo para contratos grandes
    capital = cnpj_data.get("capital_social", 0)
    if capital and capital < 10000:
        alertas.append({
            "tipo": "CAPITAL_BAIXO",
            "descricao": f"Capital social de apenas R$ {capital:,.2f}",
            "severidade": "BAIXA"
        })
        score_risco += 10

    # Único sócio
    if len(socios) == 1:
        alertas.append({
            "tipo": "SOCIO_UNICO",
            "descricao": "Empresa tem apenas um sócio",
            "severidade": "BAIXA"
        })
        score_risco += 5

    return {
        "cnpj": cnpj_data.get("cnpj", ""),
        "razao_social": cnpj_data.get("razao_social", ""),
        "nome_fantasia": cnpj_data.get("nome_fantasia", ""),
        "data_abertura": data_abertura,
        "idade_anos": round(idade_anos, 1),
        "situacao": situacao,
        "capital_social": capital,
        "porte": cnpj_data.get("porte", ""),
        "natureza_juridica": cnpj_data.get("natureza_juridica", ""),
        "atividade_principal": cnpj_data.get("cnae_fiscal_descricao", ""),
        "endereco": {
            "logradouro": cnpj_data.get("logradouro", ""),
            "municipio": cnpj_data.get("municipio", ""),
            "uf": cnpj_data.get("uf", ""),
        },
        "socios": socios,
        "num_socios": len(socios),
        "alertas": alertas,
        "score_risco": min(100, score_risco),
    }


# ============================================================
# COMPARAÇÃO POR UF
# ============================================================

def calcular_medias_por_uf(despesas: list, parlamentares_by_id: dict) -> dict:
    """
    Calcula médias de despesa por tipo e por UF.

    Returns:
        Dict no formato: {uf: {tipo_despesa: {media, mediana, total, count, deputados}}}
    """
    from statistics import median

    # Agrupa valores por UF e tipo
    dados_uf_tipo = defaultdict(lambda: defaultdict(lambda: {"valores": [], "deputados": set()}))

    for d in despesas:
        dep_id = str(d.get("deputadoId", d.get("senadorId", "")))
        tipo = d.get("tipoDespesa", d.get("tipo", "OUTROS"))
        valor = d.get("valorLiquido") or d.get("valorDocumento") or 0

        if isinstance(valor, str):
            try:
                valor = float(valor.replace(".", "").replace(",", "."))
            except:
                valor = 0

        if valor <= 0 or not dep_id:
            continue

        # Busca UF do parlamentar
        parl = parlamentares_by_id.get(dep_id, {})
        uf = parl.get("siglaUf", parl.get("uf", ""))

        if not uf:
            continue

        dados_uf_tipo[uf][tipo]["valores"].append(valor)
        dados_uf_tipo[uf][tipo]["deputados"].add(dep_id)

    # Calcula estatísticas
    medias = {}
    for uf, tipos in dados_uf_tipo.items():
        medias[uf] = {}
        for tipo, dados in tipos.items():
            valores = dados["valores"]
            if valores:
                medias[uf][tipo] = {
                    "media": sum(valores) / len(valores),
                    "mediana": median(valores),
                    "total": sum(valores),
                    "count": len(valores),
                    "num_deputados": len(dados["deputados"]),
                    "media_por_deputado": sum(valores) / len(dados["deputados"]) if dados["deputados"] else 0,
                }

    return medias


def comparar_parlamentar_com_uf(dep_id: str, uf: str, despesas_parlamentar: list,
                                 medias_uf: dict, medias_geral: dict) -> list:
    """
    Compara gastos de um parlamentar com a média de seu estado.

    Returns:
        Lista de comparações por tipo de despesa
    """
    # Agrupa despesas do parlamentar por tipo
    gastos_tipo = defaultdict(lambda: {"total": 0, "count": 0})
    for d in despesas_parlamentar:
        tipo = d.get("tipoDespesa", d.get("tipo", "OUTROS"))
        valor = d.get("valorLiquido") or d.get("valorDocumento") or 0
        if isinstance(valor, str):
            try:
                valor = float(valor.replace(".", "").replace(",", "."))
            except:
                valor = 0
        if valor > 0:
            gastos_tipo[tipo]["total"] += valor
            gastos_tipo[tipo]["count"] += 1

    comparacoes = []
    medias_estado = medias_uf.get(uf, {})

    for tipo, dados in gastos_tipo.items():
        valor_parlamentar = dados["total"]

        # Média do estado
        media_uf = medias_estado.get(tipo, {}).get("media_por_deputado", 0)

        # Média nacional
        media_nacional = medias_geral.get(tipo, {}).get("media_total", 0)

        if media_uf > 0 or media_nacional > 0:
            pct_vs_uf = ((valor_parlamentar - media_uf) / media_uf * 100) if media_uf > 0 else None
            pct_vs_nacional = ((valor_parlamentar - media_nacional) / media_nacional * 100) if media_nacional > 0 else None

            comparacoes.append({
                "tipo": tipo,
                "valor_parlamentar": valor_parlamentar,
                "num_transacoes": dados["count"],
                "media_uf": media_uf,
                "media_nacional": media_nacional,
                "pct_vs_uf": round(pct_vs_uf, 1) if pct_vs_uf else None,
                "pct_vs_nacional": round(pct_vs_nacional, 1) if pct_vs_nacional else None,
                "uf": uf,
            })

    # Ordena por maior desvio
    comparacoes.sort(key=lambda x: abs(x["pct_vs_uf"] or 0), reverse=True)
    return comparacoes


# ============================================================
# ANÁLISE DE FUNCIONÁRIOS
# ============================================================

def enriquecer_funcionario(funcionario: dict) -> dict:
    """
    Enriquece dados de funcionário com salário estimado e análise.
    """
    cargo = funcionario.get("cargo", "")
    salario = SALARIOS_CARGO.get(cargo, 0)

    # Extrai nível do cargo
    nivel = 0
    if cargo.startswith("SP") and len(cargo) >= 4:
        try:
            nivel = int(cargo[2:4])
        except:
            pass

    # Data de nomeação
    data_nomeacao = funcionario.get("dataNomeacao", "")
    tempo_cargo_anos = 0
    if data_nomeacao:
        try:
            dt = datetime.strptime(data_nomeacao[:10], "%Y-%m-%d")
            tempo_cargo_anos = (datetime.now() - dt).days / 365.25
        except:
            pass

    return {
        **funcionario,
        "salario_estimado": salario,
        "nivel_cargo": nivel,
        "tempo_cargo_anos": round(tempo_cargo_anos, 1),
        "tipo_cargo": "Comissionado" if cargo.endswith("C") else "Servidor" if cargo.endswith("S") else "Outro",
    }


def analisar_gabinete(funcionarios: list, nome_parlamentar: str) -> dict:
    """
    Analisa o gabinete de um parlamentar.
    """
    funcionarios_enriquecidos = [enriquecer_funcionario(f) for f in funcionarios]

    total_salarios = sum(f.get("salario_estimado", 0) for f in funcionarios_enriquecidos)
    media_salario = total_salarios / len(funcionarios_enriquecidos) if funcionarios_enriquecidos else 0

    # Distribuição por nível
    niveis = defaultdict(int)
    for f in funcionarios_enriquecidos:
        nivel = f.get("nivel_cargo", 0)
        if nivel > 0:
            faixa = "1-5" if nivel <= 5 else "6-10" if nivel <= 10 else "11-15" if nivel <= 15 else "16-20" if nivel <= 20 else "21-25"
            niveis[faixa] += 1

    # Alertas
    alertas = []

    # Muitos funcionários em cargos altos
    altos = sum(1 for f in funcionarios_enriquecidos if f.get("nivel_cargo", 0) >= 20)
    if altos >= 3:
        alertas.append({
            "tipo": "MUITOS_CARGOS_ALTOS",
            "descricao": f"{altos} funcionários em cargos de nível 20+",
            "severidade": "MEDIA"
        })

    # Funcionários muito recentes
    recentes = sum(1 for f in funcionarios_enriquecidos if 0 < f.get("tempo_cargo_anos", 99) < 0.5)
    if recentes >= 3:
        alertas.append({
            "tipo": "MUITAS_NOMEACOES_RECENTES",
            "descricao": f"{recentes} funcionários nomeados há menos de 6 meses",
            "severidade": "BAIXA"
        })

    return {
        "num_funcionarios": len(funcionarios_enriquecidos),
        "total_salarios_estimado": total_salarios,
        "media_salario": round(media_salario, 2),
        "distribuicao_niveis": dict(niveis),
        "alertas": alertas,
        "funcionarios": funcionarios_enriquecidos,
    }


# ============================================================
# ANÁLISE DE EMENDAS
# ============================================================

def analisar_emenda(emenda: dict, cnpj_cache: dict = None) -> dict:
    """
    Analisa uma emenda e calcula score de suspeita.
    """
    score_suspeita = 0
    alertas = []

    tipo = emenda.get("tipoEmenda", "")
    valor_empenhado = emenda.get("valorEmpenhado", 0)
    valor_pago = emenda.get("valorPago", 0)

    if isinstance(valor_empenhado, str):
        try:
            valor_empenhado = float(valor_empenhado.replace(".", "").replace(",", "."))
        except:
            valor_empenhado = 0

    if isinstance(valor_pago, str):
        try:
            valor_pago = float(valor_pago.replace(".", "").replace(",", "."))
        except:
            valor_pago = 0

    # Emenda de transferência especial (menos transparência)
    if "Especial" in tipo:
        alertas.append({
            "tipo": "TRANSFERENCIA_ESPECIAL",
            "descricao": "Emenda de transferência especial - menor rastreabilidade",
            "severidade": "MEDIA"
        })
        score_suspeita += 15

    # Valor muito alto
    if valor_empenhado > 10_000_000:
        alertas.append({
            "tipo": "VALOR_ALTO",
            "descricao": f"Valor acima de R$ 10 milhões",
            "severidade": "BAIXA"
        })
        score_suspeita += 10

    # Pagamento muito rápido (100% pago)
    if valor_empenhado > 0 and valor_pago >= valor_empenhado:
        alertas.append({
            "tipo": "PAGAMENTO_INTEGRAL",
            "descricao": "Emenda com pagamento integral realizado",
            "severidade": "BAIXA"
        })
        score_suspeita += 5

    return {
        **emenda,
        "valor_empenhado_num": valor_empenhado,
        "valor_pago_num": valor_pago,
        "pct_pago": (valor_pago / valor_empenhado * 100) if valor_empenhado > 0 else 0,
        "score_suspeita": min(100, score_suspeita),
        "alertas": alertas,
    }


# ============================================================
# ANÁLISE DE FORNECEDORES
# ============================================================

def analisar_fornecedor_detalhado(cnpj: str, despesas_fornecedor: list,
                                   medias_tipo: dict, fetch_cnpj: bool = True) -> dict:
    """
    Análise detalhada de um fornecedor.
    """
    # Agrupa despesas por tipo
    gastos_tipo = defaultdict(lambda: {"total": 0, "count": 0, "valores": []})
    deputados = set()

    for d in despesas_fornecedor:
        tipo = d.get("tipoDespesa", d.get("tipo", "OUTROS"))
        valor = d.get("valorLiquido") or d.get("valorDocumento") or 0
        if isinstance(valor, str):
            try:
                valor = float(valor.replace(".", "").replace(",", "."))
            except:
                valor = 0

        if valor > 0:
            gastos_tipo[tipo]["total"] += valor
            gastos_tipo[tipo]["count"] += 1
            gastos_tipo[tipo]["valores"].append(valor)
            dep_id = str(d.get("deputadoId", d.get("senadorId", "")))
            if dep_id:
                deputados.add(dep_id)

    # Comparação com médias de mercado
    comparacoes = []
    for tipo, dados in gastos_tipo.items():
        media_mercado = medias_tipo.get(tipo, {}).get("media_transacao", 0)
        media_fornecedor = dados["total"] / dados["count"] if dados["count"] > 0 else 0

        if media_mercado > 0:
            pct_diferenca = ((media_fornecedor - media_mercado) / media_mercado) * 100
            comparacoes.append({
                "tipo": tipo,
                "valor_total": dados["total"],
                "num_transacoes": dados["count"],
                "media_transacao": round(media_fornecedor, 2),
                "media_mercado": round(media_mercado, 2),
                "pct_diferenca": round(pct_diferenca, 1),
                "acima_media": pct_diferenca > 20,
            })

    comparacoes.sort(key=lambda x: x["pct_diferenca"], reverse=True)

    # Busca dados do CNPJ
    dados_cnpj = {}
    if fetch_cnpj and cnpj and len(cnpj) >= 14:
        dados_cnpj = enrich_cnpj_data(fetch_cnpj_data(cnpj))

    total_gasto = sum(d["total"] for d in gastos_tipo.values())

    # Score de risco
    score_risco = 0
    alertas = []

    # Preços acima da média
    tipos_acima = [c for c in comparacoes if c.get("acima_media")]
    if tipos_acima:
        score_risco += min(40, len(tipos_acima) * 15)
        alertas.append({
            "tipo": "PRECOS_ACIMA_MEDIA",
            "descricao": f"{len(tipos_acima)} tipo(s) de despesa com preço acima da média",
            "severidade": "MEDIA" if len(tipos_acima) < 3 else "ALTA"
        })

    # Concentração em poucos deputados
    if len(deputados) == 1 and total_gasto > 100000:
        score_risco += 20
        alertas.append({
            "tipo": "FORNECEDOR_EXCLUSIVO",
            "descricao": "Fornecedor atende apenas 1 parlamentar com valor alto",
            "severidade": "MEDIA"
        })

    # Adiciona alertas do CNPJ
    if dados_cnpj.get("alertas"):
        alertas.extend(dados_cnpj["alertas"])
        score_risco += dados_cnpj.get("score_risco", 0)

    return {
        "cnpj": cnpj,
        "nome": despesas_fornecedor[0].get("nomeFornecedor", "") if despesas_fornecedor else "",
        "total_gasto": total_gasto,
        "num_transacoes": sum(d["count"] for d in gastos_tipo.values()),
        "num_deputados": len(deputados),
        "gastos_por_tipo": dict(gastos_tipo),
        "comparacoes_preco": comparacoes,
        "dados_empresa": dados_cnpj,
        "alertas": alertas,
        "score_risco": min(100, score_risco),
    }


# ============================================================
# FUNÇÕES DE INTEGRAÇÃO
# ============================================================

def gerar_relatorio_explicabilidade(dep_id: str, cache: dict) -> dict:
    """
    Gera relatório completo de explicabilidade para um parlamentar.
    """
    parlamentar = cache.get("parlamentares_by_id", {}).get(dep_id, {})
    if not parlamentar:
        return {"error": "Parlamentar não encontrado"}

    nome = parlamentar.get("nome", "")
    uf = parlamentar.get("siglaUf", parlamentar.get("uf", ""))

    # Despesas
    despesas = cache.get("despesas_by_parlamentar", {}).get(dep_id, [])

    # Funcionários
    funcionarios = [f for f in cache.get("funcionarios", [])
                   if str(f.get("deputadoId")) == dep_id]

    # Comparação por UF
    medias_uf = cache.get("medias_por_uf", {})
    medias_geral = cache.get("medias_por_tipo", {})
    comparacao_uf = comparar_parlamentar_com_uf(dep_id, uf, despesas, medias_uf, medias_geral)

    # Análise de gabinete
    analise_gabinete = analisar_gabinete(funcionarios, nome)

    # Top fornecedores com análise
    fornecedores_map = defaultdict(list)
    for d in despesas:
        cnpj = d.get("cnpjCpfFornecedor", "")
        if cnpj:
            fornecedores_map[cnpj].append(d)

    top_fornecedores = []
    for cnpj, desp in sorted(fornecedores_map.items(),
                              key=lambda x: sum(d.get("valorLiquido", 0) or 0 for d in x[1]),
                              reverse=True)[:5]:
        # Limita fetch de CNPJ para não sobrecarregar API
        analise = analisar_fornecedor_detalhado(cnpj, desp, medias_geral, fetch_cnpj=True)
        top_fornecedores.append(analise)
        time.sleep(0.5)  # Rate limiting

    return {
        "parlamentar": {
            "id": dep_id,
            "nome": nome,
            "uf": uf,
            "partido": parlamentar.get("siglaPartido", parlamentar.get("partido", "")),
        },
        "comparacao_uf": comparacao_uf,
        "gabinete": analise_gabinete,
        "fornecedores_detalhados": top_fornecedores,
    }


# ============================================================
# CLI
# ============================================================

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Módulo de Explicabilidade PegaLadrão")
    parser.add_argument("--cnpj", help="Consultar CNPJ específico")
    parser.add_argument("--test", action="store_true", help="Executa testes")
    args = parser.parse_args()

    if args.cnpj:
        log(f"Consultando CNPJ: {args.cnpj}")
        data = fetch_cnpj_data(args.cnpj)
        enriched = enrich_cnpj_data(data)
        print(json.dumps(enriched, indent=2, ensure_ascii=False))

    elif args.test:
        log("Executando testes...")

        # Teste CNPJ
        log("Teste 1: Consulta CNPJ")
        data = fetch_cnpj_data("29481275000176")
        enriched = enrich_cnpj_data(data)
        print(f"  Razão Social: {enriched.get('razao_social')}")
        print(f"  Idade: {enriched.get('idade_anos')} anos")
        print(f"  Sócios: {enriched.get('num_socios')}")
        print(f"  Score Risco: {enriched.get('score_risco')}")

        # Teste salário
        log("Teste 2: Tabela de salários")
        print(f"  SP05C: R$ {SALARIOS_CARGO.get('SP05C'):,.2f}")
        print(f"  SP15C: R$ {SALARIOS_CARGO.get('SP15C'):,.2f}")
        print(f"  SP25C: R$ {SALARIOS_CARGO.get('SP25C'):,.2f}")

        log("Testes concluídos!")

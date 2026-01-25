#!/usr/bin/env python3
"""
Dashboard Web Local para o PegaLadrão.

Servidor completo que serve tanto a API quanto uma interface web interativa.
Não requer Node.js - usa apenas Python padrão.
"""

import json
import re
import unicodedata
from collections import defaultdict
from datetime import datetime
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse, parse_qs

# Paths
SCRIPT_DIR = Path(__file__).parent
PROJECT_DIR = SCRIPT_DIR.parent
DATA_DIR = PROJECT_DIR / "data"

# Cache global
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
    data = []
    if dir_path.exists():
        for f in dir_path.glob("*.json"):
            try:
                data.extend(json.load(open(f)))
            except:
                pass
    return data


def load_most_recent_json(dir_path: Path, pattern: str = "*.json") -> dict:
    if not dir_path.exists():
        return {}
    files = sorted(dir_path.glob(pattern), key=lambda x: x.stat().st_mtime, reverse=True)
    if files:
        return json.load(open(files[0]))
    return {}


def load_data():
    if CACHE.get("loaded"):
        return

    log("Carregando dados...")

    CACHE["parlamentares"] = load_all_json(DATA_DIR / "raw" / "camara" / "deputados")
    CACHE["parlamentares"].extend(load_all_json(DATA_DIR / "raw" / "senado" / "senadores"))

    CACHE["parlamentares_by_id"] = {}
    for p in CACHE["parlamentares"]:
        pid = str(p.get("id", ""))
        if pid:
            CACHE["parlamentares_by_id"][pid] = p

    CACHE["emendas"] = load_all_json(DATA_DIR / "raw" / "transparencia" / "emendas")
    if not CACHE["emendas"]:
        CACHE["emendas"] = load_all_json(DATA_DIR / "processed" / "emendas")

    CACHE["despesas"] = load_all_json(DATA_DIR / "raw" / "camara" / "despesas")
    if not CACHE["despesas"]:
        CACHE["despesas"] = load_all_json(DATA_DIR / "processed" / "despesas")

    CACHE["doacoes"] = load_all_json(DATA_DIR / "raw" / "tse" / "doacoes")

    CACHE["analise_precos"] = load_most_recent_json(DATA_DIR / "curated", "analise_precos_*.json")
    CACHE["analise_rede"] = load_most_recent_json(DATA_DIR / "curated", "analise_rede_*.json")
    CACHE["analise_doacoes"] = load_most_recent_json(DATA_DIR / "curated", "analise_doacoes_*.json")
    CACHE["grafo"] = load_most_recent_json(DATA_DIR / "graph")

    CACHE["fornecedores"] = {}
    for d in CACHE["despesas"]:
        cnpj = d.get("cnpjCpfFornecedor", "")
        nome = d.get("nomeFornecedor", "")
        if cnpj and cnpj not in CACHE["fornecedores"]:
            CACHE["fornecedores"][cnpj] = {"cnpj": cnpj, "nome": nome, "tipo": "PF" if len(cnpj) == 11 else "PJ"}

    CACHE["loaded"] = True
    log(f"Dados carregados: {len(CACHE['parlamentares'])} parlamentares, {len(CACHE['emendas'])} emendas, {len(CACHE['despesas'])} despesas, {len(CACHE['doacoes'])} doações")


# HTML Templates
def get_html_template():
    return '''<!DOCTYPE html>
<html lang="pt-BR">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>PegaLadrão - Dashboard</title>
    <script src="https://cdn.tailwindcss.com"></script>
    <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
    <style>
        .card { @apply bg-white rounded-lg shadow-md p-6; }
        .badge-critical { @apply bg-red-100 text-red-800 px-2 py-1 rounded-full text-sm font-medium; }
        .badge-high { @apply bg-orange-100 text-orange-800 px-2 py-1 rounded-full text-sm font-medium; }
        .badge-medium { @apply bg-yellow-100 text-yellow-800 px-2 py-1 rounded-full text-sm font-medium; }
        .badge-low { @apply bg-green-100 text-green-800 px-2 py-1 rounded-full text-sm font-medium; }
        .tab-active { @apply border-b-2 border-blue-500 text-blue-600; }
        .loading { @apply animate-pulse bg-gray-200 rounded; }
    </style>
</head>
<body class="bg-gray-100 min-h-screen">
    <nav class="bg-white shadow-sm">
        <div class="max-w-7xl mx-auto px-4 py-4">
            <div class="flex items-center justify-between">
                <h1 class="text-2xl font-bold text-gray-900">🔍 PegaLadrão</h1>
                <div class="flex space-x-4">
                    <a href="#dashboard" class="text-gray-600 hover:text-gray-900" onclick="showTab('dashboard')">Dashboard</a>
                    <a href="#parlamentares" class="text-gray-600 hover:text-gray-900" onclick="showTab('parlamentares')">Parlamentares</a>
                    <a href="#empresas" class="text-gray-600 hover:text-gray-900" onclick="showTab('empresas')">Empresas</a>
                    <a href="#analises" class="text-gray-600 hover:text-gray-900" onclick="showTab('analises')">Análises</a>
                </div>
            </div>
        </div>
    </nav>

    <main class="max-w-7xl mx-auto px-4 py-8">
        <!-- Dashboard Tab -->
        <div id="tab-dashboard">
            <h2 class="text-xl font-semibold mb-6">Visão Geral</h2>

            <!-- Stats Cards -->
            <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6 mb-8">
                <div class="card">
                    <p class="text-sm text-gray-500">Total em Emendas</p>
                    <p class="text-2xl font-bold text-blue-600" id="stat-emendas">-</p>
                </div>
                <div class="card">
                    <p class="text-sm text-gray-500">Total em Despesas</p>
                    <p class="text-2xl font-bold text-green-600" id="stat-despesas">-</p>
                </div>
                <div class="card">
                    <p class="text-sm text-gray-500">Doações TSE</p>
                    <p class="text-2xl font-bold text-purple-600" id="stat-doacoes">-</p>
                </div>
                <div class="card">
                    <p class="text-sm text-gray-500">Parlamentares Analisados</p>
                    <p class="text-2xl font-bold text-orange-600" id="stat-parlamentares">-</p>
                </div>
            </div>

            <!-- Rankings -->
            <div class="grid grid-cols-1 lg:grid-cols-2 gap-8">
                <div class="card">
                    <h3 class="text-lg font-semibold mb-4">⚠️ Parlamentares com Maior Risco de Superfaturamento</h3>
                    <div id="ranking-parlamentares" class="space-y-3">
                        <div class="loading h-12"></div>
                        <div class="loading h-12"></div>
                        <div class="loading h-12"></div>
                    </div>
                </div>
                <div class="card">
                    <h3 class="text-lg font-semibold mb-4">🏢 Fornecedores Suspeitos</h3>
                    <div id="ranking-empresas" class="space-y-3">
                        <div class="loading h-12"></div>
                        <div class="loading h-12"></div>
                        <div class="loading h-12"></div>
                    </div>
                </div>
            </div>
        </div>

        <!-- Parlamentares Tab -->
        <div id="tab-parlamentares" class="hidden">
            <h2 class="text-xl font-semibold mb-6">Ranking de Parlamentares por Risco</h2>
            <div class="card">
                <table class="w-full">
                    <thead>
                        <tr class="border-b">
                            <th class="text-left py-3">#</th>
                            <th class="text-left py-3">Nome</th>
                            <th class="text-left py-3">Partido/UF</th>
                            <th class="text-right py-3">Total Gasto</th>
                            <th class="text-right py-3">Excedente</th>
                            <th class="text-right py-3">Score</th>
                        </tr>
                    </thead>
                    <tbody id="table-parlamentares">
                    </tbody>
                </table>
            </div>
        </div>

        <!-- Empresas Tab -->
        <div id="tab-empresas" class="hidden">
            <h2 class="text-xl font-semibold mb-6">Fornecedores Suspeitos</h2>

            <div class="card mb-6">
                <h3 class="text-lg font-semibold mb-4">🔴 Possíveis Laranjas (PFs Exclusivos)</h3>
                <div id="laranjas" class="space-y-3"></div>
            </div>

            <div class="card">
                <h3 class="text-lg font-semibold mb-4">📊 Fornecedores com Grande Variação de Preços</h3>
                <div id="fornecedores-variacao" class="space-y-3"></div>
            </div>
        </div>

        <!-- Análises Tab -->
        <div id="tab-analises" class="hidden">
            <h2 class="text-xl font-semibold mb-6">Análises Detalhadas</h2>

            <div class="grid grid-cols-1 lg:grid-cols-2 gap-6 mb-8">
                <div class="card">
                    <h3 class="text-lg font-semibold mb-4">📈 Resumo das Análises</h3>
                    <div id="resumo-analises" class="space-y-2"></div>
                </div>
                <div class="card">
                    <h3 class="text-lg font-semibold mb-4">🔗 Conexões Ocultas</h3>
                    <div id="conexoes-ocultas" class="space-y-2"></div>
                </div>
            </div>

            <div class="card">
                <h3 class="text-lg font-semibold mb-4">💰 Análise de Preços por Tipo de Despesa</h3>
                <div id="analise-tipos" class="overflow-x-auto"></div>
            </div>
        </div>
    </main>

    <footer class="bg-white border-t mt-12">
        <div class="max-w-7xl mx-auto px-4 py-6 text-center text-gray-500">
            <p>PegaLadrão - Rastreando o dinheiro público</p>
            <p class="text-sm mt-2">Dados: Portal da Transparência, Câmara dos Deputados, TSE</p>
        </div>
    </footer>

    <script>
        const API = '';

        function formatCurrency(value) {
            return new Intl.NumberFormat('pt-BR', {
                style: 'currency',
                currency: 'BRL',
                notation: 'compact'
            }).format(value);
        }

        function formatNumber(value) {
            return new Intl.NumberFormat('pt-BR').format(value);
        }

        function getBadgeClass(level) {
            const classes = {
                'critical': 'badge-critical',
                'high': 'badge-high',
                'medium': 'badge-medium',
                'low': 'badge-low'
            };
            return classes[level] || 'badge-medium';
        }

        function showTab(tabName) {
            document.querySelectorAll('[id^="tab-"]').forEach(el => el.classList.add('hidden'));
            document.getElementById('tab-' + tabName).classList.remove('hidden');
        }

        async function loadDashboard() {
            try {
                // Load stats
                const statsRes = await fetch(API + '/api/stats');
                const stats = await statsRes.json();

                document.getElementById('stat-emendas').textContent = formatCurrency(stats.resumo?.valor_total || 0);
                document.getElementById('stat-despesas').textContent = formatCurrency(stats.resumo?.valor_despesas || 0);
                document.getElementById('stat-doacoes').textContent = formatCurrency(stats.resumo?.valor_doacoes || 0);
                document.getElementById('stat-parlamentares').textContent = formatNumber(stats.resumo?.total_parlamentares || 0);

                // Load rankings
                const rankingRes = await fetch(API + '/api/ranking');
                const ranking = await rankingRes.json();

                // Render parlamentares ranking
                const parlDiv = document.getElementById('ranking-parlamentares');
                parlDiv.innerHTML = ranking.top_parlamentares.slice(0, 5).map((p, i) => `
                    <div class="flex items-center justify-between p-3 bg-gray-50 rounded-lg hover:bg-gray-100 cursor-pointer" onclick="showParlamentar('${p.id}')">
                        <div class="flex items-center gap-3">
                            <span class="text-lg font-bold text-gray-400">${i + 1}</span>
                            <div>
                                <p class="font-medium">${p.nome}</p>
                                <p class="text-sm text-gray-500">${p.partido}/${p.uf}</p>
                            </div>
                        </div>
                        <span class="${getBadgeClass(p.risk_level)}">${p.risk_score.toFixed(0)}</span>
                    </div>
                `).join('');

                // Render empresas ranking
                const empDiv = document.getElementById('ranking-empresas');
                empDiv.innerHTML = ranking.top_empresas.slice(0, 5).map((e, i) => `
                    <div class="flex items-center justify-between p-3 bg-gray-50 rounded-lg">
                        <div class="flex items-center gap-3">
                            <span class="text-lg font-bold text-gray-400">${i + 1}</span>
                            <div>
                                <p class="font-medium truncate max-w-xs">${e.razao_social}</p>
                                <p class="text-sm text-gray-500">${e.tipo || ''} ${e.cnpj}</p>
                            </div>
                        </div>
                        <span class="${getBadgeClass(e.risk_level)}">${e.risk_score?.toFixed(0) || '-'}</span>
                    </div>
                `).join('');

                // Load full parlamentares table
                const tableBody = document.getElementById('table-parlamentares');
                tableBody.innerHTML = ranking.top_parlamentares.map((p, i) => `
                    <tr class="border-b hover:bg-gray-50 cursor-pointer" onclick="showParlamentar('${p.id}')">
                        <td class="py-3">${i + 1}</td>
                        <td class="py-3 font-medium">${p.nome}</td>
                        <td class="py-3">${p.partido}/${p.uf}</td>
                        <td class="py-3 text-right">${formatCurrency(p.total_gasto || 0)}</td>
                        <td class="py-3 text-right text-red-600">${formatCurrency(p.valor_excedente || 0)}</td>
                        <td class="py-3 text-right"><span class="${getBadgeClass(p.risk_level)}">${p.risk_score.toFixed(0)}</span></td>
                    </tr>
                `).join('');

            } catch (error) {
                console.error('Error loading dashboard:', error);
            }
        }

        async function loadAnalises() {
            try {
                // Load price analysis
                const precosRes = await fetch(API + '/api/analises/precos');
                const precos = await precosRes.json();

                // Resumo
                const resumoDiv = document.getElementById('resumo-analises');
                const resumo = precos.resumo || {};
                resumoDiv.innerHTML = `
                    <p><strong>Tipos de despesa analisados:</strong> ${resumo.tipos_analisados || 0}</p>
                    <p><strong>Fornecedores com preços suspeitos:</strong> ${resumo.fornecedores_suspeitos || 0}</p>
                    <p><strong>Deputados com possível superfaturamento:</strong> ${resumo.deputados_suspeitos || 0}</p>
                    <p><strong>Deputados com alta concentração:</strong> ${resumo.deputados_alta_concentracao || 0}</p>
                `;

                // Load network analysis
                const redeRes = await fetch(API + '/api/analises/rede');
                const rede = await redeRes.json();

                const conexoesDiv = document.getElementById('conexoes-ocultas');
                const conexoes = rede.resumo || {};
                conexoesDiv.innerHTML = `
                    <p><strong>Grupos empresariais (múltiplos CNPJs):</strong> ${conexoes.grupos_empresariais_multi_cnpj || 0}</p>
                    <p><strong>Possíveis parentes parl-fornecedor:</strong> ${conexoes.possiveis_parentes_parl_forn || 0}</p>
                    <p><strong>Fornecedores PF exclusivos:</strong> ${conexoes.fornecedores_exclusivos_pf || 0}</p>
                    <p><strong>Clusters de nomes similares:</strong> ${conexoes.clusters_nomes_similares || 0}</p>
                `;

                // Laranjas
                const laranjas = rede.fornecedores_exclusivos?.top_pf_exclusivos || [];
                const laranjasDiv = document.getElementById('laranjas');
                laranjasDiv.innerHTML = laranjas.slice(0, 10).map(l => `
                    <div class="p-3 bg-red-50 rounded-lg border border-red-200">
                        <p class="font-medium">${l.nome}</p>
                        <p class="text-sm text-gray-600">CPF: ${l.cpf_cnpj}</p>
                        <p class="text-sm">Total recebido: <strong class="text-red-600">${formatCurrency(l.total_recebido)}</strong></p>
                        <p class="text-sm text-gray-500">${l.transacoes} transações com um único parlamentar</p>
                    </div>
                `).join('') || '<p class="text-gray-500">Nenhum laranja identificado</p>';

                // Fornecedores com variação
                const variacao = precos.variacao_fornecedor?.top_suspeitos || [];
                const variacaoDiv = document.getElementById('fornecedores-variacao');
                variacaoDiv.innerHTML = variacao.slice(0, 10).map(v => `
                    <div class="p-3 bg-orange-50 rounded-lg border border-orange-200">
                        <p class="font-medium">${v.fornecedor_nome}</p>
                        <p class="text-sm text-gray-600">CNPJ: ${v.fornecedor_cnpj}</p>
                        <p class="text-sm">Tipo: ${v.tipo_despesa}</p>
                        <p class="text-sm">Preço: ${formatCurrency(v.preco_min)} a ${formatCurrency(v.preco_max)}</p>
                        <p class="text-sm text-orange-600">Variação: ${(v.coef_variacao * 100).toFixed(1)}%</p>
                    </div>
                `).join('') || '<p class="text-gray-500">Nenhum fornecedor com variação suspeita</p>';

                // Análise por tipo
                const tipos = precos.preco_por_tipo || {};
                const tiposDiv = document.getElementById('analise-tipos');
                tiposDiv.innerHTML = `
                    <table class="w-full text-sm">
                        <thead>
                            <tr class="border-b">
                                <th class="text-left py-2">Tipo de Despesa</th>
                                <th class="text-right py-2">Transações</th>
                                <th class="text-right py-2">Média</th>
                                <th class="text-right py-2">Mediana</th>
                                <th class="text-right py-2">Outliers</th>
                            </tr>
                        </thead>
                        <tbody>
                            ${Object.entries(tipos).slice(0, 15).map(([tipo, info]) => `
                                <tr class="border-b hover:bg-gray-50">
                                    <td class="py-2 truncate max-w-xs">${tipo}</td>
                                    <td class="py-2 text-right">${formatNumber(info.num_transacoes)}</td>
                                    <td class="py-2 text-right">${formatCurrency(info.media)}</td>
                                    <td class="py-2 text-right">${formatCurrency(info.mediana)}</td>
                                    <td class="py-2 text-right ${info.num_outliers > 0 ? 'text-red-600 font-medium' : ''}">${info.num_outliers}</td>
                                </tr>
                            `).join('')}
                        </tbody>
                    </table>
                `;

            } catch (error) {
                console.error('Error loading analyses:', error);
            }
        }

        function showParlamentar(id) {
            alert('Detalhes do parlamentar ' + id + ' - Em desenvolvimento');
        }

        // Initialize
        document.addEventListener('DOMContentLoaded', () => {
            loadDashboard();
            loadAnalises();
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
        params = parse_qs(parsed.query)

        try:
            if path == "/" or path == "/index.html":
                self._send_html(get_html_template())

            elif path == "/api/stats":
                load_data()
                total_emendas = len(CACHE["emendas"])
                total_despesas = len(CACHE["despesas"])
                total_parlamentares = len(CACHE["parlamentares"])
                total_doacoes = len(CACHE["doacoes"])

                def safe_float(val):
                    if val is None:
                        return 0.0
                    if isinstance(val, (int, float)):
                        return float(val)
                    if isinstance(val, str):
                        try:
                            return float(val.replace(",", ".").replace(" ", ""))
                        except:
                            return 0.0
                    return 0.0

                valor_emendas = sum(safe_float(e.get("valorEmpenhado") or e.get("valor_empenhado")) for e in CACHE["emendas"])
                valor_despesas = sum(safe_float(d.get("valorLiquido") or d.get("valorDocumento")) for d in CACHE["despesas"])
                valor_doacoes = sum(safe_float(d.get("valor")) for d in CACHE["doacoes"])

                self._send_json({
                    "resumo": {
                        "valor_total": valor_emendas,
                        "total_emendas": total_emendas,
                        "total_parlamentares": total_parlamentares,
                        "total_municipios": 5571,
                        "total_despesas": total_despesas,
                        "total_doacoes": total_doacoes,
                        "valor_despesas": valor_despesas,
                        "valor_doacoes": valor_doacoes,
                    }
                })

            elif path == "/api/ranking":
                load_data()
                top_parlamentares = []
                precos = CACHE.get("analise_precos", {})
                suspeitos = precos.get("padrao_deputado", {}).get("top_suspeitos", [])

                for s in suspeitos[:30]:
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

                top_empresas = []
                variacao = precos.get("variacao_fornecedor", {}).get("top_suspeitos", [])

                for v in variacao[:20]:
                    score = v.get("coef_variacao", 0) * 100
                    risk_level = "critical" if score > 80 else "high" if score > 50 else "medium"
                    top_empresas.append({
                        "cnpj": v.get("fornecedor_cnpj", ""),
                        "razao_social": v.get("fornecedor_nome", ""),
                        "tipo": v.get("tipo_despesa", ""),
                        "risk_score": score,
                        "risk_level": risk_level,
                    })

                rede = CACHE.get("analise_rede", {})
                exclusivos = rede.get("fornecedores_exclusivos", {}).get("top_pf_exclusivos", [])
                for e in exclusivos[:10]:
                    top_empresas.append({
                        "cnpj": e.get("cpf_cnpj", ""),
                        "razao_social": e.get("nome", ""),
                        "tipo": "POSSÍVEL LARANJA",
                        "risk_score": 75,
                        "risk_level": "high",
                    })

                self._send_json({
                    "top_parlamentares": top_parlamentares,
                    "top_empresas": top_empresas[:20],
                })

            elif path == "/api/analises/precos":
                load_data()
                self._send_json(CACHE.get("analise_precos", {}))

            elif path == "/api/analises/rede":
                load_data()
                self._send_json(CACHE.get("analise_rede", {}))

            elif path == "/api/analises/doacoes":
                load_data()
                self._send_json(CACHE.get("analise_doacoes", {}))

            else:
                self._send_json({"error": "Not found"}, 404)

        except Exception as e:
            log(f"Error: {e}")
            import traceback
            traceback.print_exc()
            self._send_json({"error": str(e)}, 500)

    def log_message(self, format, *args):
        log(f"{self.address_string()} - {format % args}")


def main(port=8080):
    server = HTTPServer(("", port), DashboardHandler)
    log(f"=" * 60)
    log(f"PegaLadrão Dashboard")
    log(f"=" * 60)
    log(f"Servidor rodando em: http://localhost:{port}")
    log(f"Abra este link no navegador para ver o dashboard")
    log(f"=" * 60)
    server.serve_forever()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="PegaLadrão Dashboard")
    parser.add_argument("--port", type=int, default=8080, help="Porta (default: 8080)")
    args = parser.parse_args()
    main(args.port)

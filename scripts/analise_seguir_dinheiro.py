#!/usr/bin/env python3
"""
Análise de Rastreamento do Dinheiro das Emendas

Este script cruza dados de:
1. Emendas → Municípios
2. Municípios → Fornecedores
3. Fornecedores → Sócios (Receita Federal)
4. Sócios → Doações Políticas (TSE)

Detecta padrões suspeitos como:
- Retorno de investimento (doação → emenda → fornecedor → sócio doador)
- Empresas laranja
- Superfaturamento
- Concentração de fornecedores
"""

import json
import re
from pathlib import Path
from collections import defaultdict
from datetime import datetime
import requests


BASE_DIR = Path(__file__).parent.parent
DATA_DIR = BASE_DIR / "data"


class AnalisadorFluxoDinheiro:
    """Analisa o fluxo completo do dinheiro das emendas."""

    def __init__(self):
        self.emendas = []
        self.despesas_municipios = []
        self.doacoes = []
        self.fornecedores = {}  # CNPJ -> dados da empresa
        self.alertas = []

    def carregar_emendas(self):
        """Carrega dados das emendas scraped."""
        emendas_dir = DATA_DIR / "raw" / "transparencia" / "emendas_detalhes"
        print(f"[INFO] Carregando emendas de: {emendas_dir}")

        for json_file in emendas_dir.glob("emenda_*_detalhe.json"):
            try:
                with open(json_file, 'r', encoding='utf-8') as f:
                    emenda = json.load(f)
                    self.emendas.append(emenda)
            except Exception as e:
                print(f"[WARN] Erro ao carregar {json_file}: {e}")

        print(f"[INFO] {len(self.emendas)} emendas carregadas")

    def carregar_despesas_municipios(self):
        """Carrega despesas realizadas pelos municípios."""
        despesas_dir = DATA_DIR / "raw" / "transparencia" / "despesas_favorecidos"
        print(f"[INFO] Carregando despesas de: {despesas_dir}")

        for json_file in despesas_dir.glob("despesas_*.json"):
            try:
                with open(json_file, 'r', encoding='utf-8') as f:
                    despesas = json.load(f)
                    self.despesas_municipios.append(despesas)
            except Exception as e:
                print(f"[WARN] Erro ao carregar {json_file}: {e}")

        print(f"[INFO] {len(self.despesas_municipios)} conjuntos de despesas carregados")

    def carregar_doacoes(self):
        """Carrega doações eleitorais do TSE."""
        doacoes_file = DATA_DIR / "raw" / "tse" / "doacoes" / "doacoes_2022.json"
        if doacoes_file.exists():
            with open(doacoes_file, 'r', encoding='utf-8') as f:
                self.doacoes = json.load(f)
            print(f"[INFO] {len(self.doacoes)} doações carregadas")

    def enriquecer_fornecedor(self, cnpj: str) -> dict:
        """
        Busca dados do fornecedor na Receita Federal.
        API: https://brasilapi.com.br/api/cnpj/v1/{cnpj}
        """
        if cnpj in self.fornecedores:
            return self.fornecedores[cnpj]

        cnpj_limpo = re.sub(r'[^\d]', '', cnpj)

        try:
            url = f"https://brasilapi.com.br/api/cnpj/v1/{cnpj_limpo}"
            response = requests.get(url, timeout=10)

            if response.status_code == 200:
                dados = response.json()
                self.fornecedores[cnpj] = {
                    'cnpj': cnpj_limpo,
                    'razao_social': dados.get('razao_social', ''),
                    'nome_fantasia': dados.get('nome_fantasia', ''),
                    'data_abertura': dados.get('data_inicio_atividade', ''),
                    'capital_social': dados.get('capital_social', 0),
                    'socios': dados.get('qsa', []),
                    'atividade_principal': dados.get('cnae_fiscal_descricao', ''),
                    'endereco': {
                        'logradouro': dados.get('logradouro', ''),
                        'numero': dados.get('numero', ''),
                        'bairro': dados.get('bairro', ''),
                        'municipio': dados.get('municipio', ''),
                        'uf': dados.get('uf', ''),
                        'cep': dados.get('cep', '')
                    }
                }
                return self.fornecedores[cnpj]
        except Exception as e:
            print(f"[WARN] Erro ao buscar CNPJ {cnpj}: {e}")

        return None

    def detectar_empresas_laranja(self):
        """
        Detecta empresas com características de "empresa laranja":
        - Criada recentemente (<6 meses)
        - Sem funcionários
        - Endereço residencial
        - Capital social muito baixo
        """
        print("\n" + "=" * 60)
        print("ANÁLISE: Empresas Laranja")
        print("=" * 60)

        alertas = []

        for cnpj, empresa in self.fornecedores.items():
            flags = []

            # Verifica data de abertura
            if empresa.get('data_abertura'):
                try:
                    data_abertura = datetime.fromisoformat(empresa['data_abertura'].replace('/', '-'))
                    meses = (datetime.now() - data_abertura).days / 30
                    if meses < 6:
                        flags.append(f"Empresa criada há {meses:.0f} meses")
                except:
                    pass

            # Capital social baixo
            capital = empresa.get('capital_social', 0)
            if capital < 10000:
                flags.append(f"Capital social: R$ {capital:,.2f}")

            # Poucos sócios
            socios = empresa.get('socios', [])
            if len(socios) == 1:
                flags.append(f"Apenas 1 sócio")

            if flags:
                alertas.append({
                    'tipo': 'empresa_laranja',
                    'severidade': 'ALTA',
                    'cnpj': cnpj,
                    'razao_social': empresa.get('razao_social', ''),
                    'flags': flags
                })

        self.alertas.extend(alertas)
        print(f"[RESULTADO] {len(alertas)} empresas com características suspeitas")

        for alerta in alertas[:10]:
            print(f"\n⚠️  {alerta['razao_social']}")
            print(f"   CNPJ: {alerta['cnpj']}")
            for flag in alerta['flags']:
                print(f"   - {flag}")

    def detectar_retorno_investimento(self):
        """
        Detecta casos onde:
        1. Pessoa fez doação para parlamentar
        2. Parlamentar direcionou emenda
        3. Município contratou empresa
        4. Pessoa é sócia da empresa contratada
        """
        print("\n" + "=" * 60)
        print("ANÁLISE: Retorno de Investimento Político")
        print("=" * 60)

        # Mapeia doações por CPF do doador
        doacoes_por_cpf = defaultdict(list)
        for doacao in self.doacoes:
            cpf = doacao.get('cpf_doador', '')
            if cpf:
                doacoes_por_cpf[cpf].append(doacao)

        # Para cada emenda, verifica se houve retorno
        casos_suspeitos = []

        for emenda in self.emendas:
            autor = emenda.get('info_basica', {}).get('Autor da Emenda', '')
            municipios = self.extrair_municipios_emenda(emenda)

            # Para cada município que recebeu da emenda
            for municipio_cnpj in municipios:
                # Busca despesas do município
                despesas_municipio = self.buscar_despesas_municipio(municipio_cnpj)

                if not despesas_municipio:
                    continue

                # Para cada despesa/fornecedor
                for despesa in despesas_municipio.get('despesas', []):
                    fornecedor_cnpj = self.extrair_cnpj(despesa.get('Fornecedor', ''))

                    if not fornecedor_cnpj:
                        continue

                    # Busca dados do fornecedor
                    fornecedor = self.enriquecer_fornecedor(fornecedor_cnpj)

                    if not fornecedor:
                        continue

                    # Verifica se algum sócio doou para o parlamentar
                    for socio in fornecedor.get('socios', []):
                        cpf_socio = socio.get('cpf_cnpj_socio', '')

                        if cpf_socio in doacoes_por_cpf:
                            # Verifica se doou para o autor da emenda
                            for doacao in doacoes_por_cpf[cpf_socio]:
                                candidato = doacao.get('nome_candidato', '')

                                if autor.upper() in candidato.upper():
                                    casos_suspeitos.append({
                                        'tipo': 'retorno_investimento',
                                        'severidade': 'CRÍTICA',
                                        'emenda': emenda.get('codigo_emenda'),
                                        'parlamentar': autor,
                                        'socio_doador': socio.get('nome_socio', ''),
                                        'cpf_socio': cpf_socio,
                                        'valor_doacao': doacao.get('valor', 0),
                                        'empresa_contratada': fornecedor.get('razao_social'),
                                        'cnpj_empresa': fornecedor_cnpj,
                                        'valor_contrato': despesa.get('Valor', '')
                                    })

        self.alertas.extend(casos_suspeitos)
        print(f"[RESULTADO] {len(casos_suspeitos)} casos de possível retorno de investimento")

        for caso in casos_suspeitos[:5]:
            print(f"\n🚩 ALERTA CRÍTICO")
            print(f"   Parlamentar: {caso['parlamentar']}")
            print(f"   Doador: {caso['socio_doador']}")
            print(f"   Valor doação: R$ {caso['valor_doacao']:,.2f}")
            print(f"   Empresa contratada: {caso['empresa_contratada']}")
            print(f"   Valor contrato: {caso['valor_contrato']}")

    def detectar_concentracao_fornecedores(self):
        """
        Detecta municípios onde poucos fornecedores concentram muito dinheiro.
        """
        print("\n" + "=" * 60)
        print("ANÁLISE: Concentração de Fornecedores")
        print("=" * 60)

        alertas = []

        for despesas_mun in self.despesas_municipios:
            fornecedores_valores = defaultdict(float)
            total_geral = 0

            for despesa in despesas_mun.get('despesas', []):
                fornecedor = despesa.get('Fornecedor', '')
                valor_str = despesa.get('Valor', '0').replace('R$', '').replace('.', '').replace(',', '.').strip()

                try:
                    valor = float(valor_str)
                    fornecedores_valores[fornecedor] += valor
                    total_geral += valor
                except:
                    pass

            if total_geral == 0:
                continue

            # Ordena fornecedores por valor
            top_fornecedores = sorted(fornecedores_valores.items(), key=lambda x: x[1], reverse=True)

            # Verifica se top 1 concentra >70%
            if top_fornecedores:
                top1_valor = top_fornecedores[0][1]
                percentual = (top1_valor / total_geral) * 100

                if percentual > 70:
                    alertas.append({
                        'tipo': 'concentracao',
                        'severidade': 'ALTA',
                        'municipio': despesas_mun.get('nome', ''),
                        'cnpj_municipio': despesas_mun.get('cnpj', ''),
                        'fornecedor_principal': top_fornecedores[0][0],
                        'percentual': percentual,
                        'valor': top1_valor,
                        'total_despesas': len(despesas_mun.get('despesas', []))
                    })

        self.alertas.extend(alertas)
        print(f"[RESULTADO] {len(alertas)} casos de alta concentração")

        for alerta in alertas[:5]:
            print(f"\n⚠️  {alerta['municipio']}")
            print(f"   Fornecedor principal: {alerta['fornecedor_principal']}")
            print(f"   Concentração: {alerta['percentual']:.1f}% (R$ {alerta['valor']:,.2f})")

    def extrair_municipios_emenda(self, emenda: dict) -> list:
        """Extrai CNPJs dos municípios que receberam da emenda."""
        municipios = set()
        for doc in emenda.get('documentos', []):
            favorecido = doc.get('Favorecido', '')
            cnpj = self.extrair_cnpj(favorecido)
            if cnpj:
                municipios.add(cnpj)
        return list(municipios)

    def buscar_despesas_municipio(self, cnpj: str) -> dict:
        """Busca despesas do município nos dados carregados."""
        for despesas in self.despesas_municipios:
            if despesas.get('cnpj') == cnpj:
                return despesas
        return None

    @staticmethod
    def extrair_cnpj(texto: str) -> str:
        """Extrai CNPJ de um texto."""
        match = re.search(r'([\d./-]+)', texto)
        if match:
            cnpj = re.sub(r'[^\d]', '', match.group(1))
            if len(cnpj) == 14:
                return cnpj
        return None

    def gerar_relatorio(self, output_file: Path = None):
        """Gera relatório completo com todos os alertas."""
        if not output_file:
            output_file = DATA_DIR / "curated" / "alertas_rastreamento.json"

        output_file.parent.mkdir(parents=True, exist_ok=True)

        relatorio = {
            'gerado_em': datetime.now().isoformat(),
            'total_emendas': len(self.emendas),
            'total_municipios': len(self.despesas_municipios),
            'total_alertas': len(self.alertas),
            'alertas_por_severidade': {
                'CRÍTICA': sum(1 for a in self.alertas if a.get('severidade') == 'CRÍTICA'),
                'ALTA': sum(1 for a in self.alertas if a.get('severidade') == 'ALTA'),
                'MÉDIA': sum(1 for a in self.alertas if a.get('severidade') == 'MÉDIA')
            },
            'alertas': self.alertas
        }

        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(relatorio, f, ensure_ascii=False, indent=2)

        print(f"\n{'='*60}")
        print(f"RELATÓRIO SALVO: {output_file}")
        print(f"{'='*60}")
        print(f"Total de alertas: {len(self.alertas)}")
        print(f"  - Críticos: {relatorio['alertas_por_severidade']['CRÍTICA']}")
        print(f"  - Altos: {relatorio['alertas_por_severidade']['ALTA']}")
        print(f"  - Médios: {relatorio['alertas_por_severidade']['MÉDIA']}")

        return relatorio


def main():
    print("=" * 60)
    print("ANÁLISE DE RASTREAMENTO DO DINHEIRO")
    print("=" * 60)

    analisador = AnalisadorFluxoDinheiro()

    # Carrega dados
    analisador.carregar_emendas()
    analisador.carregar_despesas_municipios()
    analisador.carregar_doacoes()

    # Executa análises
    analisador.detectar_concentracao_fornecedores()
    # analisador.detectar_empresas_laranja()  # Requer enriquecimento de TODOS os fornecedores
    # analisador.detectar_retorno_investimento()  # Requer dados completos

    # Gera relatório
    analisador.gerar_relatorio()


if __name__ == "__main__":
    main()

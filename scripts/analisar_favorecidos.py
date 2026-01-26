#!/usr/bin/env python3
"""
Analisa favorecidos das emendas e prepara dados para upload no S3.

Como os portais municipais de transparência variam muito, este script:
1. Extrai e consolida dados dos favorecidos das emendas
2. Enriquece com dados da Receita Federal (Brasil API)
3. Cruza com dados de sanções (CEIS/CNEP)
4. Gera relatório consolidado para upload no S3
"""

import json
import re
from pathlib import Path
from collections import defaultdict
import requests
import time

BASE_DIR = Path(__file__).parent.parent
DATA_DIR = BASE_DIR / "data"


def extrair_favorecidos_emendas():
    """Extrai CNPJs e valores dos favorecidos de todas as emendas."""
    emendas_dir = DATA_DIR / "raw" / "transparencia" / "emendas_detalhes"
    favorecidos = {}

    print("=" * 60)
    print("ANÁLISE DE FAVORECIDOS DAS EMENDAS")
    print("=" * 60)

    for json_file in emendas_dir.glob("emenda_*_detalhe.json"):
        try:
            with open(json_file, 'r', encoding='utf-8') as f:
                emenda = json.load(f)

            emenda_id = emenda.get('codigo_emenda', '')
            autor = emenda.get('info_basica', {}).get('Autor da Emenda', 'Não informado')
            documentos = emenda.get('documentos', [])

            for doc in documentos:
                favorecido = doc.get('Favorecido', '')
                valor_str = doc.get('Valor (R$)', '0')

                # Limpa o valor
                valor_str = valor_str.replace('.', '').replace(',', '.').replace('-', '').strip()

                # Extrai CNPJ
                match = re.match(r'([\d./-]+)\s*-\s*(.+)', favorecido)
                if match:
                    cnpj_raw = match.group(1).strip()
                    nome = match.group(2).strip()
                    cnpj = re.sub(r'[^\d]', '', cnpj_raw)

                    if cnpj and len(cnpj) == 14:
                        if cnpj not in favorecidos:
                            favorecidos[cnpj] = {
                                'cnpj': cnpj,
                                'cnpj_formatado': cnpj_raw,
                                'nome': nome,
                                'tipo': classificar_favorecido(nome),
                                'transferencias': [],
                                'valor_total': 0,
                                'emendas': set(),
                                'parlamentares': set()
                            }

                        try:
                            valor = float(valor_str) if valor_str else 0
                            favorecidos[cnpj]['transferencias'].append({
                                'emenda_id': emenda_id,
                                'valor': valor,
                                'data': doc.get('Data', ''),
                                'fase': doc.get('Fase', ''),
                                'documento': doc.get('Documento', ''),
                                'parlamentar': autor
                            })
                            favorecidos[cnpj]['valor_total'] += valor
                            favorecidos[cnpj]['emendas'].add(emenda_id)
                            favorecidos[cnpj]['parlamentares'].add(autor)
                        except ValueError:
                            print(f"[WARN] Valor inválido: {valor_str}")

        except Exception as e:
            print(f"[WARN] Erro ao processar {json_file}: {e}")

    # Converte sets para listas
    for cnpj in favorecidos:
        favorecidos[cnpj]['emendas'] = list(favorecidos[cnpj]['emendas'])
        favorecidos[cnpj]['parlamentares'] = list(favorecidos[cnpj]['parlamentares'])

    result = list(favorecidos.values())
    result.sort(key=lambda x: x['valor_total'], reverse=True)

    print(f"\n[INFO] {len(result)} favorecidos únicos encontrados")
    print(f"[INFO] Total transferido: R$ {sum(f['valor_total'] for f in result):,.2f}\n")

    return result


def classificar_favorecido(nome: str) -> str:
    """Classifica o tipo de favorecido pelo nome."""
    nome_upper = nome.upper()

    if 'FUNDO MUNICIPAL' in nome_upper:
        return 'FUNDO_MUNICIPAL'
    elif 'MUNICIPIO' in nome_upper or 'PREFEITURA' in nome_upper:
        return 'MUNICIPIO'
    elif 'FUNDO ESTADUAL' in nome_upper:
        return 'FUNDO_ESTADUAL'
    elif 'ESTADO' in nome_upper or 'GOVERNO' in nome_upper:
        return 'ESTADO'
    elif 'CONSORCIO' in nome_upper:
        return 'CONSORCIO'
    elif 'ASSOCIACAO' in nome_upper or 'INSTITUTO' in nome_upper:
        return 'ENTIDADE'
    elif 'BANCO' in nome_upper:
        return 'BANCO'
    elif 'UNIVERSIDADE' in nome_upper or 'HOSPITAL' in nome_upper:
        return 'INSTITUICAO_PUBLICA'
    else:
        return 'OUTROS'


def enriquecer_com_receita_federal(favorecidos: list, limit: int = 20):
    """
    Enriquece dados dos favorecidos com informações da Receita Federal.
    Limita a `limit` consultas para não sobrecarregar a API.
    """
    print("\n" + "=" * 60)
    print(f"ENRIQUECIMENTO COM RECEITA FEDERAL (Top {limit})")
    print("=" * 60)

    for i, fav in enumerate(favorecidos[:limit], 1):
        cnpj = fav['cnpj']

        # Pula bancos e instituições federais
        if fav['tipo'] in ['BANCO', 'INSTITUICAO_PUBLICA']:
            print(f"[{i}/{limit}] Pulando: {fav['nome']} (tipo: {fav['tipo']})")
            continue

        print(f"[{i}/{limit}] Consultando: {fav['nome']}")

        try:
            url = f"https://brasilapi.com.br/api/cnpj/v1/{cnpj}"
            response = requests.get(url, timeout=10)

            if response.status_code == 200:
                dados_rf = response.json()

                fav['dados_rf'] = {
                    'razao_social': dados_rf.get('razao_social', ''),
                    'nome_fantasia': dados_rf.get('nome_fantasia', ''),
                    'data_abertura': dados_rf.get('data_inicio_atividade', ''),
                    'capital_social': dados_rf.get('capital_social', 0),
                    'porte': dados_rf.get('porte', ''),
                    'natureza_juridica': dados_rf.get('natureza_juridica', ''),
                    'atividade_principal': dados_rf.get('cnae_fiscal_descricao', ''),
                    'situacao': dados_rf.get('descricao_situacao_cadastral', ''),
                    'municipio': dados_rf.get('municipio', ''),
                    'uf': dados_rf.get('uf', ''),
                    'cep': dados_rf.get('cep', ''),
                    'socios': []
                }

                # Extrai sócios
                for socio in dados_rf.get('qsa', []):
                    fav['dados_rf']['socios'].append({
                        'nome': socio.get('nome_socio', ''),
                        'qualificacao': socio.get('qualificacao_socio', ''),
                        'data_entrada': socio.get('data_entrada_sociedade', '')
                    })

                print(f"  ✓ Enriquecido: {fav['dados_rf']['razao_social']}")
                print(f"    Município: {fav['dados_rf']['municipio']}/{fav['dados_rf']['uf']}")
                print(f"    Sócios: {len(fav['dados_rf']['socios'])}")

            elif response.status_code == 429:
                print(f"  ⚠️  Rate limit atingido, aguardando...")
                time.sleep(60)
                continue
            else:
                print(f"  ✗ Erro HTTP {response.status_code}")

        except Exception as e:
            print(f"  ✗ Erro: {e}")

        # Aguarda para não sobrecarregar a API
        time.sleep(2)

    return favorecidos


def verificar_sancoes(favorecidos: list):
    """Verifica se favorecidos constam em listas de sanções."""
    print("\n" + "=" * 60)
    print("VERIFICAÇÃO DE SANÇÕES")
    print("=" * 60)

    # Carrega dados de sanções
    sancoes_dir = DATA_DIR / "raw" / "cgu" / "sancoes"

    ceis = {}
    cepim = {}
    cnep = {}

    # Carrega CEIS
    for file in sancoes_dir.glob("ceis_*.json"):
        try:
            with open(file, 'r', encoding='utf-8') as f:
                data = json.load(f)
                for item in data:
                    cnpj = re.sub(r'[^\d]', '', item.get('cpfCnpjSancionado', ''))
                    if cnpj and len(cnpj) == 14:
                        ceis[cnpj] = item
        except Exception as e:
            print(f"[WARN] Erro ao carregar {file}: {e}")

    # Carrega CEPIM
    for file in sancoes_dir.glob("cepim_*.json"):
        try:
            with open(file, 'r', encoding='utf-8') as f:
                data = json.load(f)
                for item in data:
                    cnpj = re.sub(r'[^\d]', '', item.get('cnpj', ''))
                    if cnpj:
                        cepim[cnpj] = item
        except Exception as e:
            print(f"[WARN] Erro ao carregar {file}: {e}")

    # Carrega CNEP
    for file in sancoes_dir.glob("cnep_*.json"):
        try:
            with open(file, 'r', encoding='utf-8') as f:
                data = json.load(f)
                for item in data:
                    cnpj = re.sub(r'[^\d]', '', item.get('cpfCnpj', ''))
                    if cnpj and len(cnpj) == 14:
                        cnep[cnpj] = item
        except Exception as e:
            print(f"[WARN] Erro ao carregar {file}: {e}")

    print(f"[INFO] CEIS: {len(ceis)} registros")
    print(f"[INFO] CEPIM: {len(cepim)} registros")
    print(f"[INFO] CNEP: {len(cnep)} registros\n")

    # Verifica cada favorecido
    sancionados = []
    for fav in favorecidos:
        cnpj = fav['cnpj']
        sancoes_encontradas = []

        if cnpj in ceis:
            sancoes_encontradas.append({
                'tipo': 'CEIS',
                'motivo': ceis[cnpj].get('descricaoFundamentoLegal', ''),
                'orgao': ceis[cnpj].get('ufSancao', '')
            })

        if cnpj in cepim:
            sancoes_encontradas.append({
                'tipo': 'CEPIM',
                'motivo': 'Entidade impedida',
                'orgao': 'CGU'
            })

        if cnpj in cnep:
            sancoes_encontradas.append({
                'tipo': 'CNEP',
                'motivo': cnep[cnpj].get('tipoSancao', ''),
                'orgao': cnep[cnpj].get('orgaoSancionador', '')
            })

        if sancoes_encontradas:
            fav['sancoes'] = sancoes_encontradas
            sancionados.append(fav)
            print(f"🚨 {fav['nome']}")
            print(f"   CNPJ: {fav['cnpj_formatado']}")
            print(f"   Valor recebido: R$ {fav['valor_total']:,.2f}")
            for sancao in sancoes_encontradas:
                print(f"   - {sancao['tipo']}: {sancao['motivo']}")

    print(f"\n[RESULTADO] {len(sancionados)} favorecidos com sanções")

    return favorecidos


def salvar_resultados(favorecidos: list):
    """Salva resultados consolidados."""
    output_dir = DATA_DIR / "curated" / "favorecidos_emendas"
    output_dir.mkdir(parents=True, exist_ok=True)

    # Salva JSON completo
    output_file = output_dir / "favorecidos_consolidado.json"
    with open(output_file, 'w', encoding='utf-8') as f:
        json.dump(favorecidos, f, ensure_ascii=False, indent=2)

    print(f"\n[SAVED] {output_file}")

    # Salva também para S3 se habilitado
    try:
        import os
        if os.getenv('TATU_S3_ENABLED', 'false').lower() == 'true':
            from s3_helper import S3Helper
            helper = S3Helper()
            s3_key = "curated/favorecidos_emendas/favorecidos_consolidado.json"
            helper.upload_json(favorecidos, s3_key)
            print(f"[S3] ✓ Uploaded to s3://{helper.bucket}/{s3_key}")
    except Exception as e:
        print(f"[WARN] S3 upload failed: {e}")

    # Gera estatísticas
    stats = {
        'total_favorecidos': len(favorecidos),
        'valor_total': sum(f['valor_total'] for f in favorecidos),
        'por_tipo': {},
        'top_10': []
    }

    # Agrupa por tipo
    for fav in favorecidos:
        tipo = fav['tipo']
        if tipo not in stats['por_tipo']:
            stats['por_tipo'][tipo] = {'count': 0, 'valor': 0}
        stats['por_tipo'][tipo]['count'] += 1
        stats['por_tipo'][tipo]['valor'] += fav['valor_total']

    # Top 10
    for fav in favorecidos[:10]:
        stats['top_10'].append({
            'nome': fav['nome'],
            'cnpj': fav['cnpj_formatado'],
            'valor': fav['valor_total'],
            'tipo': fav['tipo']
        })

    stats_file = output_dir / "estatisticas.json"
    with open(stats_file, 'w', encoding='utf-8') as f:
        json.dump(stats, f, ensure_ascii=False, indent=2)

    print(f"[SAVED] {stats_file}")

    # Mostra resumo
    print("\n" + "=" * 60)
    print("ESTATÍSTICAS")
    print("=" * 60)
    print(f"Total de favorecidos: {stats['total_favorecidos']}")
    print(f"Valor total: R$ {stats['valor_total']:,.2f}\n")
    print("Por tipo:")
    for tipo, data in sorted(stats['por_tipo'].items(), key=lambda x: x[1]['valor'], reverse=True):
        print(f"  {tipo:30s}: {data['count']:3d} | R$ {data['valor']:,.2f}")

    return favorecidos


def main():
    # 1. Extrai favorecidos
    favorecidos = extrair_favorecidos_emendas()

    # 2. Enriquece com Receita Federal (top 20 para não sobrecarregar)
    favorecidos = enriquecer_com_receita_federal(favorecidos, limit=20)

    # 3. Verifica sanções
    favorecidos = verificar_sancoes(favorecidos)

    # 4. Salva resultados
    favorecidos = salvar_resultados(favorecidos)

    print("\n" + "=" * 60)
    print("✓ ANÁLISE CONCLUÍDA")
    print("=" * 60)


if __name__ == "__main__":
    main()

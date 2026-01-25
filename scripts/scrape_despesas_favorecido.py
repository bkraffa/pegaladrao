#!/usr/bin/env python3
"""
Scraper para buscar despesas realizadas por um favorecido (município/fundo).

Este script busca no Portal da Transparência todas as despesas onde o CNPJ
é o órgão pagador, permitindo rastrear para quem o município repassou o dinheiro.

Uso:
    python scrape_despesas_favorecido.py [CNPJ]
    python scrape_despesas_favorecido.py --from-emendas  # Extrai CNPJs das emendas scraped
"""

import asyncio
import json
import sys
import os
import re
from pathlib import Path
from datetime import datetime
from typing import List, Dict

sys.path.insert(0, str(Path(__file__).parent.parent / "venv" / "lib" / "python3.12" / "site-packages"))

from playwright.async_api import async_playwright, TimeoutError as PlaywrightTimeoutError

# Import S3 helper
try:
    from s3_helper import S3Helper
    S3_ENABLED = os.getenv('TATU_S3_ENABLED', 'false').lower() == 'true'
except ImportError:
    S3_ENABLED = False

BASE_DIR = Path(__file__).parent.parent
DATA_DIR = BASE_DIR / "data" / "raw" / "transparencia" / "despesas_favorecidos"
DATA_DIR.mkdir(parents=True, exist_ok=True)


def extract_cnpjs_from_emendas() -> List[Dict[str, str]]:
    """
    Extrai CNPJs dos favorecidos das emendas já scraped.
    Retorna lista de dicts com {cnpj, nome, emenda_id, valor}
    """
    emendas_dir = BASE_DIR / "data" / "raw" / "transparencia" / "emendas_detalhes"
    favorecidos = {}

    print(f"[INFO] Buscando emendas em: {emendas_dir}")

    for json_file in emendas_dir.glob("emenda_*_detalhe.json"):
        try:
            with open(json_file, 'r', encoding='utf-8') as f:
                emenda = json.load(f)

            emenda_id = emenda.get('codigo_emenda', '')
            documentos = emenda.get('documentos', [])

            for doc in documentos:
                favorecido = doc.get('Favorecido', '')
                valor_str = doc.get('Valor (R$)', '0').replace('.', '').replace(',', '.')

                # Extrai CNPJ (formato: "99.999.999/9999-99 - Nome")
                match = re.match(r'([\d./-]+)\s*-\s*(.+)', favorecido)
                if match:
                    cnpj_raw = match.group(1).strip()
                    nome = match.group(2).strip()
                    cnpj = re.sub(r'[^\d]', '', cnpj_raw)  # Remove formatação

                    if cnpj and len(cnpj) == 14:
                        if cnpj not in favorecidos:
                            favorecidos[cnpj] = {
                                'cnpj': cnpj,
                                'cnpj_formatado': cnpj_raw,
                                'nome': nome,
                                'emendas': [],
                                'valor_total': 0
                            }

                        favorecidos[cnpj]['emendas'].append({
                            'emenda_id': emenda_id,
                            'valor': float(valor_str) if valor_str else 0
                        })
                        favorecidos[cnpj]['valor_total'] += float(valor_str) if valor_str else 0

        except Exception as e:
            print(f"[WARN] Erro ao processar {json_file}: {e}")

    result = list(favorecidos.values())
    print(f"[INFO] Encontrados {len(result)} CNPJs únicos")

    # Ordena por valor total (maiores primeiro)
    result.sort(key=lambda x: x['valor_total'], reverse=True)

    return result


async def scrape_despesas_favorecido(page, cnpj: str, nome: str = "") -> dict:
    """
    Busca todas as despesas onde o CNPJ é o órgão/unidade gestora.

    URL: https://portaldatransparencia.gov.br/despesas/favorecido?favorecido={CNPJ}
    """
    # Remove formatação do CNPJ
    cnpj_limpo = re.sub(r'[^\d]', '', cnpj)

    url = f"https://portaldatransparencia.gov.br/despesas/favorecido?favorecido={cnpj_limpo}"

    print(f"\n[INFO] Buscando despesas de: {nome or cnpj}")
    print(f"[INFO] URL: {url}")

    result = {
        "cnpj": cnpj_limpo,
        "nome": nome,
        "url": url,
        "scraped_at": datetime.now().isoformat(),
        "despesas": [],
        "totais": {}
    }

    try:
        await page.goto(url, wait_until="networkidle", timeout=60000)
    except PlaywrightTimeoutError:
        print(f"[WARN] Timeout ao carregar página")
        return result

    # Aceita cookies
    try:
        cookie_btn = await page.query_selector('button:has-text("Aceitar"), .aceitar-cookies')
        if cookie_btn:
            await cookie_btn.click()
            await asyncio.sleep(1)
    except:
        pass

    await asyncio.sleep(3)

    # Verifica se há resultados
    no_results = await page.query_selector('text=Nenhum registro encontrado')
    if no_results:
        print(f"[INFO] Nenhuma despesa encontrada para {cnpj}")
        return result

    # Tenta alterar paginação para 100 itens
    try:
        select = await page.query_selector('select[name*="length"]')
        if select:
            await select.select_option(value="100")
            await asyncio.sleep(2)
    except:
        pass

    # Loop de paginação
    page_num = 1
    while True:
        print(f"[INFO] Extraindo página {page_num}...")

        # Extrai despesas da tabela
        despesas = await page.evaluate("""
            () => {
                const despesas = [];
                const table = document.querySelector('table');

                if (!table) return despesas;

                const headers = Array.from(table.querySelectorAll('thead th'))
                    .map(th => th.textContent.trim());

                const rows = table.querySelectorAll('tbody tr');
                rows.forEach(row => {
                    const cells = row.querySelectorAll('td');
                    if (cells.length > 0) {
                        const despesa = {};
                        headers.forEach((header, i) => {
                            if (cells[i]) {
                                despesa[header] = cells[i].textContent.trim();
                            }
                        });
                        if (Object.keys(despesa).length > 0) {
                            despesas.push(despesa);
                        }
                    }
                });

                return despesas;
            }
        """)

        new_despesas = [d for d in despesas if d not in result['despesas']]
        result['despesas'].extend(new_despesas)
        print(f"[INFO] Página {page_num}: {len(new_despesas)} despesas (total: {len(result['despesas'])})")

        # Tenta ir para próxima página
        try:
            next_btn = await page.query_selector('a.paginate_button.next:not(.disabled)')
            if not next_btn:
                break

            is_disabled = await next_btn.get_attribute('class')
            if 'disabled' in (is_disabled or ''):
                break

            await next_btn.click()
            await asyncio.sleep(3)
            page_num += 1

            # Limite de segurança
            if page_num > 50:
                print(f"[WARN] Atingido limite de 50 páginas")
                break
        except:
            break

    # Calcula totais
    total_valor = 0
    for despesa in result['despesas']:
        valor_str = despesa.get('Valor', '0').replace('R$', '').replace('.', '').replace(',', '.').strip()
        try:
            total_valor += float(valor_str)
        except:
            pass

    result['totais']['total_despesas'] = len(result['despesas'])
    result['totais']['valor_total'] = total_valor

    print(f"[SUCCESS] {len(result['despesas'])} despesas encontradas, total: R$ {total_valor:,.2f}")

    return result


async def main():
    if len(sys.argv) > 1 and sys.argv[1] == '--from-emendas':
        # Extrai CNPJs das emendas
        print("=" * 60)
        print("EXTRAÇÃO DE CNPJs DAS EMENDAS")
        print("=" * 60)

        favorecidos = extract_cnpjs_from_emendas()

        if not favorecidos:
            print("[ERROR] Nenhum CNPJ encontrado nas emendas")
            return

        # Salva lista de favorecidos
        favorecidos_file = DATA_DIR / "favorecidos_emendas.json"
        with open(favorecidos_file, 'w', encoding='utf-8') as f:
            json.dump(favorecidos, f, ensure_ascii=False, indent=2)
        print(f"[INFO] Lista salva em: {favorecidos_file}")

        # Mostra top 10
        print("\n" + "=" * 60)
        print("TOP 10 FAVORECIDOS POR VALOR")
        print("=" * 60)
        for i, fav in enumerate(favorecidos[:10], 1):
            print(f"{i}. {fav['nome']}")
            print(f"   CNPJ: {fav['cnpj_formatado']}")
            print(f"   Valor: R$ {fav['valor_total']:,.2f}")
            print(f"   Emendas: {len(fav['emendas'])}")
            print()

        # Pergunta se quer continuar com o scraping
        print("\n" + "=" * 60)
        resposta = input(f"Deseja fazer scrape das despesas dos top {min(10, len(favorecidos))} favorecidos? [s/N] ")

        if resposta.lower() != 's':
            print("Cancelado.")
            return

        # Scrape dos top N
        top_n = min(10, len(favorecidos))

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            context = await browser.new_context(
                viewport={'width': 1920, 'height': 1080},
                user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
            )
            page = await context.new_page()

            for i, fav in enumerate(favorecidos[:top_n], 1):
                print(f"\n{'='*60}")
                print(f"[{i}/{top_n}] Processando: {fav['nome']}")
                print(f"{'='*60}")

                result = await scrape_despesas_favorecido(
                    page,
                    fav['cnpj'],
                    fav['nome']
                )

                # Salva resultado
                output_file = DATA_DIR / f"despesas_{fav['cnpj']}.json"
                with open(output_file, 'w', encoding='utf-8') as f:
                    json.dump(result, f, ensure_ascii=False, indent=2)
                print(f"[SAVED] {output_file}")

                # Upload para S3 se habilitado
                if S3_ENABLED:
                    try:
                        helper = S3Helper()
                        s3_key = f"despesas_favorecidos/despesas_{fav['cnpj']}.json"
                        helper.upload_json(result, s3_key)
                        print(f"[S3] Uploaded to {s3_key}")
                    except Exception as e:
                        print(f"[WARN] Failed to upload to S3: {e}")

                # Aguarda entre requisições
                await asyncio.sleep(2)

            await browser.close()

    elif len(sys.argv) > 1:
        # CNPJ específico
        cnpj = sys.argv[1]
        nome = sys.argv[2] if len(sys.argv) > 2 else ""

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            context = await browser.new_context(
                viewport={'width': 1920, 'height': 1080},
                user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
            )
            page = await context.new_page()

            result = await scrape_despesas_favorecido(page, cnpj, nome)

            # Salva resultado
            cnpj_limpo = re.sub(r'[^\d]', '', cnpj)
            output_file = DATA_DIR / f"despesas_{cnpj_limpo}.json"
            with open(output_file, 'w', encoding='utf-8') as f:
                json.dump(result, f, ensure_ascii=False, indent=2)

            print(f"\n[SAVED] {output_file}")
            await browser.close()

    else:
        print("Uso:")
        print("  python scrape_despesas_favorecido.py --from-emendas")
        print("  python scrape_despesas_favorecido.py [CNPJ] [Nome]")


if __name__ == "__main__":
    asyncio.run(main())

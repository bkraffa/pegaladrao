#!/usr/bin/env python3
"""
Scraper para Portal da Transparência - Detalhe de Emendas

Este script usa Playwright para extrair os documentos detalhados de emendas parlamentares,
incluindo empenhos, liquidações, pagamentos e favorecidos.

Uso:
    source ../venv/bin/activate
    python scrape_emendas.py [codigo_emenda]
"""

import asyncio
import json
import sys
import os
from pathlib import Path
from datetime import datetime

# Adiciona o diretório do venv ao path se necessário
sys.path.insert(0, str(Path(__file__).parent.parent / "venv" / "lib" / "python3.12" / "site-packages"))

from playwright.async_api import async_playwright, TimeoutError as PlaywrightTimeoutError

# Import S3 helper (optional, only if configured)
try:
    from s3_helper import upload_scraped_emenda
    S3_ENABLED = os.getenv('TATU_S3_ENABLED', 'false').lower() == 'true'
except ImportError:
    S3_ENABLED = False
    print("[WARN] S3 helper not available, files will only be saved locally")

# Diretório base do projeto
BASE_DIR = Path(__file__).parent.parent
DATA_DIR = BASE_DIR / "data" / "raw" / "transparencia" / "emendas_detalhes"


async def scrape_emenda_detalhe(page, codigo_emenda: str) -> dict:
    """
    Extrai dados detalhados de uma emenda do Portal da Transparência.

    URL: https://portaldatransparencia.gov.br/emendas/detalhe?codigoEmenda={codigo}
    """
    url = f"https://portaldatransparencia.gov.br/emendas/detalhe?codigoEmenda={codigo_emenda}"

    print(f"[INFO] Acessando: {url}")

    try:
        await page.goto(url, wait_until="networkidle", timeout=60000)
    except PlaywrightTimeoutError:
        print(f"[WARN] Timeout ao carregar página, tentando continuar...")

    # Aceita cookies se o banner aparecer
    try:
        cookie_btn = await page.query_selector('button:has-text("Aceitar todos"), .aceitar-cookies, #aceitar-cookies')
        if cookie_btn:
            await cookie_btn.click()
            print("[INFO] Cookies aceitos")
            await asyncio.sleep(1)
    except:
        pass

    # Espera a página carregar
    await asyncio.sleep(2)

    # Scroll para baixo para carregar todo conteúdo
    await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    await asyncio.sleep(1)
    await page.evaluate("window.scrollTo(0, 0)")
    await asyncio.sleep(1)

    result = {
        "codigo_emenda": codigo_emenda,
        "url": url,
        "scraped_at": datetime.now().isoformat(),
        "info_basica": {},
        "documentos": [],
        "totais": {}
    }

    # Extrai informações básicas da emenda
    try:
        info_basica = await page.evaluate("""
            () => {
                const info = {};

                // Tenta extrair título da página
                const titulo = document.querySelector('h1');
                if (titulo) info.titulo = titulo.textContent.trim();

                // Extrai todos os blocos de informação (estrutura do Portal da Transparência)
                // Procura por padrões: label em um elemento, valor no próximo
                const allText = document.body.innerText;

                // Padrões específicos do Portal
                const patterns = [
                    /Autor\\s*da\\s*Emenda[:\\s]*([^\\n]+)/i,
                    /Tipo\\s*de\\s*Emenda[:\\s]*([^\\n]+)/i,
                    /Localidade\\s*da\\s*Emenda[:\\s]*([^\\n]+)/i,
                    /Ano\\s*da\\s*Emenda[:\\s]*([^\\n]+)/i,
                    /Código\\s*da\\s*Emenda[:\\s]*([^\\n]+)/i,
                    /Valor\\s*da\\s*Emenda\\s*Empenhad[oa][:\\s]*R?\\$?\\s*([\\d.,]+)/i,
                    /Valor\\s*da\\s*Emenda\\s*Liquidad[oa][:\\s]*R?\\$?\\s*([\\d.,]+)/i,
                    /Valor\\s*da\\s*Emenda\\s*Pag[oa][:\\s]*R?\\$?\\s*([\\d.,]+)/i,
                    /Valor\\s*Restos\\s*a\\s*Pagar\\s*Inscrit[oa][:\\s]*R?\\$?\\s*([\\d.,]+)/i,
                    /Valor\\s*Restos\\s*a\\s*Pagar\\s*Cancelad[oa][:\\s]*R?\\$?\\s*([\\d.,]+)/i,
                    /Valor\\s*Restos\\s*a\\s*Pagar\\s*Pag[oa][:\\s]*R?\\$?\\s*([\\d.,]+)/i,
                    /Programa[:\\s]*([^\\n]+)/i,
                    /Ação[:\\s]*([^\\n]+)/i,
                    /Função[:\\s]*([^\\n]+)/i,
                    /Subfunção[:\\s]*([^\\n]+)/i
                ];

                patterns.forEach(pattern => {
                    const match = allText.match(pattern);
                    if (match) {
                        const key = pattern.source.split('[')[0].replace(/\\\\s\\*/g, ' ').trim();
                        info[key] = match[1].trim();
                    }
                });

                // Extrai campos da estrutura HTML
                document.querySelectorAll('.dado, .info-box, [class*="detalhe"]').forEach(el => {
                    const label = el.querySelector('.rotulo, .label, small, .titulo-campo');
                    const valor = el.querySelector('.valor, .conteudo, .texto-campo');
                    if (label && valor) {
                        info[label.textContent.trim().replace(':', '')] = valor.textContent.trim();
                    }
                });

                // Extrai valores monetários dos cards (formato específico do Portal)
                document.querySelectorAll('.card, .box-valor, .indicador').forEach(card => {
                    const text = card.innerText;
                    const lines = text.split('\\n').filter(l => l.trim());
                    for (let i = 0; i < lines.length - 1; i++) {
                        if (lines[i+1] && lines[i+1].match(/R\\$|\\d+[.,]\\d+/)) {
                            info[lines[i].trim()] = lines[i+1].trim();
                        }
                    }
                });

                // Procura por elementos específicos de valor monetário
                document.querySelectorAll('[class*="valor"], [class*="money"], [class*="currency"]').forEach(el => {
                    const prevEl = el.previousElementSibling;
                    if (prevEl) {
                        const label = prevEl.textContent.trim();
                        const value = el.textContent.trim();
                        if (label && value && value.match(/R\\$|\\d/)) {
                            info[label.replace(':', '')] = value;
                        }
                    }
                });

                // Extrai valores do cabeçalho de emenda (estrutura específica do Portal)
                // Formato: Autor/Emenda, Tipo de Emenda, etc em blocos
                const headerBlocks = document.querySelectorAll('.detalhe, [class*="detalhe"], .info-emenda');
                headerBlocks.forEach(block => {
                    const labels = block.querySelectorAll('strong, b, .rotulo, .label-campo');
                    labels.forEach(label => {
                        const nextSibling = label.nextSibling || label.nextElementSibling;
                        if (nextSibling) {
                            const value = nextSibling.textContent?.trim() || '';
                            if (value) {
                                info[label.textContent.trim().replace(':', '')] = value;
                            }
                        }
                    });
                });

                // Extrai valores monetários diretamente do texto (formato "Label\\nR$ X.XXX,XX")
                const pageText = document.body.innerText;
                const valorPatterns = [
                    /Valor da Emenda \\(Empenhado\\)[\\s\\n]*R\\$\\s*([\\d.,]+)/,
                    /Valor da Emenda \\(Liquidado\\)[\\s\\n]*R\\$\\s*([\\d.,]+)/,
                    /Valor da Emenda \\(Pago\\)[\\s\\n]*R\\$\\s*([\\d.,]+)/,
                    /Valor Restos a Pagar Inscritos[\\s\\n]*R\\$\\s*([\\d.,]+)/,
                    /Valor Restos a Pagar Cancelados[\\s\\n]*R\\$\\s*([\\d.,]+)/,
                    /Valor Restos a Pagar Pagos[\\s\\n]*R\\$\\s*([\\d.,]+)/
                ];
                valorPatterns.forEach(pattern => {
                    const match = pageText.match(pattern);
                    if (match) {
                        const key = pattern.source.split('[')[0].replace(/\\\\/g, '').replace('(', '').replace(')', '');
                        info[key] = 'R$ ' + match[1];
                    }
                });

                // Extração direta dos valores visíveis na página
                document.querySelectorAll('p, div, span').forEach(el => {
                    const text = el.innerText || '';
                    // Verifica se o texto contém um label seguido de valor
                    if (text.includes('Valor da Emenda') || text.includes('Valor Restos')) {
                        const lines = text.split('\\n').map(l => l.trim()).filter(l => l);
                        for (let i = 0; i < lines.length - 1; i++) {
                            if (lines[i].includes('Valor') && lines[i+1].match(/R\\$/)) {
                                info[lines[i]] = lines[i+1];
                            }
                        }
                    }
                });

                // Tenta extrair da estrutura de lista de definições
                document.querySelectorAll('dl').forEach(dl => {
                    const dts = dl.querySelectorAll('dt');
                    const dds = dl.querySelectorAll('dd');
                    dts.forEach((dt, i) => {
                        if (dds[i]) {
                            info[dt.textContent.trim().replace(':', '')] = dds[i].textContent.trim();
                        }
                    });
                });

                return info;
            }
        """)
        result["info_basica"] = info_basica
        print(f"[INFO] Info básica extraída: {len(info_basica)} campos")
    except Exception as e:
        print(f"[WARN] Erro ao extrair info básica: {e}")

    # Extrai a tabela de documentos (empenhos, liquidações, pagamentos)
    try:
        # IMPORTANTE: Expande a seção "DOCUMENTOS RELACIONADOS" (accordion)
        try:
            # Clica especificamente no accordion de documentos usando texto exato
            clicked = await page.evaluate("""
                async () => {
                    // Procura por elementos que contenham "DOCUMENTOS RELACIONADOS"
                    const allElements = document.querySelectorAll('*');
                    for (const el of allElements) {
                        const text = el.textContent || '';
                        if (text.includes('DOCUMENTOS RELACIONADOS') &&
                            !text.includes('CONVÊNIOS') &&
                            el.offsetParent !== null) {  // elemento visível
                            // Verifica se é um elemento clicável (header de accordion)
                            if (el.tagName === 'BUTTON' ||
                                el.classList.contains('accordion-header') ||
                                el.getAttribute('data-bs-toggle') === 'collapse' ||
                                el.getAttribute('role') === 'button' ||
                                el.closest('.accordion-header')) {
                                el.click();
                                return 'clicked: ' + el.tagName + ' - ' + el.className;
                            }
                        }
                    }

                    // Tenta uma abordagem alternativa - procura pelo texto e clica no pai
                    const xpath = "//div[contains(text(), 'DOCUMENTOS RELACIONADOS')]";
                    const result = document.evaluate(xpath, document, null, XPathResult.FIRST_ORDERED_NODE_TYPE, null);
                    if (result.singleNodeValue) {
                        let el = result.singleNodeValue;
                        // Sobe na árvore procurando um elemento clicável
                        for (let i = 0; i < 5; i++) {
                            if (el.onclick || el.tagName === 'BUTTON' || el.getAttribute('role') === 'button') {
                                el.click();
                                return 'clicked parent: ' + el.tagName;
                            }
                            el = el.parentElement;
                            if (!el) break;
                        }
                        // Se não encontrou, clica no elemento original mesmo
                        result.singleNodeValue.click();
                        return 'clicked original';
                    }
                    return 'not found';
                }
            """)
            print(f"[INFO] Resultado do clique no accordion: {clicked}")
            await asyncio.sleep(3)  # Espera a animação e carregamento

            # Segunda tentativa: clica diretamente usando locator com texto
            try:
                doc_header = page.locator('text=DOCUMENTOS RELACIONADOS').first
                await doc_header.click()
                print("[INFO] Clicou via locator de texto")
                await asyncio.sleep(3)
            except:
                pass

        except Exception as e:
            print(f"[DEBUG] Erro ao expandir accordions: {e}")

        # Scroll para a seção de documentos
        await page.evaluate("""
            const docSection = document.querySelector('[class*="documento"], #documentos');
            if (docSection) docSection.scrollIntoView();
        """)
        await asyncio.sleep(2)

        # Tenta clicar em abas para mostrar diferentes tipos de documentos
        try:
            tabs = await page.query_selector_all('.nav-tabs a, .tab-link, [role="tab"], .nav-link')
            for tab in tabs:
                tab_text = await tab.text_content()
                if tab_text and any(word in tab_text.lower() for word in ['documento', 'empenho', 'pagamento', 'liquidação', 'todos']):
                    print(f"[INFO] Clicando na aba: {tab_text.strip()}")
                    try:
                        await tab.click()
                        await asyncio.sleep(2)
                    except:
                        pass
        except Exception as e:
            print(f"[DEBUG] Erro ao navegar abas: {e}")

        # Tenta clicar para expandir todos os documentos se necessário
        try:
            expand_buttons = await page.query_selector_all('button.expandir, .btn-expandir, [data-toggle="collapse"], .btn-ver-mais')
            for btn in expand_buttons[:10]:
                try:
                    await btn.click()
                    await asyncio.sleep(0.5)
                except:
                    pass
        except:
            pass

        # Aguarda mais um pouco para os dados carregarem
        await asyncio.sleep(2)

        # Tenta mudar o número de itens por página para ver todos
        try:
            select_pagination = await page.query_selector('select[name*="length"], select.tamanho-pagina, [id*="pageSize"]')
            if select_pagination:
                await select_pagination.select_option(value="100")
                print("[INFO] Alterado para 100 itens por página")
                await asyncio.sleep(2)
        except:
            pass

        # Função para extrair documentos da página atual
        all_documentos = []

        # Loop de paginação
        page_num = 1
        while True:
            print(f"[INFO] Extraindo página {page_num} de documentos...")

            # Extrai documentos da tabela
            documentos = await page.evaluate("""
            () => {
                const docs = [];

                // Procura tabelas de documentos
                const tables = document.querySelectorAll('table');

                tables.forEach(table => {
                    const headers = Array.from(table.querySelectorAll('thead th, tr:first-child th')).map(th => th.textContent.trim());

                    // Pula tabelas sem headers relevantes
                    if (headers.length === 0) return;

                    const rows = table.querySelectorAll('tbody tr');
                    rows.forEach(row => {
                        const cells = row.querySelectorAll('td');
                        if (cells.length > 0) {
                            const doc = {};
                            headers.forEach((header, i) => {
                                if (cells[i]) {
                                    doc[header] = cells[i].textContent.trim();
                                }
                            });
                            if (Object.keys(doc).length > 0) {
                                docs.push(doc);
                            }
                        }
                    });
                });

                // Também procura cards ou listas de documentos
                const cards = document.querySelectorAll('.card-documento, .documento-item, .empenho-item');
                cards.forEach(card => {
                    const doc = {};
                    const fields = card.querySelectorAll('.campo, .field, [data-campo]');
                    fields.forEach(field => {
                        const label = field.getAttribute('data-campo') || field.querySelector('.label')?.textContent?.trim();
                        const value = field.querySelector('.valor, .value')?.textContent?.trim() || field.textContent?.trim();
                        if (label && value) {
                            doc[label] = value;
                        }
                    });
                    if (Object.keys(doc).length > 0) {
                        docs.push(doc);
                    }
                });

                return docs;
            }
        """)

            # Adiciona documentos desta página
            new_docs = [d for d in documentos if d not in all_documentos]
            all_documentos.extend(new_docs)
            print(f"[INFO] Página {page_num}: {len(new_docs)} novos documentos (total: {len(all_documentos)})")

            # Tenta ir para próxima página
            try:
                next_btn = await page.query_selector('a.paginate_button.next:not(.disabled), .pagination .next:not(.disabled), button[aria-label="Next"]')
                if next_btn:
                    is_disabled = await next_btn.get_attribute('class')
                    if is_disabled and 'disabled' in is_disabled:
                        break
                    await next_btn.click()
                    await asyncio.sleep(2)
                    page_num += 1
                    if page_num > 10:  # Limite de segurança
                        break
                else:
                    break
            except:
                break

        result["documentos"] = all_documentos

        # Extrai totais se disponíveis
        totais = await page.evaluate("""
            () => {
                const totais = {};

                // Procura elementos com valores totais
                const totalElements = document.querySelectorAll('.total, .valor-total, [class*="total"]');
                totalElements.forEach(el => {
                    const text = el.textContent.trim();
                    // Procura por valores monetários
                    const match = text.match(/R\\$\\s*([\\d.,]+)/);
                    if (match) {
                        const label = el.previousElementSibling?.textContent?.trim() || 'total';
                        totais[label] = text;
                    }
                });

                return totais;
            }
        """)
        result["totais"] = totais

    except Exception as e:
        print(f"[WARN] Erro ao extrair documentos: {e}")

    # Se não encontrou documentos na tabela, tenta abordagem alternativa
    if len(result["documentos"]) == 0:
        print("[INFO] Tentando abordagem alternativa para extrair dados...")
        try:
            # Extrai todo o texto estruturado da página
            all_data = await page.evaluate("""
                () => {
                    const data = {
                        all_text: document.body.innerText,
                        tables_html: []
                    };

                    // Captura HTML das tabelas para análise posterior
                    document.querySelectorAll('table').forEach(table => {
                        data.tables_html.push(table.outerHTML);
                    });

                    return data;
                }
            """)
            result["raw_text"] = all_data.get("all_text", "")[:10000]  # Limita tamanho
            result["tables_html"] = all_data.get("tables_html", [])
        except Exception as e:
            print(f"[WARN] Erro na abordagem alternativa: {e}")

    return result


async def scrape_emenda_api(page, codigo_emenda: str) -> dict:
    """
    Intercepta chamadas de API do Portal da Transparência para capturar dados JSON diretamente.
    """
    api_responses = []

    async def handle_response(response):
        if "api" in response.url.lower() or "json" in response.url.lower():
            try:
                data = await response.json()
                api_responses.append({
                    "url": response.url,
                    "data": data
                })
            except:
                pass

    page.on("response", handle_response)

    url = f"https://portaldatransparencia.gov.br/emendas/detalhe?codigoEmenda={codigo_emenda}"

    try:
        await page.goto(url, wait_until="networkidle", timeout=60000)
    except PlaywrightTimeoutError:
        pass

    await asyncio.sleep(5)  # Espera mais para capturar todas as chamadas de API

    return {
        "codigo_emenda": codigo_emenda,
        "api_responses": api_responses
    }


async def extract_empenhos_from_table(page) -> list:
    """
    Extrai especificamente os empenhos da tabela de documentos.
    """
    # Espera a tabela de empenhos
    try:
        await page.wait_for_selector('table', timeout=10000)
    except:
        return []

    empenhos = await page.evaluate("""
        () => {
            const empenhos = [];

            // Encontra todas as linhas de tabela
            const rows = document.querySelectorAll('tbody tr');

            rows.forEach(row => {
                const cells = row.querySelectorAll('td');
                if (cells.length >= 5) {  // Verifica se tem células suficientes
                    const empenho = {
                        codigo: cells[0]?.textContent?.trim() || '',
                        tipo_documento: cells[1]?.textContent?.trim() || '',
                        data: cells[2]?.textContent?.trim() || '',
                        favorecido: cells[3]?.textContent?.trim() || '',
                        valor: cells[4]?.textContent?.trim() || '',
                        situacao: cells[5]?.textContent?.trim() || ''
                    };

                    // Só adiciona se tiver algum dado válido
                    if (empenho.codigo || empenho.favorecido || empenho.valor) {
                        empenhos.push(empenho);
                    }
                }
            });

            return empenhos;
        }
    """)

    return empenhos


async def get_all_parlamentar_emendas(page, autor_cpf_cnpj: str) -> list:
    """
    Busca todas as emendas de um parlamentar específico.
    """
    url = f"https://portaldatransparencia.gov.br/emendas?paginacaoSimples=true&tamanhoPagina=100&ordenarPor=ano&direcao=desc&de={autor_cpf_cnpj}"

    print(f"[INFO] Buscando emendas do autor: {url}")

    try:
        await page.goto(url, wait_until="networkidle", timeout=60000)
    except:
        pass

    await asyncio.sleep(3)

    emendas = await page.evaluate("""
        () => {
            const emendas = [];
            const rows = document.querySelectorAll('table tbody tr, .lista-emendas .item');

            rows.forEach(row => {
                const link = row.querySelector('a[href*="emendas/detalhe"]');
                if (link) {
                    const href = link.getAttribute('href');
                    const match = href.match(/codigoEmenda=([\\d]+)/);
                    if (match) {
                        emendas.push({
                            codigo: match[1],
                            texto: row.textContent.trim().substring(0, 200)
                        });
                    }
                }
            });

            return emendas;
        }
    """)

    return emendas


async def main():
    """
    Função principal do scraper.
    """
    # Cria diretório de dados se não existir
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    # Código da emenda de teste ou passado como argumento
    if len(sys.argv) > 1:
        codigo_emenda = sys.argv[1]
    else:
        # Emenda de exemplo do usuário
        codigo_emenda = "202443590005"

    print(f"[START] Iniciando scrape da emenda: {codigo_emenda}")
    print(f"[INFO] Dados serão salvos em: {DATA_DIR}")

    async with async_playwright() as p:
        # Inicia browser
        browser = await p.chromium.launch(
            headless=True,
            args=['--no-sandbox', '--disable-setuid-sandbox']
        )

        # Cria contexto com configurações de user agent realista
        context = await browser.new_context(
            user_agent='Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            viewport={'width': 1920, 'height': 1080},
            locale='pt-BR'
        )

        page = await context.new_page()

        # Primeiro, tenta capturar chamadas de API
        print("\n[PHASE 1] Capturando chamadas de API...")
        api_data = await scrape_emenda_api(page, codigo_emenda)

        if api_data["api_responses"]:
            print(f"[INFO] Capturadas {len(api_data['api_responses'])} respostas de API")

            # Salva dados da API
            api_file = DATA_DIR / f"emenda_{codigo_emenda}_api.json"
            with open(api_file, "w", encoding="utf-8") as f:
                json.dump(api_data, f, ensure_ascii=False, indent=2)
            print(f"[SAVED] {api_file}")

        # Depois, faz scrape tradicional
        print("\n[PHASE 2] Extraindo dados da página...")
        page2 = await context.new_page()
        detalhe_data = await scrape_emenda_detalhe(page2, codigo_emenda)

        # Salva dados extraídos
        detalhe_file = DATA_DIR / f"emenda_{codigo_emenda}_detalhe.json"
        with open(detalhe_file, "w", encoding="utf-8") as f:
            json.dump(detalhe_data, f, ensure_ascii=False, indent=2)
        print(f"[SAVED] {detalhe_file}")

        # Screenshot para debug (fullpage e também seção de documentos)
        screenshot_file = DATA_DIR / f"emenda_{codigo_emenda}_screenshot.png"
        await page2.screenshot(path=str(screenshot_file), full_page=True)
        print(f"[SAVED] {screenshot_file}")

        # Scroll até a tabela e tira screenshot
        await page2.evaluate("window.scrollTo(0, 600)")
        await asyncio.sleep(1)
        screenshot_table = DATA_DIR / f"emenda_{codigo_emenda}_tabela.png"
        await page2.screenshot(path=str(screenshot_table))
        print(f"[SAVED] {screenshot_table}")

        # Extrai HTML da página para debug
        html_file = DATA_DIR / f"emenda_{codigo_emenda}_page.html"
        html_content = await page2.content()
        with open(html_file, "w", encoding="utf-8") as f:
            f.write(html_content)
        print(f"[SAVED] {html_file}")

        # Upload para S3 se configurado
        if S3_ENABLED:
            print("\n[S3] Uploading to S3...")
            try:
                upload_scraped_emenda(codigo_emenda, DATA_DIR)
                print("[S3] Upload complete!")
            except Exception as e:
                print(f"[S3 ERROR] Failed to upload: {e}")

        # Relatório
        print("\n" + "="*60)
        print("RELATÓRIO DE EXTRAÇÃO")
        print("="*60)
        print(f"Código da emenda: {codigo_emenda}")
        print(f"Documentos encontrados: {len(detalhe_data.get('documentos', []))}")
        print(f"Respostas de API capturadas: {len(api_data.get('api_responses', []))}")
        print(f"Info básica extraída: {len(detalhe_data.get('info_basica', {}))}")

        if detalhe_data.get('totais'):
            print(f"\nTotais encontrados:")
            for k, v in detalhe_data['totais'].items():
                print(f"  {k}: {v}")

        if detalhe_data.get('documentos'):
            print(f"\nPrimeiros 3 documentos:")
            for doc in detalhe_data['documentos'][:3]:
                print(f"  - {doc}")

        await browser.close()

    print("\n[DONE] Scrape concluído!")
    return detalhe_data


async def get_parlamentar_emendas_from_cache(autor_nome: str) -> list:
    """
    Busca emendas de um parlamentar nos arquivos JSON já baixados.
    """
    emendas_dir = BASE_DIR / "data" / "raw" / "transparencia" / "emendas"
    all_emendas = []

    for year_file in emendas_dir.glob("emendas_*.json"):
        try:
            with open(year_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    emendas = data
                else:
                    emendas = data.get("emendas", [])

                for e in emendas:
                    autor = e.get("autor", "") or e.get("nomeAutor", "")
                    if autor_nome.upper() in autor.upper():
                        all_emendas.append(e)
        except Exception as ex:
            print(f"[WARN] Erro ao ler {year_file}: {ex}")

    return all_emendas


async def batch_scrape_parlamentar(nome_parlamentar: str, max_emendas: int = 10):
    """
    Faz scrape de todas as emendas de um parlamentar.
    """
    print(f"\n[BATCH] Buscando emendas do parlamentar: {nome_parlamentar}")

    # Busca emendas do cache
    emendas = await get_parlamentar_emendas_from_cache(nome_parlamentar)
    print(f"[BATCH] Encontradas {len(emendas)} emendas no cache")

    if not emendas:
        print("[BATCH] Nenhuma emenda encontrada")
        return []

    # Limita número de emendas
    emendas_to_scrape = emendas[:max_emendas]
    print(f"[BATCH] Processando {len(emendas_to_scrape)} emendas")

    results = []

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=['--no-sandbox', '--disable-setuid-sandbox']
        )

        context = await browser.new_context(
            user_agent='Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            viewport={'width': 1920, 'height': 1080},
            locale='pt-BR'
        )

        for i, emenda in enumerate(emendas_to_scrape):
            codigo = emenda.get("codigoEmenda")
            if not codigo:
                continue

            print(f"\n[BATCH] [{i+1}/{len(emendas_to_scrape)}] Processando emenda {codigo}")

            try:
                page = await context.new_page()
                detalhe = await scrape_emenda_detalhe(page, codigo)

                # Adiciona info do cache
                detalhe["info_cache"] = emenda

                # Salva resultado
                output_file = DATA_DIR / f"emenda_{codigo}_detalhe.json"
                with open(output_file, "w", encoding="utf-8") as f:
                    json.dump(detalhe, f, ensure_ascii=False, indent=2)

                results.append(detalhe)
                print(f"[BATCH] Sucesso: {len(detalhe.get('documentos', []))} documentos")

                await page.close()

                # Delay para não sobrecarregar o servidor
                await asyncio.sleep(2)

            except Exception as ex:
                print(f"[BATCH] Erro na emenda {codigo}: {ex}")

        await browser.close()

    # Salva resumo
    summary_file = DATA_DIR / f"batch_{nome_parlamentar.replace(' ', '_')}.json"
    with open(summary_file, "w", encoding="utf-8") as f:
        json.dump({
            "parlamentar": nome_parlamentar,
            "total_emendas": len(emendas),
            "emendas_processadas": len(results),
            "emendas": [r["codigo_emenda"] for r in results]
        }, f, ensure_ascii=False, indent=2)

    print(f"\n[BATCH] Concluído! {len(results)} emendas processadas")
    return results


async def main():
    """
    Função principal do scraper.
    """
    # Cria diretório de dados se não existir
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    # Verifica argumentos
    if len(sys.argv) > 1:
        arg = sys.argv[1]

        # Se é um código de emenda (numérico)
        if arg.isdigit():
            codigo_emenda = arg
            print(f"[START] Iniciando scrape da emenda: {codigo_emenda}")
            print(f"[INFO] Dados serão salvos em: {DATA_DIR}")

            async with async_playwright() as p:
                browser = await p.chromium.launch(
                    headless=True,
                    args=['--no-sandbox', '--disable-setuid-sandbox']
                )

                context = await browser.new_context(
                    user_agent='Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
                    viewport={'width': 1920, 'height': 1080},
                    locale='pt-BR'
                )

                page = await context.new_page()

                # Primeiro, tenta capturar chamadas de API
                print("\n[PHASE 1] Capturando chamadas de API...")
                api_data = await scrape_emenda_api(page, codigo_emenda)

                if api_data["api_responses"]:
                    print(f"[INFO] Capturadas {len(api_data['api_responses'])} respostas de API")
                    api_file = DATA_DIR / f"emenda_{codigo_emenda}_api.json"
                    with open(api_file, "w", encoding="utf-8") as f:
                        json.dump(api_data, f, ensure_ascii=False, indent=2)
                    print(f"[SAVED] {api_file}")

                # Depois, faz scrape tradicional
                print("\n[PHASE 2] Extraindo dados da página...")
                page2 = await context.new_page()
                detalhe_data = await scrape_emenda_detalhe(page2, codigo_emenda)

                # Salva dados extraídos
                detalhe_file = DATA_DIR / f"emenda_{codigo_emenda}_detalhe.json"
                with open(detalhe_file, "w", encoding="utf-8") as f:
                    json.dump(detalhe_data, f, ensure_ascii=False, indent=2)
                print(f"[SAVED] {detalhe_file}")

                # Screenshots para debug
                screenshot_file = DATA_DIR / f"emenda_{codigo_emenda}_screenshot.png"
                await page2.screenshot(path=str(screenshot_file), full_page=True)
                print(f"[SAVED] {screenshot_file}")

                await page2.evaluate("window.scrollTo(0, 600)")
                await asyncio.sleep(1)
                screenshot_table = DATA_DIR / f"emenda_{codigo_emenda}_tabela.png"
                await page2.screenshot(path=str(screenshot_table))
                print(f"[SAVED] {screenshot_table}")

                html_file = DATA_DIR / f"emenda_{codigo_emenda}_page.html"
                html_content = await page2.content()
                with open(html_file, "w", encoding="utf-8") as f:
                    f.write(html_content)
                print(f"[SAVED] {html_file}")

                # Relatório
                print("\n" + "="*60)
                print("RELATÓRIO DE EXTRAÇÃO")
                print("="*60)
                print(f"Código da emenda: {codigo_emenda}")
                print(f"Documentos encontrados: {len(detalhe_data.get('documentos', []))}")
                print(f"Respostas de API capturadas: {len(api_data.get('api_responses', []))}")
                print(f"Info básica extraída: {len(detalhe_data.get('info_basica', {}))}")

                if detalhe_data.get('documentos'):
                    print(f"\nPrimeiros 3 documentos:")
                    for doc in detalhe_data['documentos'][:3]:
                        print(f"  - {doc}")

                await browser.close()

            print("\n[DONE] Scrape concluído!")
            return detalhe_data

        # Se é um nome de parlamentar (para batch)
        else:
            nome_parlamentar = arg
            max_emendas = int(sys.argv[2]) if len(sys.argv) > 2 else 10
            await batch_scrape_parlamentar(nome_parlamentar, max_emendas)

    else:
        # Emenda de exemplo
        codigo_emenda = "202443590005"
        print(f"[INFO] Uso: python scrape_emendas.py <codigo_emenda>")
        print(f"[INFO] Ou: python scrape_emendas.py <nome_parlamentar> [max_emendas]")
        print(f"[INFO] Exemplo: python scrape_emendas.py 'DR. BENJAMIM' 5")
        print(f"\n[INFO] Executando com emenda de exemplo: {codigo_emenda}")
        # Redireciona para execução com o código de exemplo
        sys.argv = [sys.argv[0], codigo_emenda]
        await main()


if __name__ == "__main__":
    asyncio.run(main())

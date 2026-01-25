#!/usr/bin/env python3
"""
Scraper for detailed emenda documents from Portal da Transparência.

Each emenda page contains multiple documents:
- Empenhos (commitments)
- Liquidações (settlements)
- Pagamentos (payments)
- Notas de Empenho
- Favorecidos (beneficiaries)
- Contratos vinculados

This builds a complete money trail for fraud analysis.

Usage:
    python scrape_emenda_docs.py <codigo_emenda>
    python scrape_emenda_docs.py 202443590005

Example URL:
    https://portaldatransparencia.gov.br/emendas/detalhe?codigoEmenda=202443590005
"""

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse, parse_qs
from dataclasses import dataclass, asdict
from collections import defaultdict

# Dependencies
try:
    import requests
    from bs4 import BeautifulSoup
except ImportError:
    print("Installing dependencies...")
    os.system(f"{sys.executable} -m pip install requests beautifulsoup4 lxml")
    import requests
    from bs4 import BeautifulSoup

# Configuration
SCRIPT_DIR = Path(__file__).parent
PROJECT_DIR = SCRIPT_DIR.parent
DATA_DIR = PROJECT_DIR / "data"
RAW_DIR = DATA_DIR / "raw" / "transparencia" / "emendas_detalhadas"
RAW_DIR.mkdir(parents=True, exist_ok=True)

BASE_URL = "https://portaldatransparencia.gov.br"
API_BASE = "https://api.portaldatransparencia.gov.br/api-de-dados"

# Session with proper headers
SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Cache-Control": "max-age=0",
})


def log(message: str):
    """Print timestamped log message."""
    timestamp = datetime.now().strftime("%H:%M:%S")
    print(f"[{timestamp}] {message}")


@dataclass
class Documento:
    """Represents a financial document."""
    tipo: str  # EMPENHO, LIQUIDACAO, PAGAMENTO
    numero: str
    data: str
    valor: float
    favorecido_cpf_cnpj: str
    favorecido_nome: str
    observacao: str = ""
    fonte_recurso: str = ""
    elemento_despesa: str = ""
    documento_vinculado: str = ""
    url: str = ""


@dataclass
class EmendaDetalhada:
    """Complete emenda with all documents."""
    codigo: str
    ano: int
    tipo: str
    autor: str
    autor_id: str
    partido: str
    uf: str
    funcao: str
    subfuncao: str
    programa: str
    acao: str
    localidade: str
    valor_empenhado: float
    valor_liquidado: float
    valor_pago: float
    valor_restos_pagar: float
    documentos: List[Documento]
    favorecidos: List[Dict]
    # Money flow
    fluxo_dinheiro: List[Dict]  # [{de, para, valor, data, tipo}]
    # Metadata
    url: str
    data_extracao: str


class EmendaScraper:
    """Scraper for emenda documents."""

    def __init__(self, use_api: bool = False, api_key: str = None):
        self.use_api = use_api
        self.api_key = api_key
        self.session = SESSION

        if api_key:
            self.session.headers['chave-api-dados'] = api_key

    def get_emenda_url(self, codigo: str) -> str:
        """Build emenda detail URL."""
        return f"{BASE_URL}/emendas/detalhe?codigoEmenda={codigo}"

    def fetch_page(self, url: str, retries: int = 3) -> Optional[str]:
        """Fetch page with retries."""
        for attempt in range(retries):
            try:
                log(f"Fetching: {url}")
                response = self.session.get(url, timeout=30)

                if response.status_code == 403:
                    log("Got 403 - trying with different headers...")
                    # Try with minimal headers
                    response = requests.get(url, headers={
                        "User-Agent": "Mozilla/5.0 (compatible; research bot)"
                    }, timeout=30)

                if response.status_code == 200:
                    return response.text

                log(f"Status {response.status_code}, retrying...")
                time.sleep(2 ** attempt)

            except Exception as e:
                log(f"Error: {e}, retrying...")
                time.sleep(2 ** attempt)

        return None

    def fetch_api_data(self, endpoint: str, params: Dict = None) -> Optional[Dict]:
        """Fetch data from API."""
        if not self.api_key:
            log("API key required for API access")
            return None

        url = f"{API_BASE}/{endpoint}"
        try:
            response = self.session.get(url, params=params, timeout=30)
            if response.status_code == 200:
                return response.json()
            log(f"API returned {response.status_code}")
        except Exception as e:
            log(f"API error: {e}")

        return None

    def parse_currency(self, text: str) -> float:
        """Parse Brazilian currency format."""
        if not text:
            return 0.0
        # Remove R$, spaces, and handle thousands/decimal
        text = re.sub(r'[R$\s]', '', text)
        text = text.replace('.', '').replace(',', '.')
        try:
            return float(text)
        except:
            return 0.0

    def extract_emenda_header(self, soup: BeautifulSoup) -> Dict:
        """Extract emenda header information."""
        header = {}

        # Try to find main info sections
        info_sections = soup.find_all(['div', 'section'], class_=re.compile(r'info|detail|header|resumo'))

        # Look for labeled fields
        for label_elem in soup.find_all(['dt', 'label', 'th', 'span'], string=re.compile(r'Código|Tipo|Autor|Função|Valor', re.I)):
            label = label_elem.get_text(strip=True).lower()
            # Find associated value
            value_elem = label_elem.find_next(['dd', 'td', 'span', 'div'])
            if value_elem:
                value = value_elem.get_text(strip=True)

                if 'código' in label:
                    header['codigo'] = value
                elif 'tipo' in label:
                    header['tipo'] = value
                elif 'autor' in label:
                    header['autor'] = value
                elif 'função' in label:
                    header['funcao'] = value
                elif 'valor empenhado' in label:
                    header['valor_empenhado'] = self.parse_currency(value)
                elif 'valor liquidado' in label:
                    header['valor_liquidado'] = self.parse_currency(value)
                elif 'valor pago' in label:
                    header['valor_pago'] = self.parse_currency(value)

        return header

    def extract_documents_table(self, soup: BeautifulSoup) -> List[Documento]:
        """Extract documents from tables."""
        documents = []

        # Find all tables
        tables = soup.find_all('table')

        for table in tables:
            # Get headers
            headers = []
            header_row = table.find('thead')
            if header_row:
                headers = [th.get_text(strip=True).lower() for th in header_row.find_all(['th', 'td'])]

            # Get rows
            tbody = table.find('tbody') or table
            for row in tbody.find_all('tr'):
                cells = row.find_all(['td', 'th'])
                if not cells or len(cells) < 2:
                    continue

                # Create document from row
                row_data = {}
                for i, cell in enumerate(cells):
                    if i < len(headers):
                        row_data[headers[i]] = cell.get_text(strip=True)
                    else:
                        row_data[f'col_{i}'] = cell.get_text(strip=True)

                # Try to identify document type
                doc_type = 'DESCONHECIDO'
                numero = ''
                data = ''
                valor = 0.0
                favorecido_cpf = ''
                favorecido_nome = ''

                for key, val in row_data.items():
                    key_lower = key.lower() if key else ''

                    if 'empenho' in key_lower:
                        doc_type = 'EMPENHO'
                        if re.match(r'\d', val):
                            numero = val
                    elif 'liquidação' in key_lower or 'liquidacao' in key_lower:
                        doc_type = 'LIQUIDACAO'
                    elif 'pagamento' in key_lower:
                        doc_type = 'PAGAMENTO'
                    elif 'número' in key_lower or 'numero' in key_lower or 'documento' in key_lower:
                        numero = val
                    elif 'data' in key_lower:
                        data = val
                    elif 'valor' in key_lower:
                        valor = self.parse_currency(val)
                    elif 'favorecido' in key_lower or 'beneficiário' in key_lower:
                        # Try to extract CPF/CNPJ
                        cpf_match = re.search(r'\d{3}\.?\d{3}\.?\d{3}-?\d{2}', val)
                        cnpj_match = re.search(r'\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}', val)
                        if cnpj_match:
                            favorecido_cpf = re.sub(r'\D', '', cnpj_match.group())
                        elif cpf_match:
                            favorecido_cpf = re.sub(r'\D', '', cpf_match.group())
                        favorecido_nome = re.sub(r'[\d\.\-/]', '', val).strip()
                    elif 'cpf' in key_lower or 'cnpj' in key_lower:
                        favorecido_cpf = re.sub(r'\D', '', val)
                    elif 'nome' in key_lower:
                        favorecido_nome = val

                if numero or valor > 0:
                    documents.append(Documento(
                        tipo=doc_type,
                        numero=numero,
                        data=data,
                        valor=valor,
                        favorecido_cpf_cnpj=favorecido_cpf,
                        favorecido_nome=favorecido_nome,
                    ))

        return documents

    def extract_favorecidos(self, soup: BeautifulSoup) -> List[Dict]:
        """Extract beneficiaries list."""
        favorecidos = []

        # Look for favorecidos section
        fav_section = soup.find(string=re.compile(r'favorecido|beneficiário', re.I))

        if fav_section:
            parent = fav_section.find_parent(['div', 'section', 'table'])
            if parent:
                # Extract from table or list
                for item in parent.find_all(['tr', 'li', 'div']):
                    text = item.get_text(strip=True)
                    cpf_cnpj_match = re.search(r'(\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}|\d{3}\.?\d{3}\.?\d{3}-?\d{2})', text)
                    valor_match = re.search(r'R\$\s*([\d\.,]+)', text)

                    if cpf_cnpj_match:
                        favorecidos.append({
                            'cpf_cnpj': re.sub(r'\D', '', cpf_cnpj_match.group()),
                            'nome': re.sub(r'[\d\.\-/R\$]', '', text)[:100].strip(),
                            'valor': self.parse_currency(valor_match.group(1)) if valor_match else 0,
                        })

        return favorecidos

    def build_money_flow(self, documents: List[Documento], emenda_codigo: str, autor: str) -> List[Dict]:
        """Build money flow graph from documents."""
        flows = []

        # Group documents by favorecido
        by_favorecido = defaultdict(list)
        for doc in documents:
            if doc.favorecido_cpf_cnpj:
                by_favorecido[doc.favorecido_cpf_cnpj].append(doc)

        # Create flows: Autor -> Emenda -> Favorecido
        for cpf_cnpj, docs in by_favorecido.items():
            total_valor = sum(d.valor for d in docs)
            nome = docs[0].favorecido_nome if docs else ''

            # Flow from author to emenda
            flows.append({
                'de': f"PARLAMENTAR#{autor}",
                'para': f"EMENDA#{emenda_codigo}",
                'valor': total_valor,
                'tipo': 'AUTORIA',
            })

            # Flow from emenda to favorecido
            flows.append({
                'de': f"EMENDA#{emenda_codigo}",
                'para': f"FAVORECIDO#{cpf_cnpj}",
                'valor': total_valor,
                'nome_favorecido': nome,
                'tipo': 'PAGAMENTO',
                'num_documentos': len(docs),
            })

            # Detail flows by document type
            for doc in docs:
                if doc.valor > 0:
                    flows.append({
                        'de': f"EMENDA#{emenda_codigo}",
                        'para': f"FAVORECIDO#{cpf_cnpj}",
                        'valor': doc.valor,
                        'tipo': doc.tipo,
                        'data': doc.data,
                        'numero_doc': doc.numero,
                    })

        return flows

    def scrape_emenda(self, codigo: str) -> Optional[EmendaDetalhada]:
        """Scrape complete emenda details."""
        url = self.get_emenda_url(codigo)
        html = self.fetch_page(url)

        if not html:
            log(f"Could not fetch emenda page: {codigo}")
            return None

        soup = BeautifulSoup(html, 'lxml')

        # Extract header info
        header = self.extract_emenda_header(soup)

        # Extract documents
        documents = self.extract_documents_table(soup)
        log(f"Found {len(documents)} documents")

        # Extract favorecidos
        favorecidos = self.extract_favorecidos(soup)
        log(f"Found {len(favorecidos)} favorecidos")

        # Build money flow
        autor = header.get('autor', '')
        flows = self.build_money_flow(documents, codigo, autor)

        return EmendaDetalhada(
            codigo=codigo,
            ano=int(codigo[:4]) if codigo[:4].isdigit() else 0,
            tipo=header.get('tipo', ''),
            autor=autor,
            autor_id='',
            partido='',
            uf='',
            funcao=header.get('funcao', ''),
            subfuncao='',
            programa='',
            acao='',
            localidade='',
            valor_empenhado=header.get('valor_empenhado', 0),
            valor_liquidado=header.get('valor_liquidado', 0),
            valor_pago=header.get('valor_pago', 0),
            valor_restos_pagar=0,
            documentos=[asdict(d) for d in documents],
            favorecidos=favorecidos,
            fluxo_dinheiro=flows,
            url=url,
            data_extracao=datetime.now().isoformat(),
        )

    def scrape_from_api(self, codigo: str) -> Optional[Dict]:
        """
        Try to get emenda data from API.

        API endpoints (require key):
        - /emendas?codigoEmenda={codigo}
        - /emendas/{codigo}/documentos
        """
        if not self.api_key:
            return None

        # Try emendas endpoint
        data = self.fetch_api_data('emendas', {'codigoEmenda': codigo})
        if data:
            log(f"Got API data: {len(data)} records")
            return data

        return None


def main():
    parser = argparse.ArgumentParser(description='Scrape emenda documents')
    parser.add_argument('codigo', help='Código da emenda (ex: 202443590005)')
    parser.add_argument('--api-key', help='API key for Portal da Transparência')
    parser.add_argument('--output', help='Output file path')
    args = parser.parse_args()

    log(f"Scraping emenda: {args.codigo}")

    scraper = EmendaScraper(api_key=args.api_key)

    # Try API first if key provided
    if args.api_key:
        api_data = scraper.scrape_from_api(args.codigo)
        if api_data:
            output_file = args.output or str(RAW_DIR / f"emenda_{args.codigo}_api.json")
            with open(output_file, 'w', encoding='utf-8') as f:
                json.dump(api_data, f, ensure_ascii=False, indent=2)
            log(f"Saved API data to: {output_file}")

    # Scrape webpage
    emenda = scraper.scrape_emenda(args.codigo)

    if emenda:
        output_file = args.output or str(RAW_DIR / f"emenda_{args.codigo}.json")
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(asdict(emenda), f, ensure_ascii=False, indent=2)
        log(f"Saved to: {output_file}")

        # Summary
        log("=" * 50)
        log(f"Emenda: {emenda.codigo}")
        log(f"Autor: {emenda.autor}")
        log(f"Valor Empenhado: R$ {emenda.valor_empenhado:,.2f}")
        log(f"Valor Pago: R$ {emenda.valor_pago:,.2f}")
        log(f"Documentos: {len(emenda.documentos)}")
        log(f"Favorecidos: {len(emenda.favorecidos)}")
        log(f"Fluxos de dinheiro: {len(emenda.fluxo_dinheiro)}")
        log("=" * 50)
    else:
        log("Failed to scrape emenda")
        log("Note: The portal may require an API key or have rate limiting.")
        log("Try registering at: http://portaldatransparencia.gov.br/api-de-dados/cadastrar-email")


if __name__ == "__main__":
    main()

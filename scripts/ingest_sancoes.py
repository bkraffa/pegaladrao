#!/usr/bin/env python3
"""
Ingestor de dados de sanções da CGU (CEIS, CNEP, CEPIM).

Este script busca dados de empresas e pessoas impedidas de contratar
com o poder público, permitindo identificar fornecedores com histórico
de irregularidades.

Cadastros:
- CEIS: Cadastro de Empresas Inidôneas e Suspensas
- CNEP: Cadastro Nacional de Empresas Punidas
- CEPIM: Cadastro de Entidades Privadas sem Fins Lucrativos Impedidas
"""

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Optional
from collections import defaultdict

import requests

# Configure paths
SCRIPT_DIR = Path(__file__).parent
PROJECT_DIR = SCRIPT_DIR.parent
DATA_DIR = PROJECT_DIR / "data"
CACHE_DIR = DATA_DIR / "cache"
RAW_DIR = DATA_DIR / "raw" / "cgu" / "sancoes"

# API Configuration
BASE_URL = "https://api.portaldatransparencia.gov.br/api-de-dados"


def log(message: str, level: str = "INFO"):
    """Log message with timestamp."""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{timestamp}] [{level}] {message}")


def save_json(data: Any, path: Path) -> None:
    """Save data as JSON file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, default=str)
    log(f"Saved {len(data) if isinstance(data, list) else 1} records to {path}")


def load_json(path: Path) -> Any:
    """Load JSON file."""
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def get_api_key() -> str:
    """Get API key from environment."""
    api_key = os.environ.get("TRANSPARENCIA_API_KEY", "")
    if not api_key:
        # Try loading from .env file
        env_path = PROJECT_DIR / ".env"
        if env_path.exists():
            with open(env_path) as f:
                for line in f:
                    if line.startswith("TRANSPARENCIA_API_KEY="):
                        api_key = line.split("=", 1)[1].strip()
                        break
    return api_key


def fetch_sancoes(
    endpoint: str,
    api_key: str,
    cnpj: str = None,
    cpf: str = None,
    pagina: int = 1,
    quantidade: int = 500,
) -> list:
    """
    Fetch sanctions data from Portal da Transparência.
    
    Args:
        endpoint: API endpoint (ceis, cnep, cepim)
        api_key: API key
        cnpj: Optional CNPJ to filter
        cpf: Optional CPF to filter
        pagina: Page number
        quantidade: Items per page
    
    Returns:
        List of sanction records
    """
    url = f"{BASE_URL}/{endpoint}"
    headers = {
        "Accept": "application/json",
        "chave-api-dados": api_key,
    }
    params = {
        "pagina": pagina,
    }
    
    if cnpj:
        params["cnpjSancionado"] = cnpj
    if cpf:
        params["cpfSancionado"] = cpf
    
    try:
        response = requests.get(url, headers=headers, params=params, timeout=60)
        response.raise_for_status()
        data = response.json()
        
        if isinstance(data, list):
            return data
        return data.get("dados", data.get("registros", []))
        
    except requests.exceptions.HTTPError as e:
        if e.response.status_code == 404:
            return []
        log(f"HTTP error fetching {endpoint}: {e}", "ERROR")
        raise
    except Exception as e:
        log(f"Error fetching {endpoint}: {e}", "ERROR")
        return []


def check_empresa_sancionada(cnpj: str, api_key: str = None) -> dict:
    """
    Check if a company has any sanctions.
    
    Args:
        cnpj: Company CNPJ (numbers only)
        api_key: Optional API key
    
    Returns:
        Dictionary with sanction status and details
    """
    if not api_key:
        api_key = get_api_key()
    
    if not api_key:
        return {"error": "API key not configured"}
    
    # Normalize CNPJ
    cnpj = "".join(c for c in cnpj if c.isdigit())
    
    result = {
        "cnpj": cnpj,
        "sancionado": False,
        "total_sancoes": 0,
        "ceis": [],
        "cnep": [],
        "cepim": [],
        "consulta_timestamp": datetime.now().isoformat(),
    }
    
    # Check CEIS
    ceis = fetch_sancoes("ceis", api_key, cnpj=cnpj)
    if ceis:
        result["ceis"] = ceis
        result["total_sancoes"] += len(ceis)
    
    # Check CNEP
    cnep = fetch_sancoes("cnep", api_key, cnpj=cnpj)
    if cnep:
        result["cnep"] = cnep
        result["total_sancoes"] += len(cnep)
    
    # Check CEPIM
    cepim = fetch_sancoes("cepim", api_key, cnpj=cnpj)
    if cepim:
        result["cepim"] = cepim
        result["total_sancoes"] += len(cepim)
    
    result["sancionado"] = result["total_sancoes"] > 0
    
    return result


def ingest_all_sancoes(api_key: str = None) -> dict:
    """
    Ingest all available sanctions from CEIS, CNEP, and CEPIM.
    
    This downloads the complete databases for local analysis.
    """
    if not api_key:
        api_key = get_api_key()
    
    if not api_key:
        log("TRANSPARENCIA_API_KEY not set. Cannot proceed.", "ERROR")
        return {"status": "error", "reason": "no_api_key"}
    
    log("Starting sanctions ingestion...")
    
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    results = {}
    
    for endpoint in ["ceis", "cnep", "cepim"]:
        log(f"Fetching {endpoint.upper()}...")
        all_records = []
        pagina = 1
        
        while True:
            records = fetch_sancoes(endpoint, api_key, pagina=pagina)
            
            if not records:
                break
            
            all_records.extend(records)
            log(f"  Page {pagina}: {len(records)} records (total: {len(all_records)})")
            
            if len(records) < 500:
                break
            
            pagina += 1
        
        if all_records:
            path = RAW_DIR / f"{endpoint}_{timestamp}.json"
            save_json(all_records, path)
            results[endpoint] = len(all_records)
        else:
            results[endpoint] = 0
    
    log(f"Sanctions ingestion complete: {results}")
    return results


def check_fornecedores_sancionados(api_key: str = None) -> dict:
    """
    Cross-reference all known suppliers with sanctions databases.
    
    Loads suppliers from existing data and checks each against CEIS/CNEP/CEPIM.
    """
    if not api_key:
        api_key = get_api_key()
    
    if not api_key:
        log("TRANSPARENCIA_API_KEY not set. Cannot proceed.", "ERROR")
        return {"status": "error", "reason": "no_api_key"}
    
    log("Cross-referencing suppliers with sanctions...")
    
    # Load existing supplier data from despesas
    despesas_dir = DATA_DIR / "raw" / "camara" / "despesas"
    fornecedores = set()
    
    # Collect all unique CNPJs from despesas
    for despesas_file in despesas_dir.glob("**/*.json"):
        try:
            data = load_json(despesas_file)
            for item in data:
                cnpj = item.get("cnpjCpfFornecedor", "")
                if cnpj and len(cnpj) == 14:  # CNPJ has 14 digits
                    fornecedores.add(cnpj)
        except Exception as e:
            log(f"Error loading {despesas_file}: {e}", "WARN")
    
    log(f"Found {len(fornecedores)} unique suppliers to check")
    
    # Check each supplier
    sancionados = []
    checked = 0
    
    for cnpj in fornecedores:
        result = check_empresa_sancionada(cnpj, api_key)
        checked += 1
        
        if result.get("sancionado"):
            sancionados.append(result)
            log(f"  ALERTA: {cnpj} tem {result['total_sancoes']} sanções!")
        
        if checked % 100 == 0:
            log(f"  Checked {checked}/{len(fornecedores)} suppliers...")
    
    # Save results
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output = {
        "timestamp": datetime.now().isoformat(),
        "total_fornecedores_verificados": len(fornecedores),
        "total_sancionados": len(sancionados),
        "fornecedores_sancionados": sancionados,
    }
    
    path = DATA_DIR / "curated" / f"fornecedores_sancionados_{timestamp}.json"
    save_json(output, path)
    
    log(f"Found {len(sancionados)} sanctioned suppliers out of {len(fornecedores)}")
    return output


def load_cached_sancoes() -> dict:
    """
    Load most recent cached sanctions for quick lookups.
    
    Returns dict indexed by CNPJ for O(1) lookups.
    """
    sancoes_index = defaultdict(list)
    
    for endpoint in ["ceis", "cnep", "cepim"]:
        # Find most recent file
        files = sorted(RAW_DIR.glob(f"{endpoint}_*.json"), reverse=True)
        if not files:
            continue
        
        try:
            data = load_json(files[0])
            for record in data:
                cnpj = record.get("cnpjSancionado", record.get("cpfCnpjSancionado", ""))
                cnpj = "".join(c for c in str(cnpj) if c.isdigit())
                if cnpj:
                    sancoes_index[cnpj].append({
                        "tipo": endpoint.upper(),
                        **record
                    })
        except Exception as e:
            log(f"Error loading cached {endpoint}: {e}", "WARN")
    
    return dict(sancoes_index)


def main():
    """Main entry point."""
    import argparse
    
    parser = argparse.ArgumentParser(
        description="PegaLadrão - Ingestor de Sanções CGU",
        epilog="""
Examples:
  python ingest_sancoes.py --all          # Download all sanctions databases
  python ingest_sancoes.py --check CNPJ   # Check specific CNPJ
  python ingest_sancoes.py --fornecedores # Check all known suppliers
  python ingest_sancoes.py --test         # Test API connection
        """,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    
    parser.add_argument("--all", action="store_true", help="Download all sanctions")
    parser.add_argument("--check", metavar="CNPJ", help="Check specific CNPJ")
    parser.add_argument("--fornecedores", action="store_true", help="Check all suppliers")
    parser.add_argument("--test", action="store_true", help="Test API connection")
    parser.add_argument("--api-key", help="API key override")
    
    args = parser.parse_args()
    
    api_key = args.api_key or get_api_key()
    
    if not api_key:
        log("ERROR: TRANSPARENCIA_API_KEY not found in environment or .env file", "ERROR")
        log("Get your key at: https://api.portaldatransparencia.gov.br/")
        return
    
    if args.test:
        log("Testing API connection...")
        try:
            # Try a simple request
            result = fetch_sancoes("ceis", api_key, pagina=1)
            log(f"API connection successful! Got {len(result)} records from CEIS")
        except Exception as e:
            log(f"API connection failed: {e}", "ERROR")
        return
    
    if args.check:
        cnpj = args.check
        log(f"Checking CNPJ: {cnpj}")
        result = check_empresa_sancionada(cnpj, api_key)
        print(json.dumps(result, indent=2, ensure_ascii=False, default=str))
        return
    
    if args.fornecedores:
        check_fornecedores_sancionados(api_key)
        return
    
    if args.all:
        ingest_all_sancoes(api_key)
        return
    
    # Default: show help
    parser.print_help()


if __name__ == "__main__":
    main()

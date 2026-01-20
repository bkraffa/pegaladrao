#!/usr/bin/env python3
"""
Local runner for PegaLadrão ETL pipeline.

This script allows running the ETL pipeline locally without AWS infrastructure.
"""

import argparse
import json
import logging
import os
import sys
from datetime import datetime
from pathlib import Path

# Add the common layer to Python path
SCRIPT_DIR = Path(__file__).parent
PROJECT_DIR = SCRIPT_DIR.parent
LAYER_PATH = PROJECT_DIR / "etl" / "layers" / "common" / "python"
sys.path.insert(0, str(LAYER_PATH))

# Patch utils for local storage before importing handlers
from pegaladrao.local_storage import patch_utils_for_local
patch_utils_for_local()

# Set data directory
os.environ["PEGALADRAO_DATA_DIR"] = str(PROJECT_DIR / "data")

# Configure logging
logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO"),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger("pegaladrao.runner")


def run_ingestor(source: str, **kwargs) -> dict:
    """Run a specific ingestor."""
    logger.info(f"Running ingestor: {source}")

    if source == "camara":
        from etl.ingestors.camara.handler import lambda_handler
        event = {
            "legislaturas": kwargs.get("legislaturas", [57, 56]),
            "include_senado": kwargs.get("include_senado", True),
            "enrich": kwargs.get("enrich", False),  # Skip enrichment for speed
        }
    elif source == "transparencia":
        from etl.ingestors.transparencia.handler import lambda_handler
        event = {
            "anos": kwargs.get("anos", [2024, 2023, 2022]),
            "include_pagamentos": kwargs.get("include_pagamentos", False),
        }
    elif source == "tse":
        from etl.ingestors.tse.handler import lambda_handler
        event = {
            "anos": kwargs.get("anos", [2022, 2018]),
            "include_candidatos": kwargs.get("include_candidatos", True),
            "include_doacoes": kwargs.get("include_doacoes", True),
        }
    elif source == "ibge":
        from etl.ingestors.ibge.handler import lambda_handler
        event = {
            "include_populacao": kwargs.get("include_populacao", True),
            "include_pib": kwargs.get("include_pib", True),
        }
    elif source == "receita":
        from etl.ingestors.receita.handler import lambda_handler
        event = {
            "mode": kwargs.get("mode", "reference"),
            "file_numbers": kwargs.get("file_numbers"),
        }
    else:
        raise ValueError(f"Unknown source: {source}")

    return lambda_handler(event, None)


def run_processor(processor: str, **kwargs) -> dict:
    """Run a specific processor."""
    logger.info(f"Running processor: {processor}")

    if processor == "normalize":
        from etl.processors.normalize.handler import lambda_handler
        event = {
            "entities": kwargs.get("entities", ["parlamentares", "emendas", "doacoes", "municipios"]),
        }
    elif processor == "graph_builder":
        from etl.processors.graph_builder.handler import lambda_handler
        event = {
            "nodes": kwargs.get("nodes", ["parlamentares", "emendas", "municipios"]),
            "edges": kwargs.get("edges", ["parlamentar_emenda", "emenda_municipio", "doacoes"]),
        }
    elif processor == "aggregator":
        from etl.processors.aggregator.handler import lambda_handler
        event = {}
    else:
        raise ValueError(f"Unknown processor: {processor}")

    return lambda_handler(event, None)


def run_analyzer(analyzer: str, **kwargs) -> dict:
    """Run a specific analyzer."""
    logger.info(f"Running analyzer: {analyzer}")

    if analyzer == "network_analysis":
        from etl.analyzers.network_analysis.handler import lambda_handler
        event = {
            "analyses": kwargs.get("analyses", ["pagerank", "communities"]),
            "parlamentar_id": kwargs.get("parlamentar_id"),
        }
    elif analyzer == "anomaly_detection":
        from etl.analyzers.anomaly_detection.handler import lambda_handler
        event = {}
    elif analyzer == "score_calculator":
        from etl.analyzers.score_calculator.handler import lambda_handler
        event = {}
    else:
        raise ValueError(f"Unknown analyzer: {analyzer}")

    return lambda_handler(event, None)


def cmd_ingest(args):
    """Handle ingest command."""
    sources = args.sources.split(",") if args.sources else ["camara", "ibge"]

    results = {}
    for source in sources:
        source = source.strip()
        try:
            result = run_ingestor(source)
            results[source] = result
            logger.info(f"Completed {source}: {json.dumps(result, indent=2, default=str)}")
        except Exception as e:
            logger.error(f"Error in {source}: {e}")
            results[source] = {"error": str(e)}

    return results


def cmd_process(args):
    """Handle process command."""
    processors = args.processors.split(",") if args.processors else ["normalize"]

    results = {}
    for proc in processors:
        proc = proc.strip()
        try:
            result = run_processor(proc)
            results[proc] = result
            logger.info(f"Completed {proc}: {json.dumps(result, indent=2, default=str)}")
        except Exception as e:
            logger.error(f"Error in {proc}: {e}")
            results[proc] = {"error": str(e)}

    return results


def cmd_analyze(args):
    """Handle analyze command."""
    analyzers = args.analyzers.split(",") if args.analyzers else ["network_analysis"]

    results = {}
    for analyzer in analyzers:
        analyzer = analyzer.strip()
        try:
            result = run_analyzer(analyzer)
            results[analyzer] = result
            logger.info(f"Completed {analyzer}: {json.dumps(result, indent=2, default=str)}")
        except Exception as e:
            logger.error(f"Error in {analyzer}: {e}")
            results[analyzer] = {"error": str(e)}

    return results


def cmd_pipeline(args):
    """Run the full pipeline."""
    logger.info("Running full pipeline...")

    # Step 1: Ingest
    logger.info("=" * 50)
    logger.info("STEP 1: Data Ingestion")
    logger.info("=" * 50)

    sources = ["camara", "ibge"]
    if args.include_tse:
        sources.append("tse")
    if args.include_transparencia:
        sources.append("transparencia")

    for source in sources:
        try:
            result = run_ingestor(source)
            logger.info(f"{source}: {result}")
        except Exception as e:
            logger.error(f"Error ingesting {source}: {e}")

    # Step 2: Normalize
    logger.info("=" * 50)
    logger.info("STEP 2: Data Normalization")
    logger.info("=" * 50)

    try:
        result = run_processor("normalize")
        logger.info(f"normalize: {result}")
    except Exception as e:
        logger.error(f"Error normalizing: {e}")

    # Step 3: Build Graph
    logger.info("=" * 50)
    logger.info("STEP 3: Graph Building")
    logger.info("=" * 50)

    try:
        result = run_processor("graph_builder")
        logger.info(f"graph_builder: {result}")
    except Exception as e:
        logger.error(f"Error building graph: {e}")

    # Step 4: Network Analysis
    logger.info("=" * 50)
    logger.info("STEP 4: Network Analysis")
    logger.info("=" * 50)

    try:
        result = run_analyzer("network_analysis")
        logger.info(f"network_analysis: {result}")
    except Exception as e:
        logger.error(f"Error in network analysis: {e}")

    logger.info("=" * 50)
    logger.info("Pipeline complete!")
    logger.info("=" * 50)


def main():
    parser = argparse.ArgumentParser(
        description="PegaLadrão ETL Local Runner",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Ingest data from Câmara and IBGE
  python run_local.py ingest --sources camara,ibge

  # Ingest with TSE data
  python run_local.py ingest --sources camara,ibge,tse

  # Process (normalize) data
  python run_local.py process --processors normalize

  # Build graph
  python run_local.py process --processors graph_builder

  # Run network analysis
  python run_local.py analyze --analyzers network_analysis

  # Run full pipeline
  python run_local.py pipeline

  # Run full pipeline including TSE
  python run_local.py pipeline --include-tse
        """,
    )

    subparsers = parser.add_subparsers(dest="command", help="Commands")

    # Ingest command
    ingest_parser = subparsers.add_parser("ingest", help="Run data ingestors")
    ingest_parser.add_argument(
        "--sources",
        default="camara,ibge",
        help="Comma-separated list of sources: camara,ibge,tse,transparencia,receita",
    )

    # Process command
    process_parser = subparsers.add_parser("process", help="Run data processors")
    process_parser.add_argument(
        "--processors",
        default="normalize",
        help="Comma-separated list: normalize,graph_builder,aggregator",
    )

    # Analyze command
    analyze_parser = subparsers.add_parser("analyze", help="Run analyzers")
    analyze_parser.add_argument(
        "--analyzers",
        default="network_analysis",
        help="Comma-separated list: network_analysis,anomaly_detection,score_calculator",
    )

    # Pipeline command
    pipeline_parser = subparsers.add_parser("pipeline", help="Run full pipeline")
    pipeline_parser.add_argument(
        "--include-tse",
        action="store_true",
        help="Include TSE data (campaign donations)",
    )
    pipeline_parser.add_argument(
        "--include-transparencia",
        action="store_true",
        help="Include Portal da Transparência (requires API key)",
    )

    args = parser.parse_args()

    if args.command is None:
        parser.print_help()
        return

    if args.command == "ingest":
        cmd_ingest(args)
    elif args.command == "process":
        cmd_process(args)
    elif args.command == "analyze":
        cmd_analyze(args)
    elif args.command == "pipeline":
        cmd_pipeline(args)


if __name__ == "__main__":
    main()

"""
PegaLadrão - Common utilities and models for ETL pipeline.
"""

from pegaladrao.models import (
    Parlamentar,
    Emenda,
    Empresa,
    Pessoa,
    Municipio,
    Pagamento,
    Doacao,
    Processo,
    GraphNode,
    GraphEdge,
)
from pegaladrao.utils import (
    normalize_cnpj,
    normalize_cpf,
    mask_cpf,
    normalize_name,
    remove_accents,
    calculate_age_days,
    get_s3_client,
    get_dynamodb_table,
    upload_to_s3,
    download_from_s3,
    batch_write_dynamodb,
)

__version__ = "0.1.0"

__all__ = [
    # Models
    "Parlamentar",
    "Emenda",
    "Empresa",
    "Pessoa",
    "Municipio",
    "Pagamento",
    "Doacao",
    "Processo",
    "GraphNode",
    "GraphEdge",
    # Utils
    "normalize_cnpj",
    "normalize_cpf",
    "mask_cpf",
    "normalize_name",
    "remove_accents",
    "calculate_age_days",
    "get_s3_client",
    "get_dynamodb_table",
    "upload_to_s3",
    "download_from_s3",
    "batch_write_dynamodb",
]

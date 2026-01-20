"""
Utility functions for PegaLadrão ETL pipeline.
"""

import json
import logging
import os
import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Iterator
from unicodedata import normalize

import boto3
from botocore.config import Config

logger = logging.getLogger(__name__)

# AWS clients (lazy initialization)
_s3_client = None
_dynamodb_resource = None


def get_s3_client():
    """Get or create S3 client."""
    global _s3_client
    if _s3_client is None:
        config = Config(
            retries={"max_attempts": 3, "mode": "adaptive"},
            max_pool_connections=50,
        )
        _s3_client = boto3.client("s3", config=config)
    return _s3_client


def get_dynamodb_resource():
    """Get or create DynamoDB resource."""
    global _dynamodb_resource
    if _dynamodb_resource is None:
        config = Config(
            retries={"max_attempts": 3, "mode": "adaptive"},
        )
        _dynamodb_resource = boto3.resource("dynamodb", config=config)
    return _dynamodb_resource


def get_dynamodb_table(table_name: str = None):
    """Get DynamoDB table resource."""
    if table_name is None:
        table_name = os.environ.get("GRAPH_TABLE", "pegaladrao-graph")
    return get_dynamodb_resource().Table(table_name)


def normalize_cnpj(cnpj: str) -> str:
    """
    Normalize CNPJ by removing formatting and padding to 14 digits.

    Args:
        cnpj: CNPJ string with or without formatting

    Returns:
        14-digit CNPJ string
    """
    if not cnpj:
        return ""
    # Remove non-digit characters
    digits = "".join(filter(str.isdigit, str(cnpj)))
    # Pad to 14 digits
    return digits.zfill(14)


def format_cnpj(cnpj: str) -> str:
    """
    Format CNPJ as XX.XXX.XXX/XXXX-XX.

    Args:
        cnpj: 14-digit CNPJ string

    Returns:
        Formatted CNPJ string
    """
    cnpj = normalize_cnpj(cnpj)
    if len(cnpj) != 14:
        return cnpj
    return f"{cnpj[:2]}.{cnpj[2:5]}.{cnpj[5:8]}/{cnpj[8:12]}-{cnpj[12:14]}"


def normalize_cpf(cpf: str) -> str:
    """
    Normalize CPF by removing formatting and padding to 11 digits.

    Args:
        cpf: CPF string with or without formatting

    Returns:
        11-digit CPF string
    """
    if not cpf:
        return ""
    # Remove non-digit characters
    digits = "".join(filter(str.isdigit, str(cpf)))
    # Pad to 11 digits
    return digits.zfill(11)


def mask_cpf(cpf: str) -> str:
    """
    Mask CPF for privacy (***123456**).

    Args:
        cpf: 11-digit CPF string

    Returns:
        Masked CPF string
    """
    cpf = normalize_cpf(cpf)
    if len(cpf) != 11:
        return "***********"
    return f"***{cpf[3:9]}**"


def remove_accents(text: str) -> str:
    """
    Remove accents from text.

    Args:
        text: Input text

    Returns:
        Text without accents
    """
    if not text:
        return ""
    # Normalize to NFD form (decomposed)
    normalized = normalize("NFD", text)
    # Remove combining diacritical marks
    without_accents = "".join(c for c in normalized if not (0x0300 <= ord(c) <= 0x036F))
    return without_accents


def normalize_name(name: str) -> str:
    """
    Normalize name for comparison.

    - Convert to uppercase
    - Remove accents
    - Remove extra whitespace
    - Remove common suffixes (S/A, LTDA, etc)

    Args:
        name: Input name

    Returns:
        Normalized name
    """
    if not name:
        return ""

    # Convert to uppercase and remove accents
    result = remove_accents(name.upper())

    # Remove common suffixes
    suffixes = [
        r"\s+S[\./]?A\.?$",
        r"\s+LTDA\.?$",
        r"\s+ME$",
        r"\s+EPP$",
        r"\s+EIRELI$",
        r"\s+-?\s*ME$",
        r"\s+-?\s*EPP$",
    ]
    for suffix in suffixes:
        result = re.sub(suffix, "", result)

    # Remove extra whitespace
    result = " ".join(result.split())

    return result


def calculate_age_days(start_date: date, end_date: date = None) -> int:
    """
    Calculate age in days between two dates.

    Args:
        start_date: Start date
        end_date: End date (default: today)

    Returns:
        Number of days
    """
    if end_date is None:
        end_date = date.today()

    if start_date is None:
        return 0

    return (end_date - start_date).days


def upload_to_s3(
    data: Any,
    bucket: str,
    key: str,
    content_type: str = "application/json",
) -> str:
    """
    Upload data to S3.

    Args:
        data: Data to upload (will be JSON serialized if dict/list)
        bucket: S3 bucket name
        key: S3 object key
        content_type: Content type header

    Returns:
        S3 URI of uploaded object
    """
    s3 = get_s3_client()

    if isinstance(data, (dict, list)):
        body = json.dumps(data, ensure_ascii=False, default=str)
    elif isinstance(data, str):
        body = data
    else:
        body = str(data)

    s3.put_object(
        Bucket=bucket,
        Key=key,
        Body=body.encode("utf-8"),
        ContentType=content_type,
    )

    logger.info(f"Uploaded to s3://{bucket}/{key}")
    return f"s3://{bucket}/{key}"


def download_from_s3(bucket: str, key: str) -> bytes:
    """
    Download object from S3.

    Args:
        bucket: S3 bucket name
        key: S3 object key

    Returns:
        Object content as bytes
    """
    s3 = get_s3_client()
    response = s3.get_object(Bucket=bucket, Key=key)
    return response["Body"].read()


def list_s3_objects(bucket: str, prefix: str) -> Iterator[dict]:
    """
    List objects in S3 bucket with given prefix.

    Args:
        bucket: S3 bucket name
        prefix: S3 key prefix

    Yields:
        S3 object metadata dicts
    """
    s3 = get_s3_client()
    paginator = s3.get_paginator("list_objects_v2")

    for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
        for obj in page.get("Contents", []):
            yield obj


def batch_write_dynamodb(
    table_name: str,
    items: list[dict],
    batch_size: int = 25,
) -> int:
    """
    Batch write items to DynamoDB.

    Args:
        table_name: DynamoDB table name
        items: List of items to write
        batch_size: Number of items per batch (max 25)

    Returns:
        Number of items written
    """
    dynamodb = get_dynamodb_resource()
    table = dynamodb.Table(table_name)

    written = 0

    with table.batch_writer() as batch:
        for item in items:
            # Convert Decimal to string for DynamoDB
            clean_item = _clean_item_for_dynamodb(item)
            batch.put_item(Item=clean_item)
            written += 1

    logger.info(f"Batch wrote {written} items to {table_name}")
    return written


def _clean_item_for_dynamodb(item: dict) -> dict:
    """
    Clean item for DynamoDB (handle special types).

    Args:
        item: Item dict

    Returns:
        Cleaned item dict
    """
    clean = {}
    for key, value in item.items():
        if value is None:
            continue  # Skip None values
        elif isinstance(value, float):
            clean[key] = Decimal(str(value))
        elif isinstance(value, datetime):
            clean[key] = value.isoformat()
        elif isinstance(value, date):
            clean[key] = value.isoformat()
        elif isinstance(value, dict):
            clean[key] = _clean_item_for_dynamodb(value)
        elif isinstance(value, list):
            clean[key] = [
                _clean_item_for_dynamodb(v) if isinstance(v, dict) else v
                for v in value
            ]
        else:
            clean[key] = value
    return clean


def query_dynamodb(
    table_name: str,
    pk: str,
    sk_prefix: str = None,
    index_name: str = None,
    limit: int = None,
) -> list[dict]:
    """
    Query DynamoDB table.

    Args:
        table_name: DynamoDB table name
        pk: Partition key value
        sk_prefix: Sort key prefix (optional)
        index_name: GSI name (optional)
        limit: Maximum items to return

    Returns:
        List of items
    """
    table = get_dynamodb_table(table_name)

    key_condition = boto3.dynamodb.conditions.Key("PK").eq(pk)
    if sk_prefix:
        key_condition = key_condition & boto3.dynamodb.conditions.Key("SK").begins_with(sk_prefix)

    kwargs = {"KeyConditionExpression": key_condition}
    if index_name:
        kwargs["IndexName"] = index_name
    if limit:
        kwargs["Limit"] = limit

    response = table.query(**kwargs)
    return response.get("Items", [])


def get_env(key: str, default: str = None) -> str:
    """Get environment variable with optional default."""
    value = os.environ.get(key, default)
    if value is None:
        raise ValueError(f"Environment variable {key} is required")
    return value


def chunked(iterable: list, size: int) -> Iterator[list]:
    """
    Split iterable into chunks of given size.

    Args:
        iterable: Input list
        size: Chunk size

    Yields:
        Chunks of the input list
    """
    for i in range(0, len(iterable), size):
        yield iterable[i : i + size]


class DecimalEncoder(json.JSONEncoder):
    """JSON encoder that handles Decimal types."""

    def default(self, obj):
        if isinstance(obj, Decimal):
            return float(obj)
        elif isinstance(obj, (datetime, date)):
            return obj.isoformat()
        return super().default(obj)

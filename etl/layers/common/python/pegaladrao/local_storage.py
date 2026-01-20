"""
Local storage implementation that mimics S3 API for local development.

This allows running the same ETL code locally without AWS.
"""

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

# Base path for local data storage
DATA_DIR = Path(__file__).parent.parent.parent.parent.parent.parent / "data"


def get_local_data_dir() -> Path:
    """Get the local data directory path."""
    data_dir = os.environ.get("PEGALADRAO_DATA_DIR")
    if data_dir:
        return Path(data_dir)
    return DATA_DIR


def ensure_dir(path: Path) -> None:
    """Ensure directory exists."""
    path.parent.mkdir(parents=True, exist_ok=True)


def upload_to_local(
    data: Any,
    bucket: str,
    key: str,
    content_type: str = "application/json",
) -> str:
    """
    Upload data to local filesystem (mimics S3 upload).

    Args:
        data: Data to upload (will be JSON serialized if dict/list)
        bucket: Ignored in local mode (for API compatibility)
        key: Path relative to data directory
        content_type: Content type (for compatibility)

    Returns:
        Local path of saved file
    """
    data_dir = get_local_data_dir()
    file_path = data_dir / key

    ensure_dir(file_path)

    if isinstance(data, (dict, list)):
        body = json.dumps(data, ensure_ascii=False, default=str, indent=2)
    elif isinstance(data, str):
        body = data
    else:
        body = str(data)

    file_path.write_text(body, encoding="utf-8")

    print(f"Saved to {file_path}")
    return str(file_path)


def download_from_local(bucket: str, key: str) -> bytes:
    """
    Download file from local filesystem (mimics S3 download).

    Args:
        bucket: Ignored in local mode
        key: Path relative to data directory

    Returns:
        File content as bytes
    """
    data_dir = get_local_data_dir()
    file_path = data_dir / key

    return file_path.read_bytes()


def list_local_objects(bucket: str, prefix: str) -> Iterator[dict]:
    """
    List files in local directory (mimics S3 list_objects).

    Args:
        bucket: Ignored in local mode
        prefix: Path prefix relative to data directory

    Yields:
        Dict with 'Key' field for each file
    """
    data_dir = get_local_data_dir()
    prefix_path = data_dir / prefix

    if not prefix_path.exists():
        return

    if prefix_path.is_file():
        yield {"Key": str(prefix_path.relative_to(data_dir))}
        return

    for file_path in prefix_path.rglob("*"):
        if file_path.is_file():
            yield {"Key": str(file_path.relative_to(data_dir))}


def local_batch_write(table_name: str, items: list[dict]) -> int:
    """
    Write items to local JSON file (mimics DynamoDB batch_write).

    Args:
        table_name: Used as filename
        items: Items to write

    Returns:
        Number of items written
    """
    data_dir = get_local_data_dir()
    file_path = data_dir / "graph" / f"{table_name}.json"

    ensure_dir(file_path)

    # Load existing items if file exists
    existing = []
    if file_path.exists():
        existing = json.loads(file_path.read_text())

    # Merge by PK+SK
    existing_keys = {(item.get("PK"), item.get("SK")) for item in existing}
    for item in items:
        key = (item.get("PK"), item.get("SK"))
        if key not in existing_keys:
            existing.append(item)
            existing_keys.add(key)
        else:
            # Update existing
            for i, ex in enumerate(existing):
                if (ex.get("PK"), ex.get("SK")) == key:
                    existing[i] = item
                    break

    file_path.write_text(json.dumps(existing, ensure_ascii=False, default=str, indent=2))

    print(f"Wrote {len(items)} items to {file_path}")
    return len(items)


def local_query(
    table_name: str,
    pk: str,
    sk_prefix: str = None,
    index_name: str = None,
    limit: int = None,
) -> list[dict]:
    """
    Query local JSON file (mimics DynamoDB query).

    Args:
        table_name: Filename to query
        pk: Partition key value
        sk_prefix: Sort key prefix
        index_name: Ignored in local mode
        limit: Max items to return

    Returns:
        List of matching items
    """
    data_dir = get_local_data_dir()
    file_path = data_dir / "graph" / f"{table_name}.json"

    if not file_path.exists():
        return []

    items = json.loads(file_path.read_text())

    results = []
    for item in items:
        if item.get("PK") == pk:
            if sk_prefix is None or str(item.get("SK", "")).startswith(sk_prefix):
                results.append(item)

    if limit:
        results = results[:limit]

    return results


# Patch the utils module to use local storage when running locally
def patch_utils_for_local():
    """
    Patch the utils module to use local storage instead of AWS.
    Call this at the beginning of local scripts.
    """
    from pegaladrao import utils

    utils.upload_to_s3 = upload_to_local
    utils.download_from_s3 = download_from_local
    utils.list_s3_objects = list_local_objects
    utils.batch_write_dynamodb = local_batch_write
    utils.query_dynamodb = local_query

    # Mock get_env to return local values
    original_get_env = utils.get_env

    def local_get_env(key: str, default: str = None) -> str:
        local_defaults = {
            "DATA_LAKE_BUCKET": "local",
            "GRAPH_TABLE": "pegaladrao-graph",
        }
        return os.environ.get(key, local_defaults.get(key, default))

    utils.get_env = local_get_env

    print("Patched utils for local storage mode")

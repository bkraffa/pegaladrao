#!/usr/bin/env python3
"""
S3 Helper Module for Tatu Project

Provides utilities for:
- Uploading files to S3 with automatic compression
- Managing lifecycle and storage tiers
- Syncing local data to S3
- Cost-optimized storage strategies
"""

import boto3
import gzip
import json
import os
import shutil
from pathlib import Path
from typing import Optional, Union, Dict, Any
from datetime import datetime
import hashlib

# Configuration
BUCKET_NAME = os.getenv('TATU_S3_BUCKET', 'tatu-data-production')
AWS_REGION = os.getenv('AWS_REGION', 'sa-east-1')

# Storage paths in S3
S3_PATHS = {
    'raw': 'raw/',
    'scraped_json': 'scraped/emendas/json/',
    'scraped_screenshots': 'scraped/emendas/screenshots/',
    'scraped_html': 'scraped/emendas/html/',
    'processed': 'processed/',
    'curated': 'processed/curated/',
    'cache': 'cache/',
    'graph': 'processed/graph/',
}


class S3Helper:
    """Helper class for S3 operations with cost optimization."""

    def __init__(self, bucket_name: str = BUCKET_NAME, region: str = AWS_REGION):
        """Initialize S3 client."""
        self.bucket_name = bucket_name
        self.region = region
        self.s3 = boto3.client('s3', region_name=region)
        self.s3_resource = boto3.resource('s3', region_name=region)

    def upload_file(
        self,
        local_path: Union[str, Path],
        s3_key: str,
        compress: bool = True,
        storage_class: str = 'INTELLIGENT_TIERING',
        metadata: Optional[Dict[str, str]] = None,
        delete_local: bool = False,
    ) -> bool:
        """
        Upload file to S3 with optional compression.

        Args:
            local_path: Local file path
            s3_key: S3 object key (path in bucket)
            compress: Whether to gzip compress before upload (default: True for JSON/CSV)
            storage_class: S3 storage class (INTELLIGENT_TIERING, STANDARD, etc)
            metadata: Custom metadata dict
            delete_local: Delete local file after successful upload

        Returns:
            True if successful, False otherwise
        """
        local_path = Path(local_path)

        if not local_path.exists():
            print(f"[ERROR] File not found: {local_path}")
            return False

        # Auto-detect if compression is beneficial
        should_compress = compress and local_path.suffix in ['.json', '.csv', '.txt', '.html']

        try:
            extra_args = {
                'StorageClass': storage_class,
            }

            if metadata:
                extra_args['Metadata'] = metadata

            # Add file hash for integrity
            file_hash = self._calculate_md5(local_path)
            if 'Metadata' not in extra_args:
                extra_args['Metadata'] = {}
            extra_args['Metadata']['md5'] = file_hash
            extra_args['Metadata']['original-name'] = local_path.name
            extra_args['Metadata']['upload-timestamp'] = datetime.now().isoformat()

            if should_compress:
                # Compress to temp file
                temp_gz = Path(f'/tmp/{local_path.name}.gz')
                with open(local_path, 'rb') as f_in:
                    with gzip.open(temp_gz, 'wb', compresslevel=9) as f_out:
                        shutil.copyfileobj(f_in, f_out)

                # Set content encoding
                extra_args['ContentEncoding'] = 'gzip'

                # Determine content type
                if local_path.suffix == '.json':
                    extra_args['ContentType'] = 'application/json'
                elif local_path.suffix == '.csv':
                    extra_args['ContentType'] = 'text/csv'
                elif local_path.suffix == '.html':
                    extra_args['ContentType'] = 'text/html'

                # Upload compressed file
                s3_key_final = f"{s3_key}.gz" if not s3_key.endswith('.gz') else s3_key
                self.s3.upload_file(str(temp_gz), self.bucket_name, s3_key_final, ExtraArgs=extra_args)

                # Cleanup temp file
                temp_gz.unlink()

                original_size = local_path.stat().st_size
                compressed_size = Path(temp_gz).stat().st_size if temp_gz.exists() else 0
                savings = ((original_size - compressed_size) / original_size * 100) if original_size > 0 else 0

                print(f"[UPLOAD] {s3_key_final} (compressed {savings:.1f}% from {original_size/1024:.1f}KB to {compressed_size/1024:.1f}KB)")
            else:
                # Upload as-is
                # Set content type for images
                if local_path.suffix in ['.png', '.jpg', '.jpeg']:
                    extra_args['ContentType'] = f'image/{local_path.suffix[1:]}'

                self.s3.upload_file(str(local_path), self.bucket_name, s3_key, ExtraArgs=extra_args)
                print(f"[UPLOAD] {s3_key} ({local_path.stat().st_size/1024:.1f}KB)")

            # Delete local file if requested
            if delete_local:
                local_path.unlink()
                print(f"[DELETE] Local file deleted: {local_path}")

            return True

        except Exception as e:
            print(f"[ERROR] Failed to upload {local_path}: {e}")
            return False

    def upload_json(
        self,
        data: Any,
        s3_key: str,
        storage_class: str = 'INTELLIGENT_TIERING',
    ) -> bool:
        """
        Upload JSON data directly (without saving to disk first).

        Args:
            data: Python object to serialize as JSON
            s3_key: S3 object key
            storage_class: S3 storage class

        Returns:
            True if successful
        """
        try:
            # Serialize to JSON
            json_str = json.dumps(data, ensure_ascii=False, indent=2)
            json_bytes = json_str.encode('utf-8')

            # Compress
            compressed = gzip.compress(json_bytes, compresslevel=9)

            # Upload
            s3_key_final = f"{s3_key}.gz" if not s3_key.endswith('.gz') else s3_key
            self.s3.put_object(
                Bucket=self.bucket_name,
                Key=s3_key_final,
                Body=compressed,
                ContentType='application/json',
                ContentEncoding='gzip',
                StorageClass=storage_class,
                Metadata={
                    'upload-timestamp': datetime.now().isoformat(),
                    'original-size': str(len(json_bytes)),
                    'compressed-size': str(len(compressed)),
                }
            )

            savings = ((len(json_bytes) - len(compressed)) / len(json_bytes) * 100)
            print(f"[UPLOAD] {s3_key_final} (compressed {savings:.1f}%)")
            return True

        except Exception as e:
            print(f"[ERROR] Failed to upload JSON: {e}")
            return False

    def download_file(
        self,
        s3_key: str,
        local_path: Union[str, Path],
        decompress: bool = True,
    ) -> bool:
        """
        Download file from S3 with automatic decompression.

        Args:
            s3_key: S3 object key
            local_path: Local destination path
            decompress: Automatically decompress gzip files

        Returns:
            True if successful
        """
        local_path = Path(local_path)
        local_path.parent.mkdir(parents=True, exist_ok=True)

        try:
            # Download
            self.s3.download_file(self.bucket_name, s3_key, str(local_path))

            # Decompress if needed
            if decompress and s3_key.endswith('.gz'):
                decompressed_path = Path(str(local_path).replace('.gz', ''))
                with gzip.open(local_path, 'rb') as f_in:
                    with open(decompressed_path, 'wb') as f_out:
                        shutil.copyfileobj(f_in, f_out)
                local_path.unlink()  # Remove .gz file
                print(f"[DOWNLOAD] {s3_key} -> {decompressed_path}")
            else:
                print(f"[DOWNLOAD] {s3_key} -> {local_path}")

            return True

        except Exception as e:
            print(f"[ERROR] Failed to download {s3_key}: {e}")
            return False

    def sync_directory(
        self,
        local_dir: Union[str, Path],
        s3_prefix: str,
        patterns: Optional[list] = None,
        compress: bool = True,
        delete_local: bool = False,
    ) -> Dict[str, int]:
        """
        Sync local directory to S3.

        Args:
            local_dir: Local directory path
            s3_prefix: S3 prefix (folder path)
            patterns: List of file patterns to include (e.g., ['*.json', '*.csv'])
            compress: Compress files before upload
            delete_local: Delete local files after upload

        Returns:
            Dict with upload statistics
        """
        local_dir = Path(local_dir)
        stats = {'uploaded': 0, 'failed': 0, 'bytes': 0}

        if not local_dir.exists():
            print(f"[ERROR] Directory not found: {local_dir}")
            return stats

        # Find files
        if patterns:
            files = []
            for pattern in patterns:
                files.extend(local_dir.rglob(pattern))
        else:
            files = list(local_dir.rglob('*'))

        # Filter only files
        files = [f for f in files if f.is_file()]

        print(f"[SYNC] Uploading {len(files)} files from {local_dir} to s3://{self.bucket_name}/{s3_prefix}")

        for file_path in files:
            # Calculate relative path
            rel_path = file_path.relative_to(local_dir)
            s3_key = f"{s3_prefix}/{rel_path}".replace('\\', '/')

            # Upload
            if self.upload_file(file_path, s3_key, compress=compress, delete_local=delete_local):
                stats['uploaded'] += 1
                stats['bytes'] += file_path.stat().st_size
            else:
                stats['failed'] += 1

        print(f"[SYNC] Complete: {stats['uploaded']} uploaded, {stats['failed']} failed, {stats['bytes']/1024/1024:.1f}MB")
        return stats

    def list_objects(self, prefix: str, max_keys: int = 1000) -> list:
        """List objects in S3 bucket with given prefix."""
        try:
            response = self.s3.list_objects_v2(
                Bucket=self.bucket_name,
                Prefix=prefix,
                MaxKeys=max_keys,
            )
            return response.get('Contents', [])
        except Exception as e:
            print(f"[ERROR] Failed to list objects: {e}")
            return []

    def delete_object(self, s3_key: str) -> bool:
        """Delete object from S3."""
        try:
            self.s3.delete_object(Bucket=self.bucket_name, Key=s3_key)
            print(f"[DELETE] s3://{self.bucket_name}/{s3_key}")
            return True
        except Exception as e:
            print(f"[ERROR] Failed to delete {s3_key}: {e}")
            return False

    def _calculate_md5(self, file_path: Path) -> str:
        """Calculate MD5 hash of file."""
        hash_md5 = hashlib.md5()
        with open(file_path, "rb") as f:
            for chunk in iter(lambda: f.read(4096), b""):
                hash_md5.update(chunk)
        return hash_md5.hexdigest()

    def get_bucket_size(self, prefix: Optional[str] = None) -> Dict[str, Any]:
        """Get size statistics for bucket or prefix."""
        try:
            cloudwatch = boto3.client('cloudwatch', region_name=self.region)

            # Get bucket size metric from CloudWatch
            response = cloudwatch.get_metric_statistics(
                Namespace='AWS/S3',
                MetricName='BucketSizeBytes',
                Dimensions=[
                    {'Name': 'BucketName', 'Value': self.bucket_name},
                    {'Name': 'StorageType', 'Value': 'StandardStorage'},
                ],
                StartTime=datetime.now().replace(hour=0, minute=0, second=0),
                EndTime=datetime.now(),
                Period=86400,
                Statistics=['Average'],
            )

            if response['Datapoints']:
                size_bytes = response['Datapoints'][0]['Average']
                return {
                    'size_bytes': size_bytes,
                    'size_mb': size_bytes / 1024 / 1024,
                    'size_gb': size_bytes / 1024 / 1024 / 1024,
                }

            return {'size_bytes': 0, 'size_mb': 0, 'size_gb': 0}

        except Exception as e:
            print(f"[ERROR] Failed to get bucket size: {e}")
            return {'size_bytes': 0, 'size_mb': 0, 'size_gb': 0}


# Convenience functions
def upload_scraped_emenda(emenda_id: str, data_dir: Path) -> bool:
    """
    Upload scraped emenda data to S3.

    Uploads:
    - JSON data (compressed, kept permanently)
    - Screenshots (uncompressed, deleted after 30 days by lifecycle)
    - HTML (compressed, deleted after 30 days by lifecycle)
    """
    helper = S3Helper()

    json_file = data_dir / f"emenda_{emenda_id}_detalhe.json"
    screenshot_file = data_dir / f"emenda_{emenda_id}_screenshot.png"
    screenshot_table = data_dir / f"emenda_{emenda_id}_tabela.png"
    html_file = data_dir / f"emenda_{emenda_id}_page.html"

    success = True

    # Upload JSON (compressed, delete local)
    if json_file.exists():
        success &= helper.upload_file(
            json_file,
            f"{S3_PATHS['scraped_json']}emenda_{emenda_id}_detalhe.json",
            compress=True,
            delete_local=True,
        )

    # Upload screenshots (no compression, delete local)
    if screenshot_file.exists():
        success &= helper.upload_file(
            screenshot_file,
            f"{S3_PATHS['scraped_screenshots']}emenda_{emenda_id}_screenshot.png",
            compress=False,
            delete_local=True,
        )

    if screenshot_table.exists():
        success &= helper.upload_file(
            screenshot_table,
            f"{S3_PATHS['scraped_screenshots']}emenda_{emenda_id}_tabela.png",
            compress=False,
            delete_local=True,
        )

    # Upload HTML (compressed, delete local)
    if html_file.exists():
        success &= helper.upload_file(
            html_file,
            f"{S3_PATHS['scraped_html']}emenda_{emenda_id}_page.html",
            compress=True,
            delete_local=True,
        )

    return success


def sync_all_data_to_s3(data_dir: Path = Path(__file__).parent.parent / 'data'):
    """Sync all local data to S3."""
    helper = S3Helper()

    print("=" * 60)
    print("Syncing Tatu Data to S3")
    print("=" * 60)

    # Sync raw data
    raw_dir = data_dir / 'raw'
    if raw_dir.exists():
        helper.sync_directory(raw_dir, 'raw', compress=True, delete_local=False)

    # Sync processed data
    processed_dir = data_dir / 'processed'
    if processed_dir.exists():
        helper.sync_directory(processed_dir, 'processed', compress=True, delete_local=False)

    # Sync curated data
    curated_dir = data_dir / 'curated'
    if curated_dir.exists():
        helper.sync_directory(curated_dir, 'processed/curated', compress=True, delete_local=False)

    # Sync graph data
    graph_dir = data_dir / 'graph'
    if graph_dir.exists():
        helper.sync_directory(graph_dir, 'processed/graph', compress=True, delete_local=False)

    print("=" * 60)
    print("Sync Complete!")
    print("=" * 60)


if __name__ == '__main__':
    import sys

    if len(sys.argv) < 2:
        print("Usage:")
        print("  python s3_helper.py sync          # Sync all data to S3")
        print("  python s3_helper.py upload <file> <s3_key>")
        print("  python s3_helper.py download <s3_key> <local_path>")
        print("  python s3_helper.py list <prefix>")
        sys.exit(1)

    command = sys.argv[1]

    if command == 'sync':
        sync_all_data_to_s3()
    elif command == 'upload' and len(sys.argv) >= 4:
        helper = S3Helper()
        helper.upload_file(sys.argv[2], sys.argv[3])
    elif command == 'download' and len(sys.argv) >= 4:
        helper = S3Helper()
        helper.download_file(sys.argv[2], sys.argv[3])
    elif command == 'list' and len(sys.argv) >= 3:
        helper = S3Helper()
        objects = helper.list_objects(sys.argv[2])
        for obj in objects:
            print(f"{obj['Key']} - {obj['Size']/1024:.1f}KB - {obj['LastModified']}")
    else:
        print(f"Unknown command: {command}")
        sys.exit(1)

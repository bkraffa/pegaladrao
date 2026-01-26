#!/usr/bin/env python3
"""
Batch scraping script for Tatu project.

Designed to run on EC2 Spot instances for large-scale scraping.

Usage:
    python scrape_batch.py --top 10                    # Top 10 parlamentares
    python scrape_batch.py --all                       # All parlamentares
    python scrape_batch.py --parlamentar "NOME" --max 50  # Specific parlamentar
    python scrape_batch.py --resume batch_12345.json   # Resume interrupted batch
"""

import asyncio
import argparse
import json
import os
import sys
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Optional

# Add path for imports
sys.path.insert(0, str(Path(__file__).parent))

from scrape_emendas import scrape_emenda_detalhe, get_parlamentar_emendas_from_cache
from playwright.async_api import async_playwright

# Import S3 helper
try:
    from s3_helper import S3Helper, upload_scraped_emenda
    S3_ENABLED = True
except:
    S3_ENABLED = False
    print("[WARN] S3 not configured, will save locally only")

# Directories
BASE_DIR = Path(__file__).parent.parent
DATA_DIR = BASE_DIR / "data"
SCRAPED_DIR = DATA_DIR / "raw" / "transparencia" / "emendas_detalhes"
BATCH_DIR = BASE_DIR / "data" / "batch_progress"

SCRAPED_DIR.mkdir(parents=True, exist_ok=True)
BATCH_DIR.mkdir(parents=True, exist_ok=True)


def download_emendas_from_s3():
    """Download emendas files from S3 if they don't exist locally."""
    if not S3_ENABLED:
        return False

    emendas_dir = DATA_DIR / "raw" / "transparencia" / "emendas"
    emendas_dir.mkdir(parents=True, exist_ok=True)

    try:
        import boto3
        import gzip

        s3 = boto3.client('s3')
        bucket = os.environ.get('TATU_S3_BUCKET')

        if not bucket:
            print("[WARN] TATU_S3_BUCKET not set, skipping S3 download")
            return False

        print("[INFO] Downloading emendas files from S3...")

        # List all emendas files in S3
        try:
            response = s3.list_objects_v2(
                Bucket=bucket,
                Prefix='raw/transparencia/emendas/emendas_'
            )

            if 'Contents' not in response:
                print("[WARN] No emendas files found in S3")
                return False

            # Download each file
            for obj in response['Contents']:
                s3_key = obj['Key']
                filename = Path(s3_key).name

                # Extract year from filename (e.g., emendas_2024_timestamp.json.gz)
                if not filename.startswith('emendas_'):
                    continue

                parts = filename.split('_')
                if len(parts) < 2:
                    continue

                year = parts[1]
                local_gz = emendas_dir / filename
                local_json = emendas_dir / f"emendas_{year}.json"

                # Skip if already exists
                if local_json.exists():
                    continue

                try:
                    # Download from S3
                    print(f"  - Downloading {filename}...")
                    s3.download_file(bucket, s3_key, str(local_gz))

                    # Decompress
                    with gzip.open(local_gz, 'rb') as f_in:
                        with open(local_json, 'wb') as f_out:
                            f_out.write(f_in.read())

                    # Remove compressed file
                    local_gz.unlink()
                    print(f"  ✓ Downloaded and decompressed emendas_{year}.json")
                except Exception as e:
                    print(f"  ✗ Failed to download {filename}: {e}")
        except Exception as e:
            print(f"  ✗ Failed to list S3 objects: {e}")

        print("[INFO] Emendas files ready")
        return True
    except Exception as e:
        print(f"[ERROR] Failed to download from S3: {e}")
        return False


class BatchScraper:
    """Batch scraping manager with progress tracking and resume capability."""

    def __init__(self, batch_id: Optional[str] = None):
        self.batch_id = batch_id or f"batch_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        self.progress_file = BATCH_DIR / f"{self.batch_id}.json"
        self.stats = {
            'batch_id': self.batch_id,
            'started_at': datetime.now().isoformat(),
            'total': 0,
            'completed': 0,
            'failed': 0,
            'skipped': 0,
            'emendas_processed': [],
            'emendas_failed': [],
            'parlamentares': {},
        }

        # Load existing progress if resuming
        if self.progress_file.exists():
            with open(self.progress_file, 'r') as f:
                self.stats = json.load(f)
            print(f"[RESUME] Loaded batch progress: {self.stats['completed']}/{self.stats['total']} completed")

    def save_progress(self):
        """Save progress to file."""
        with open(self.progress_file, 'w', encoding='utf-8') as f:
            json.dump(self.stats, f, ensure_ascii=False, indent=2)

    def is_processed(self, emenda_id: str) -> bool:
        """Check if emenda was already processed."""
        return emenda_id in self.stats['emendas_processed']

    async def scrape_emenda(self, page, emenda_id: str, parlamentar: str = "") -> bool:
        """Scrape single emenda and upload to S3."""
        if self.is_processed(emenda_id):
            print(f"[SKIP] Emenda {emenda_id} already processed")
            self.stats['skipped'] += 1
            return True

        try:
            print(f"\n[{self.stats['completed']+1}/{self.stats['total']}] Scraping emenda: {emenda_id}")

            # Scrape
            data = await scrape_emenda_detalhe(page, emenda_id)

            # Save locally
            output_file = SCRAPED_DIR / f"emenda_{emenda_id}_detalhe.json"
            with open(output_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)

            # Upload to S3
            if S3_ENABLED:
                upload_scraped_emenda(emenda_id, SCRAPED_DIR)

            # Update stats
            self.stats['completed'] += 1
            self.stats['emendas_processed'].append(emenda_id)

            if parlamentar:
                if parlamentar not in self.stats['parlamentares']:
                    self.stats['parlamentares'][parlamentar] = {'total': 0, 'completed': 0}
                self.stats['parlamentares'][parlamentar]['completed'] += 1

            # Save progress every 10 emendas
            if self.stats['completed'] % 10 == 0:
                self.save_progress()
                print(f"[PROGRESS] Saved: {self.stats['completed']}/{self.stats['total']}")

            return True

        except Exception as e:
            print(f"[ERROR] Failed to scrape emenda {emenda_id}: {e}")
            self.stats['failed'] += 1
            self.stats['emendas_failed'].append({'id': emenda_id, 'error': str(e)})
            self.save_progress()
            return False

    async def scrape_parlamentar_batch(self, parlamentar: str, max_emendas: int = None):
        """Scrape all emendas from a parlamentar."""
        print(f"\n{'='*60}")
        print(f"Scraping parlamentar: {parlamentar}")
        print(f"{'='*60}")

        # Get emendas from cache
        emendas = await get_parlamentar_emendas_from_cache(parlamentar)

        if not emendas:
            print(f"[WARN] No emendas found for {parlamentar}")
            return

        if max_emendas:
            emendas = emendas[:max_emendas]

        print(f"[INFO] Found {len(emendas)} emendas")

        # Update stats
        self.stats['total'] += len(emendas)
        if parlamentar not in self.stats['parlamentares']:
            self.stats['parlamentares'][parlamentar] = {
                'total': len(emendas),
                'completed': 0,
            }

        # Scrape
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            context = await browser.new_context(
                user_agent='Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36',
                viewport={'width': 1920, 'height': 1080},
                locale='pt-BR'
            )

            for i, emenda in enumerate(emendas):
                codigo = emenda.get("codigoEmenda")
                if not codigo:
                    continue

                page = await context.new_page()
                await self.scrape_emenda(page, codigo, parlamentar)
                await page.close()

                # Delay to avoid rate limiting
                await asyncio.sleep(2)

            await browser.close()

    async def scrape_top_parlamentares(self, top_n: int = 10):
        """Scrape emendas from top N parlamentares by risk score."""
        print(f"\n{'='*60}")
        print(f"Scraping top {top_n} parlamentares by risk score")
        print(f"{'='*60}")

        # Load ranking
        ranking_file = DATA_DIR / "curated" / "ranking_parlamentares.json"

        # Try to load from ranking file first
        if ranking_file.exists():
            with open(ranking_file, 'r') as f:
                ranking = json.load(f)
            top_parlamentares = [p.get('nome', '') for p in ranking[:top_n] if p.get('nome')]
        else:
            # Fallback: Use hardcoded list of parlamentares with high amendment activity
            print(f"[WARN] Ranking file not found, using fallback list")
            fallback_list = [
                "Weliton Prado",
                "Dr. Benjamim",
                "Coronel Chrisóstomo",
                "Zé Vitor",
                "Capitão Alberto Neto",
                "Delegado Ramagem",
                "Delegado Palumbo",
                "Coronel Fernanda",
                "Nikolas Ferreira",
                "Cabo Gilberto Silva",
                "Delegada Ione",
                "Capitão Derrite",
                "Coronel Tadeu",
                "Major Vitor Hugo",
                "Capitão Augusto"
            ]
            top_parlamentares = fallback_list[:top_n]

        print(f"[INFO] Will scrape {len(top_parlamentares)} parlamentares")

        for parl in top_parlamentares:
            if parl:
                await self.scrape_parlamentar_batch(parl, max_emendas=10)

    async def scrape_all_parlamentares(self, max_per_parlamentar: int = 20):
        """Scrape emendas from ALL parlamentares (LARGE OPERATION)."""
        print(f"\n{'='*60}")
        print(f"⚠️  WARNING: This will scrape ALL parlamentares!")
        print(f"Estimated: 600 parlamentares × {max_per_parlamentar} emendas = ~12,000 emendas")
        print(f"Estimated time: 8-12 hours")
        print(f"{'='*60}")

        # Extract parlamentares from downloaded emendas files
        parlamentares = set()
        emendas_dir = DATA_DIR / "raw" / "transparencia" / "emendas"

        # Look for all emendas JSON files (with or without timestamps)
        for emendas_file in emendas_dir.glob("emendas_*.json"):
            print(f"[INFO] Extracting parlamentares from {emendas_file.name}...")
            try:
                with open(emendas_file, 'r', encoding='utf-8') as f:
                    emendas = json.load(f)
                    for emenda in emendas:
                        autor = emenda.get('nomeAutor') or emenda.get('autor')
                        if autor and not autor.startswith('BANCADA'):
                            parlamentares.add(autor)
            except Exception as e:
                print(f"[WARN] Error reading {emendas_file}: {e}")

        parlamentares = list(parlamentares)
        print(f"[INFO] Found {len(parlamentares)} parlamentares")

        for i, nome in enumerate(parlamentares):
            print(f"\n[{i+1}/{len(parlamentares)}] Processing: {nome}")
            await self.scrape_parlamentar_batch(nome, max_emendas=max_per_parlamentar)

    def finalize(self):
        """Finalize batch and generate report."""
        self.stats['completed_at'] = datetime.now().isoformat()

        # Calculate duration
        start = datetime.fromisoformat(self.stats['started_at'])
        end = datetime.fromisoformat(self.stats['completed_at'])
        duration = (end - start).total_seconds()

        self.stats['duration_seconds'] = duration
        self.stats['duration_formatted'] = f"{duration//3600:.0f}h {(duration%3600)//60:.0f}m"

        # Save final report
        self.save_progress()

        # Generate summary
        print(f"\n{'='*60}")
        print(f"BATCH SCRAPING COMPLETE")
        print(f"{'='*60}")
        print(f"Batch ID: {self.batch_id}")
        print(f"Duration: {self.stats['duration_formatted']}")
        print(f"Total: {self.stats['total']}")
        print(f"Completed: {self.stats['completed']}")
        print(f"Failed: {self.stats['failed']}")
        print(f"Skipped: {self.stats['skipped']}")
        print(f"\nParlamentares processed: {len(self.stats['parlamentares'])}")

        for parl, stats in self.stats['parlamentares'].items():
            print(f"  - {parl}: {stats['completed']}/{stats['total']}")

        if self.stats['failed'] > 0:
            print(f"\nFailed emendas:")
            for failed in self.stats['emendas_failed'][:10]:
                print(f"  - {failed['id']}: {failed['error']}")

        print(f"\nProgress file: {self.progress_file}")
        print(f"{'='*60}")

        # Upload progress report to S3
        if S3_ENABLED:
            helper = S3Helper()
            helper.upload_json(
                self.stats,
                f"batch_reports/{self.batch_id}_report.json"
            )
            print(f"[S3] Report uploaded to S3")


async def main():
    parser = argparse.ArgumentParser(description='Batch scraping for Tatu')
    parser.add_argument('--top', type=int, help='Scrape top N parlamentares by risk score')
    parser.add_argument('--all', action='store_true', help='Scrape ALL parlamentares (LARGE!)')
    parser.add_argument('--parlamentar', type=str, help='Scrape specific parlamentar')
    parser.add_argument('--max', type=int, default=10, help='Max emendas per parlamentar')
    parser.add_argument('--resume', type=str, help='Resume batch from progress file (batch ID or file path)')

    args = parser.parse_args()

    # Download emendas from S3 if needed
    download_emendas_from_s3()

    # Create or resume batch
    batch_id = None
    if args.resume:
        if args.resume.endswith('.json'):
            batch_id = Path(args.resume).stem
        else:
            batch_id = args.resume

    scraper = BatchScraper(batch_id=batch_id)

    try:
        if args.top:
            await scraper.scrape_top_parlamentares(args.top)
        elif args.all:
            await scraper.scrape_all_parlamentares(args.max)
        elif args.parlamentar:
            await scraper.scrape_parlamentar_batch(args.parlamentar, args.max)
        else:
            # Default: top 10
            print("[INFO] No arguments provided, scraping top 10 parlamentares")
            await scraper.scrape_top_parlamentares(10)

    except KeyboardInterrupt:
        print("\n[INTERRUPTED] Saving progress...")
        scraper.save_progress()
        print(f"[INFO] Progress saved. Resume with: --resume {scraper.batch_id}")
        sys.exit(1)

    finally:
        scraper.finalize()


if __name__ == '__main__':
    asyncio.run(main())

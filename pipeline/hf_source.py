"""Ingest from the public Hugging Face mirror of BTS On-Time Performance (rwcitek/bts).

The mirror keeps the original BTS column names, so the same cleaning SQL applies. Its ~120 Parquet
files are processed one at a time: download (~10 MB) -> filter to the top-30 airports and the needed
columns -> delete. That keeps request counts within Hugging Face's anonymous rate limit and disk use
tiny. Rate-limit responses (HTTP 429) are honored via Retry-After. Set HF_TOKEN for higher limits.
"""

import logging
import os
import shutil
import time
from pathlib import Path

import duckdb
import httpx

from pipeline.ingest import partition_path
from pipeline.transform import CLEAN_DIR, clean_select

DATASET = "rwcitek/bts"
API = f"https://huggingface.co/api/datasets/{DATASET}/parquet/default/train"
RAW_DIR = Path("data/raw")
MAX_ATTEMPTS = 6
REQUIRED = {"flightdate", "origin", "dest", "arrdelay", "cancelled", "crsdeptime"}
logger = logging.getLogger(__name__)
logging.getLogger("httpx").setLevel(logging.WARNING)


def _headers() -> dict[str, str]:
    token = os.getenv("HF_TOKEN")
    return {"Authorization": f"Bearer {token}"} if token else {}


def _get(client: httpx.Client, url: str, dest: Path | None = None):
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            with client.stream("GET", url) as response:
                if response.status_code == 429:
                    wait = int(response.headers.get("Retry-After", "60")) + 5
                    logger.warning("rate limited by Hugging Face; waiting %ds", wait)
                    time.sleep(wait)
                    continue
                response.raise_for_status()
                if dest is None:
                    response.read()
                    return response.json()
                with dest.open("wb") as f:
                    for chunk in response.iter_bytes(1 << 20):
                        f.write(chunk)
                return dest
        except httpx.HTTPError as exc:
            logger.warning("attempt %d/%d for %s failed (%s)", attempt, MAX_ATTEMPTS, url.rsplit("/", 1)[-1], exc)
            time.sleep(10 * attempt)
    raise RuntimeError(f"Could not fetch {url} after {MAX_ATTEMPTS} attempts")


def parquet_urls(client: httpx.Client | None = None) -> list[str]:
    own = client is None
    client = client or httpx.Client(timeout=120, follow_redirects=True, headers=_headers())
    try:
        urls = _get(client, API)
    finally:
        if own:
            client.close()
    if not urls:
        raise RuntimeError(f"No Parquet files listed for {DATASET}")
    return urls


def _window(latest: int, months: int) -> list[tuple[int, int]]:
    y, m = divmod(latest, 100)
    out = []
    for _ in range(months):
        out.append((y, m))
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return out


def ingest_hf(months: int, clean_dir: Path = CLEAN_DIR, urls: list[str] | None = None,
              raw_dir: Path = RAW_DIR) -> list[Path]:
    clean_dir.mkdir(parents=True, exist_ok=True)
    raw_dir.mkdir(parents=True, exist_ok=True)
    chunks = clean_dir / "_chunks"
    shutil.rmtree(chunks, ignore_errors=True)
    chunks.mkdir()
    con = duckdb.connect()

    with httpx.Client(timeout=httpx.Timeout(60, read=300), follow_redirects=True, headers=_headers()) as client:
        urls = urls or parquet_urls(client)
        for i, url in enumerate(urls, 1):
            local = raw_dir / f"hf_{i:04d}.parquet"
            if Path(url).exists():
                shutil.copy(url, local)
            else:
                _get(client, url, local)
            columns = {r[0].lower() for r in con.sql(f"DESCRIBE SELECT * FROM read_parquet('{local}')").fetchall()}
            if not REQUIRED <= columns:
                logger.info("skipping mirror file %d: not flight records (%d columns)", i, len(columns))
                local.unlink()
                continue
            chunk = chunks / f"chunk_{i:04d}.parquet"
            select = clean_select(f"read_parquet('{local}')")
            con.execute(f"COPY ({select}) TO '{chunk}' (FORMAT parquet, COMPRESSION zstd)")
            local.unlink()
            if i % 10 == 0 or i == len(urls):
                logger.info("processed %d/%d mirror files", i, len(urls))

    if not any(chunks.glob("*.parquet")):
        raise RuntimeError("No flight-record files found in the mirror")
    scoped = f"read_parquet('{chunks}/*.parquet')"
    latest = con.sql(f"SELECT max(year(flight_date) * 100 + month(flight_date)) FROM {scoped}").fetchall()[0][0]
    window = _window(latest, months)
    logger.info("mirror covers up to %d-%02d; keeping %d months", *divmod(latest, 100), months)

    for y, m in window:
        target = partition_path(y, m, clean_dir)
        part = f"SELECT * FROM {scoped} WHERE year(flight_date) = {y} AND month(flight_date) = {m}"
        rows = con.sql(f"SELECT count(*) FROM ({part})").fetchall()[0][0]
        if rows:
            con.execute(f"COPY ({part}) TO '{target}' (FORMAT parquet, COMPRESSION zstd)")
            logger.info("partition %s: %s flights in scope", target.name, f"{rows:,}")
    shutil.rmtree(chunks)

    keep = {partition_path(y, m, clean_dir) for y, m in window}
    for stale in set(clean_dir.glob("flights_*.parquet")) - keep:
        stale.unlink()
    return sorted(p for p in keep if p.exists())

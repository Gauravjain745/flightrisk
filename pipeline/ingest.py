"""Incremental ingestion: one month at a time, raw CSV -> Parquet partition -> raw deleted.

Keeps disk usage to roughly one raw month (~250 MB) no matter how many months are loaded, and
skips months whose partition already exists, so monthly refreshes only fetch what's new.
"""

import logging
from datetime import date
from pathlib import Path

import duckdb

from pipeline.download import fetch_month
from pipeline.transform import CLEAN_DIR, clean_csv

logger = logging.getLogger(__name__)
RAW_DIR = Path("data/raw")


def partition_path(year: int, month: int, clean_dir: Path = CLEAN_DIR) -> Path:
    return clean_dir / f"flights_{year}_{month:02d}.parquet"


def candidate_months(months: int, today: date | None = None, lookback_extra: int = 4) -> list[tuple[int, int]]:
    """Newest-first list of months to try. BTS publishes with a 2-3 month lag, so look a bit further back."""
    today = today or date.today()
    y, m = today.year, today.month
    out = []
    for _ in range(months + lookback_extra):
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
        out.append((y, m))
    return out


def ingest(months: int, clean_dir: Path = CLEAN_DIR, raw_dir: Path = RAW_DIR, fetch=fetch_month) -> list[Path]:
    """Ensure the newest `months` published months exist as Parquet; prune anything older."""
    con = duckdb.connect()
    kept: list[Path] = []
    candidates = candidate_months(months)
    for year, month in candidates:
        if len(kept) == months:
            break
        target = partition_path(year, month, clean_dir)
        if target.exists():
            kept.append(target)
            continue
        try:
            csv = fetch(year, month, raw_dir)
        except RuntimeError as exc:
            logger.warning("skipping %s-%02d: %s", year, month, exc)
            csv = None
        if csv is None:
            if kept:
                logger.warning("gap: %s-%02d unavailable this run; it will be retried next run", year, month)
            continue
        rows = clean_csv(con, str(csv), target)
        csv.unlink(missing_ok=True)
        logger.info("partition %s: %s flights in scope", target.name, f"{rows:,}")
        kept.append(target)

    if not kept:
        raise RuntimeError("No months could be downloaded and no cached partitions exist")
    window = {partition_path(y, m, clean_dir) for y, m in candidates}
    for stale in set(clean_dir.glob("flights_*.parquet")) - window - set(kept):
        stale.unlink()
        logger.info("pruned %s (outside the %d-month window)", stale.name, months)
    return sorted(kept)

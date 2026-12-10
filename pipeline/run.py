"""End-to-end pipeline, designed to run in GitHub Actions (or locally):

  ingest   BTS month by month -> Parquet partitions in data/clean (raw files deleted as it goes)
  marts    DuckDB aggregates over all partitions -> serving tables in Postgres (one transaction)
  train    delay model on the same partitions -> models/

Usage:
  python -m pipeline.run --months 24          # real data (Hugging Face mirror of BTS, default)
  python -m pipeline.run --source bts         # real data straight from transtats.bts.gov
  python -m pipeline.run --sample             # synthetic data in BTS format, no network
  python -m pipeline.run --skip-ingest        # rebuild marts/model from existing partitions
"""

import argparse
import json
import logging
import time
from datetime import date
from pathlib import Path

import duckdb

from app.core.db import engine
from pipeline import sample_data, train
from pipeline.hf_source import ingest_hf
from pipeline.ingest import RAW_DIR, ingest
from pipeline.load import load_marts
from pipeline.transform import CLEAN_DIR, CLEAN_GLOB, build_marts, clean_csv, load_flights

logger = logging.getLogger("pipeline")


def build_sample() -> None:
    for old in CLEAN_DIR.glob("*.parquet"):
        old.unlink()
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    csv = RAW_DIR / "sample_flights.csv"
    sample_data.generate(csv, date(2025, 1, 1), 365)
    clean_csv(duckdb.connect(), str(csv), CLEAN_DIR / "sample_flights.parquet")
    csv.unlink()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--months", type=int, default=24)
    parser.add_argument("--source", choices=["hf", "bts"], default="hf")
    parser.add_argument("--sample", action="store_true")
    parser.add_argument("--skip-ingest", action="store_true")
    parser.add_argument("--skip-train", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    start = time.perf_counter()

    if args.sample:
        build_sample()
    elif not args.skip_ingest:
        partitions = ingest_hf(args.months) if args.source == "hf" else ingest(args.months)
        logger.info("ingest: %d monthly partitions ready", len(partitions))

    if not list(CLEAN_DIR.glob("*.parquet")):
        raise SystemExit("No Parquet partitions in data/clean. Run without --skip-ingest, or use --sample.")

    con = duckdb.connect()
    flights = load_flights(con)
    source = "sample" if any(CLEAN_DIR.glob("sample_*.parquet")) else "bts"
    logger.info("flights in scope: %s (source=%s)", f"{flights:,}", source)
    logger.info("loaded marts: %s", load_marts(engine, build_marts(con, source)))

    if not args.skip_train:
        logger.info("model: %s", json.dumps(train.train(train.load_frame(CLEAN_GLOB))))
    logger.info("pipeline finished in %.1fs", time.perf_counter() - start)


if __name__ == "__main__":
    Path("models").mkdir(exist_ok=True)
    main()

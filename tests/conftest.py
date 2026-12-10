import os
from datetime import date
from pathlib import Path

ROOT = Path(__file__).parent
WORK = ROOT / ".work"
WORK.mkdir(exist_ok=True)
os.environ.update(
    DATABASE_URL=f"sqlite:///{WORK / 'test.db'}",
    MODEL_PATH=str(WORK / "models" / "delay_model.joblib"),
    LLM_API_KEY="",
    LOG_LEVEL="WARNING",
)

import duckdb
import pytest
from fastapi.testclient import TestClient

from app.core.db import Base, engine
from pipeline import sample_data, train
from pipeline.load import load_marts
from pipeline.transform import build_clean, build_marts


@pytest.fixture(scope="session", autouse=True)
def warehouse():
    """Run the real pipeline once on a small synthetic dataset."""
    raw = WORK / "raw"
    raw.mkdir(exist_ok=True)
    sample_data.generate(raw / "sample.csv", date(2025, 1, 1), days=120, flights_per_day=700, seed=1)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    con = duckdb.connect()
    clean = WORK / "clean" / "flights.parquet"
    build_clean(con, raw_glob=str(raw / "*.csv"), out=clean)
    load_marts(engine, build_marts(con, "sample"))
    metrics = train.train(train.load_frame(clean), model_dir=WORK / "models")
    yield {"con": con, "metrics": metrics}


@pytest.fixture()
def client():
    from app.main import app
    with TestClient(app) as c:
        yield c

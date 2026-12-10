"""Serves the trained delay-risk model (see pipeline/train.py)."""

import json
import logging
from functools import lru_cache
from pathlib import Path

import joblib
import pandas as pd

from app.core.config import get_settings
from pipeline.train import FEATURES

logger = logging.getLogger(__name__)


class DelayPredictor:
    def __init__(self, model_path: Path):
        self.model = joblib.load(model_path)
        metrics_path = model_path.with_name("metrics.json")
        self.metrics = json.loads(metrics_path.read_text()) if metrics_path.exists() else {}

    def predict(self, rows: list[dict]) -> list[float]:
        frame = pd.DataFrame(rows, columns=FEATURES)
        return [round(float(p), 4) for p in self.model.predict_proba(frame)[:, 1]]


@lru_cache
def get_predictor() -> DelayPredictor | None:
    path = Path(get_settings().model_path)
    if not path.exists():
        logger.warning("model not found at %s; predictions disabled", path)
        return None
    return DelayPredictor(path)

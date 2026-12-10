"""Train the delay-risk model: P(arrival delay >= 15 min or cancelled) for a scheduled flight.

Time-based split (latest 2 months held out) so the score reflects predicting the future, not the past.
"""

import json
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import joblib
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import brier_score_loss, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OrdinalEncoder

from pipeline.transform import CLEAN_GLOB

MODEL_DIR = Path("models")
CATEGORICAL = ["origin", "dest", "carrier"]
NUMERIC = ["month", "dow", "dep_hour"]
FEATURES = CATEGORICAL + NUMERIC
MAX_ROWS = 3_000_000


def load_frame(path: str | Path = CLEAN_GLOB) -> pd.DataFrame:
    return duckdb.sql(f"""
        SELECT flight_date, {", ".join(FEATURES)},
               (cancelled OR arr_delay >= 15)::INTEGER AS disrupted
        FROM read_parquet('{path}') USING SAMPLE {MAX_ROWS} ROWS
    """).df()


def build_model() -> Pipeline:
    encoder = ColumnTransformer(
        [("cat", OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1, encoded_missing_value=-1),
          CATEGORICAL)],
        remainder="passthrough",
        verbose_feature_names_out=False,
    )
    classifier = HistGradientBoostingClassifier(
        max_iter=300, learning_rate=0.08, max_leaf_nodes=63, l2_regularization=1.0,
        categorical_features=[0, 1, 2], early_stopping=True, random_state=42,
    )
    return Pipeline([("encode", encoder), ("model", classifier)])


def train(df: pd.DataFrame, model_dir: Path = MODEL_DIR) -> dict:
    df = df.sort_values("flight_date")
    cutoff = df["flight_date"].max() - pd.DateOffset(months=2)
    train_df, test_df = df[df["flight_date"] <= cutoff], df[df["flight_date"] > cutoff]

    model = build_model().fit(train_df[FEATURES], train_df["disrupted"])
    proba = model.predict_proba(test_df[FEATURES])[:, 1]

    metrics = {
        "trained_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "train_rows": int(len(train_df)),
        "test_rows": int(len(test_df)),
        "test_period": f"{test_df['flight_date'].min():%Y-%m-%d} to {test_df['flight_date'].max():%Y-%m-%d}",
        "base_rate": round(float(test_df["disrupted"].mean()), 4),
        "roc_auc": round(float(roc_auc_score(test_df["disrupted"], proba)), 4),
        "brier": round(float(brier_score_loss(test_df["disrupted"], proba)), 4),
    }
    model_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, model_dir / "delay_model.joblib", compress=3)
    (model_dir / "metrics.json").write_text(json.dumps(metrics, indent=2))
    return metrics


if __name__ == "__main__":
    print(json.dumps(train(load_frame()), indent=2))

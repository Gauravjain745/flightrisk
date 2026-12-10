"""Load marts into the serving database atomically: all tables swap in one transaction."""

import duckdb
from sqlalchemy import Engine, delete

from app.models import ArrivalHist, DatasetInfo, RouteDow, RouteHour, RouteStats

TABLES = {
    "route_stats": RouteStats,
    "route_hour": RouteHour,
    "route_dow": RouteDow,
    "arrival_hist": ArrivalHist,
    "dataset_info": DatasetInfo,
}
BATCH = 5000


def load_marts(engine: Engine, marts: dict[str, duckdb.DuckDBPyRelation]) -> dict[str, int]:
    counts = {}
    with engine.begin() as conn:
        for name, model in TABLES.items():
            conn.execute(delete(model))
            rel = marts[name]
            columns = rel.columns
            records = [dict(zip(columns, r, strict=True)) for r in rel.fetchall()]
            for i in range(0, len(records), BATCH):
                conn.execute(model.__table__.insert(), records[i : i + BATCH])
            counts[name] = len(records)
    return counts

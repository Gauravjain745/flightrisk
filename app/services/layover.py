"""Layover buffer check: how often does the inbound flight arrive late enough to eat the connection time?

Uses the empirical arrival-delay distribution at the connecting airport (by airline, month and arrival
time of day), interpolating within histogram bins.
"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import HIST_EDGES, ArrivalHist
from app.schemas import LayoverCheck

BIN_BOUNDS = [(-60, HIST_EDGES[0])] + list(zip(HIST_EDGES, HIST_EDGES[1:], strict=False)) + [(HIST_EDGES[-1], 300)]
TARGET_RISK = 0.10


def _distribution(db: Session, airport: str, month: int, time_block: str, carrier: str | None):
    cols = [func.sum(ArrivalHist.flights), func.sum(ArrivalHist.cancelled)] + [
        func.sum(getattr(ArrivalHist, f"bin_{i}")) for i in range(len(BIN_BOUNDS))]
    q = select(*cols).where(ArrivalHist.airport == airport, ArrivalHist.time_block == time_block)
    if carrier:
        q = q.where(ArrivalHist.carrier == carrier)
    row = db.execute(q.where(ArrivalHist.month == month)).one()
    if not row[0] or row[0] < 30:
        row = db.execute(q).one()
    return row


def miss_probability(row, slack_minutes: float) -> float:
    """P(arrival delay > slack) + P(cancelled), linear inside each histogram bin."""
    flights, cancelled, *bins = (float(v or 0) for v in row)
    if not flights:
        return 0.0
    late = 0.0
    for count, (lo, hi) in zip(bins, BIN_BOUNDS, strict=True):
        if slack_minutes <= lo:
            late += count
        elif slack_minutes < hi:
            late += count * (hi - slack_minutes) / (hi - lo)
    return (late + cancelled) / flights


def check_layover(db: Session, airport: str, month: int, time_block: str, layover_minutes: int,
                  carrier: str | None) -> LayoverCheck | None:
    row = _distribution(db, airport, month, time_block, carrier)
    if not row[0]:
        return None
    min_connect = get_settings().min_connection_minutes
    risk = miss_probability(row, layover_minutes - min_connect)
    recommended = next(
        (m for m in range(min_connect + 10, 301, 5) if miss_probability(row, m - min_connect) <= TARGET_RISK), 300)
    rating = "comfortable" if risk < 0.08 else "reasonable" if risk < 0.15 else "tight"
    return LayoverCheck(
        airport=airport, month=month, time_block=time_block, carrier=carrier, layover_minutes=layover_minutes,
        min_connection_minutes=min_connect, buffer_coverage=round(1 - risk, 4), rating=rating,
        recommended_layover_minutes=recommended, flights_analyzed=int(row[0]),
    )

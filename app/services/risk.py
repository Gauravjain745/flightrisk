"""Route risk report computed from the serving marts."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import CAUSES, RouteDow, RouteHour, RouteStats
from app.schemas import AirlineRisk, CauseShare, RouteReport, SlotRisk
from pipeline.airports import AIRLINES

MIN_SAMPLE = 30
CAUSE_LABELS = {
    "carrier": "Airline (crew, maintenance)",
    "weather": "Severe weather",
    "nas": "Air traffic & airport congestion",
    "security": "Security",
    "late_aircraft": "Late-arriving aircraft",
}


def _rate(part: float, whole: float) -> float:
    return round(part / whole, 4) if whole else 0.0


def _stats_query(origin: str, dest: str, month: int | None, time_block: str | None):
    cols = [func.sum(RouteStats.flights), func.sum(RouteStats.cancelled), func.sum(RouteStats.delayed),
            func.sum(RouteStats.delay_minutes)] + [func.sum(getattr(RouteStats, f"{c}_min")) for c in CAUSES]
    query = select(*cols).where(RouteStats.origin == origin, RouteStats.dest == dest)
    if month:
        query = query.where(RouteStats.month == month)
    if time_block:
        query = query.where(RouteStats.time_block == time_block)
    return query


def build_report(db: Session, origin: str, dest: str, month: int, time_block: str | None) -> RouteReport | None:
    scope_month: int | None = month
    totals = db.execute(_stats_query(origin, dest, month, time_block)).one()
    if not totals[0] or totals[0] < MIN_SAMPLE:
        scope_month = None
        totals = db.execute(_stats_query(origin, dest, None, time_block)).one()
    if not totals[0]:
        return None

    flights, cancelled, delayed, delay_minutes, *cause_minutes = (float(v or 0) for v in totals)
    operated = flights - cancelled
    cause_total = sum(cause_minutes)
    causes = sorted(
        (CauseShare(cause=c, label=CAUSE_LABELS[c], share=_rate(m, cause_total)) for c, m in zip(CAUSES, cause_minutes,
                                                                                                 strict=True)),
        key=lambda c: c.share, reverse=True,
    )

    airline_q = (
        select(RouteStats.carrier, func.sum(RouteStats.flights), func.sum(RouteStats.cancelled),
               func.sum(RouteStats.delayed), func.sum(RouteStats.delay_minutes))
        .where(RouteStats.origin == origin, RouteStats.dest == dest)
        .group_by(RouteStats.carrier)
    )
    if scope_month:
        airline_q = airline_q.where(RouteStats.month == scope_month)
    if time_block:
        airline_q = airline_q.where(RouteStats.time_block == time_block)
    airlines = []
    for carrier, f, c, d, m in db.execute(airline_q):
        if f < 10:
            continue
        op = f - c
        airlines.append(AirlineRisk(
            carrier=carrier, name=AIRLINES.get(carrier, carrier), flights=int(f),
            on_time_rate=_rate(op - d, f), cancel_rate=_rate(c, f), avg_delay_minutes=round(m / d) if d else 0,
        ))
    airlines.sort(key=lambda a: a.on_time_rate, reverse=True)

    def slots(model, key):
        q = select(getattr(model, key), func.sum(model.flights), func.sum(model.disrupted)).where(
            model.origin == origin, model.dest == dest).group_by(getattr(model, key)).order_by(getattr(model, key))
        if scope_month:
            q = q.where(model.month == scope_month)
        return [SlotRisk(slot=int(k), flights=int(f), disruption_rate=_rate(d, f)) for k, f, d in db.execute(q)
                if f >= 5]

    return RouteReport(
        origin=origin, dest=dest, month=scope_month, time_block=time_block, flights_analyzed=int(flights),
        on_time_rate=_rate(operated - delayed, flights), delay_rate=_rate(delayed, flights),
        cancel_rate=_rate(cancelled, flights), avg_delay_minutes=round(delay_minutes / delayed) if delayed else 0,
        causes=causes, airlines=airlines, by_hour=slots(RouteHour, "hour"), by_day=slots(RouteDow, "dow"),
    )

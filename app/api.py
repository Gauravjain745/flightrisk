from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.models import DatasetInfo
from app.schemas import Advice, Airport, AirportLive, LayoverCheck, Meta, TimeBlock, TripResult
from app.services import advisor, layover, live, risk
from app.services.predictor import get_predictor
from pipeline.airports import AIRPORTS

router = APIRouter(prefix="/api/v1")
BLOCK_HOUR = {"morning": 8, "midday": 13, "evening": 18, "night": 22}


def airport_code(code: str) -> str:
    code = code.upper()
    if code not in AIRPORTS:
        raise HTTPException(404, f"{code} is not one of the {len(AIRPORTS)} supported airports")
    return code


def _trip(db: Session, origin: str, dest: str, travel_date: date, time_block: TimeBlock | None) -> TripResult:
    origin, dest = airport_code(origin), airport_code(dest)
    if origin == dest:
        raise HTTPException(422, "Origin and destination must differ")
    report = risk.build_report(db, origin, dest, travel_date.month, time_block)
    if report is None:
        raise HTTPException(404, f"No nonstop flight history between {origin} and {dest}")

    predictor = get_predictor()
    overall = None
    if predictor and report.airlines:
        hour = BLOCK_HOUR[time_block] if time_block else 13
        rows = [{"origin": origin, "dest": dest, "carrier": a.carrier, "month": travel_date.month,
                 "dow": travel_date.isoweekday(), "dep_hour": hour} for a in report.airlines]
        for airline, p in zip(report.airlines, predictor.predict(rows), strict=True):
            airline.predicted_disruption = p
        total = sum(a.flights for a in report.airlines)
        overall = round(sum(a.predicted_disruption * a.flights for a in report.airlines) / total, 4)
    return TripResult(travel_date=travel_date, report=report, predicted_disruption=overall)


@router.get("/airports", response_model=list[Airport], tags=["reference"])
def airports():
    return [Airport(code=c, name=n, city=city) for c, (n, city, _, _) in sorted(AIRPORTS.items())]


@router.get("/meta", response_model=Meta, tags=["reference"])
def meta(db: Session = Depends(get_db)):
    info = db.scalar(select(DatasetInfo))
    predictor = get_predictor()
    return Meta(
        period_start=info.period_start if info else None, period_end=info.period_end if info else None,
        flights=info.flights if info else 0, routes=info.routes if info else 0, airports=len(AIRPORTS),
        source=info.source if info else "none",
        model=predictor.metrics if predictor else {}, llm_enabled=bool(get_settings().llm_api_key),
    )


@router.get("/trips/{origin}/{dest}", response_model=TripResult, tags=["trips"])
def trip(origin: str, dest: str, travel_date: date = Query(..., alias="date"),
         time_block: TimeBlock | None = None, db: Session = Depends(get_db)):
    """Historical reliability for a route plus the model's disruption estimate for the travel date."""
    return _trip(db, origin, dest, travel_date, time_block)


@router.get("/trips/{origin}/{dest}/advice", response_model=Advice, tags=["trips"])
def trip_advice(origin: str, dest: str, travel_date: date = Query(..., alias="date"),
                time_block: TimeBlock | None = None, db: Session = Depends(get_db)):
    result = _trip(db, origin, dest, travel_date, time_block)
    return advisor.advise(result.report, result.predicted_disruption)


@router.get("/layover", response_model=LayoverCheck, tags=["trips"])
def layover_check(
    airport: str,
    travel_date: date = Query(..., alias="date"),
    time_block: TimeBlock = "midday",
    layover_minutes: int = Query(..., ge=20, le=600),
    carrier: str | None = Query(None, min_length=2, max_length=3),
    db: Session = Depends(get_db),
):
    """How well a layover buffer holds up against historical arrival delays at the connecting airport."""
    result = layover.check_layover(db, airport_code(airport), travel_date.month, time_block, layover_minutes,
                                   carrier.upper() if carrier else None)
    if result is None:
        raise HTTPException(404, "Not enough arrival history for this airport and airline")
    return result


@router.get("/live/{code}", response_model=AirportLive, tags=["live"])
def live_status(code: Annotated[str, Path()], travel_date: date | None = Query(None, alias="date")):
    """Current FAA delay programs for the airport, plus the NWS forecast when travel is within 6 days."""
    code = airport_code(code)
    soon = travel_date is not None and date.today() <= travel_date <= date.today() + timedelta(days=6)
    return live.airport_live(code, travel_date, include_forecast=soon)

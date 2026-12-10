from datetime import date
from typing import Literal

from pydantic import BaseModel

TimeBlock = Literal["morning", "midday", "evening", "night"]


class Airport(BaseModel):
    code: str
    name: str
    city: str


class CauseShare(BaseModel):
    cause: str
    label: str
    share: float


class AirlineRisk(BaseModel):
    carrier: str
    name: str
    flights: int
    on_time_rate: float
    cancel_rate: float
    avg_delay_minutes: int
    predicted_disruption: float | None = None


class SlotRisk(BaseModel):
    slot: int
    flights: int
    disruption_rate: float


class RouteReport(BaseModel):
    origin: str
    dest: str
    month: int | None
    time_block: TimeBlock | None
    flights_analyzed: int
    on_time_rate: float
    delay_rate: float
    cancel_rate: float
    avg_delay_minutes: int
    causes: list[CauseShare]
    airlines: list[AirlineRisk]
    by_hour: list[SlotRisk]
    by_day: list[SlotRisk]


class TripResult(BaseModel):
    travel_date: date
    report: RouteReport
    predicted_disruption: float | None


class Advice(BaseModel):
    text: str
    generated_by: Literal["llm", "template"]


class LayoverCheck(BaseModel):
    airport: str
    month: int
    time_block: TimeBlock
    carrier: str | None
    layover_minutes: int
    min_connection_minutes: int
    buffer_coverage: float
    rating: Literal["comfortable", "reasonable", "tight"]
    recommended_layover_minutes: int
    flights_analyzed: int


class LiveAlert(BaseModel):
    kind: str
    reason: str
    detail: str


class Forecast(BaseModel):
    name: str
    summary: str
    temperature: int
    unit: str
    wind: str


class AirportLive(BaseModel):
    airport: str
    status_available: bool
    alerts: list[LiveAlert]
    forecast: list[Forecast] | None


class Meta(BaseModel):
    period_start: date | None
    period_end: date | None
    flights: int
    routes: int
    airports: int
    source: str
    model: dict
    llm_enabled: bool

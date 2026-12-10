"""Serving marts. Each table is rebuilt by the pipeline; the API only reads them."""

from datetime import date

from sqlalchemy import Date, Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

CAUSES = ["carrier", "weather", "nas", "security", "late_aircraft"]
HIST_EDGES = [0, 15, 30, 45, 60, 90, 120, 180]


class RouteStats(Base):
    __tablename__ = "route_stats"

    origin: Mapped[str] = mapped_column(String(3), primary_key=True)
    dest: Mapped[str] = mapped_column(String(3), primary_key=True)
    carrier: Mapped[str] = mapped_column(String(3), primary_key=True)
    month: Mapped[int] = mapped_column(Integer, primary_key=True)
    time_block: Mapped[str] = mapped_column(String(10), primary_key=True)
    flights: Mapped[int] = mapped_column(Integer)
    cancelled: Mapped[int] = mapped_column(Integer)
    delayed: Mapped[int] = mapped_column(Integer)
    delay_minutes: Mapped[float] = mapped_column(Float)
    carrier_min: Mapped[float] = mapped_column(Float)
    weather_min: Mapped[float] = mapped_column(Float)
    nas_min: Mapped[float] = mapped_column(Float)
    security_min: Mapped[float] = mapped_column(Float)
    late_aircraft_min: Mapped[float] = mapped_column(Float)


class RouteHour(Base):
    __tablename__ = "route_hour"

    origin: Mapped[str] = mapped_column(String(3), primary_key=True)
    dest: Mapped[str] = mapped_column(String(3), primary_key=True)
    month: Mapped[int] = mapped_column(Integer, primary_key=True)
    hour: Mapped[int] = mapped_column(Integer, primary_key=True)
    flights: Mapped[int] = mapped_column(Integer)
    disrupted: Mapped[int] = mapped_column(Integer)


class RouteDow(Base):
    __tablename__ = "route_dow"

    origin: Mapped[str] = mapped_column(String(3), primary_key=True)
    dest: Mapped[str] = mapped_column(String(3), primary_key=True)
    month: Mapped[int] = mapped_column(Integer, primary_key=True)
    dow: Mapped[int] = mapped_column(Integer, primary_key=True)
    flights: Mapped[int] = mapped_column(Integer)
    disrupted: Mapped[int] = mapped_column(Integer)


class ArrivalHist(Base):
    """Arrival-delay distribution per airport, airline, month and arrival time block (for layovers)."""

    __tablename__ = "arrival_hist"

    airport: Mapped[str] = mapped_column(String(3), primary_key=True)
    carrier: Mapped[str] = mapped_column(String(3), primary_key=True)
    month: Mapped[int] = mapped_column(Integer, primary_key=True)
    time_block: Mapped[str] = mapped_column(String(10), primary_key=True)
    flights: Mapped[int] = mapped_column(Integer)
    cancelled: Mapped[int] = mapped_column(Integer)
    bin_0: Mapped[int] = mapped_column(Integer)
    bin_1: Mapped[int] = mapped_column(Integer)
    bin_2: Mapped[int] = mapped_column(Integer)
    bin_3: Mapped[int] = mapped_column(Integer)
    bin_4: Mapped[int] = mapped_column(Integer)
    bin_5: Mapped[int] = mapped_column(Integer)
    bin_6: Mapped[int] = mapped_column(Integer)
    bin_7: Mapped[int] = mapped_column(Integer)
    bin_8: Mapped[int] = mapped_column(Integer)


class DatasetInfo(Base):
    __tablename__ = "dataset_info"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    flights: Mapped[int] = mapped_column(Integer)
    routes: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(20), default="bts")

"""Live conditions: FAA National Airspace System status and National Weather Service forecasts.

Both are free public feeds. Results are cached in-process, and any failure degrades to "unavailable"
instead of breaking the page.
"""

import logging
import time
import xml.etree.ElementTree as ET
from datetime import date

import httpx

from app.core.config import get_settings
from app.schemas import AirportLive, Forecast, LiveAlert
from pipeline.airports import AIRPORTS

FAA_URL = "https://nasstatus.faa.gov/api/airport-status-information"
NWS_POINTS = "https://api.weather.gov/points/{lat:.4f},{lon:.4f}"
logger = logging.getLogger(__name__)
_cache: dict[str, tuple[float, object]] = {}


def _cached(key: str, ttl: int, loader):
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < ttl:
        return hit[1]
    value = loader()
    _cache[key] = (time.monotonic(), value)
    return value


def _client() -> httpx.Client:
    ua = f"FlightRisk/1.0 ({get_settings().contact_email})"
    return httpx.Client(timeout=6, headers={"User-Agent": ua, "Accept": "application/geo+json, application/xml"})


def parse_faa(xml_text: str) -> dict[str, list[LiveAlert]]:
    """Group every FAA entry that names an airport (ARPT) under that airport code."""
    alerts: dict[str, list[LiveAlert]] = {}
    root = ET.fromstring(xml_text)
    for delay_type in root.iter("Delay_type"):
        kind = (delay_type.findtext("Name") or "Delay").strip()
        for entry in delay_type.iter():
            code = entry.findtext("ARPT")
            if not code or entry.tag == "ARPT":
                continue
            reason = (entry.findtext("Reason") or "").strip()
            details = []
            for tag in ("Avg", "Max", "End_Time", "Reopen"):
                if entry.findtext(tag):
                    details.append(f"{tag.replace('_', ' ').lower()}: {entry.findtext(tag).strip()}")
            for ad in entry.iter("Arrival_Departure"):
                span = f"{ad.findtext('Min', '').strip()}-{ad.findtext('Max', '').strip()}".strip("-")
                details.append(f"{ad.get('Type', 'delay').lower()} {span} ({ad.findtext('Trend', '').strip().lower()})")
            alerts.setdefault(code.strip(), []).append(
                LiveAlert(kind=kind, reason=reason, detail="; ".join(d for d in details if d.strip()))
            )
    return alerts


def faa_status() -> dict[str, list[LiveAlert]] | None:
    def load():
        try:
            with _client() as client:
                response = client.get(FAA_URL)
                response.raise_for_status()
                return parse_faa(response.text)
        except Exception as exc:
            logger.warning("FAA status unavailable: %s", exc)
            return None
    return _cached("faa", get_settings().live_cache_seconds, load)


def forecast(code: str, travel_date: date | None) -> list[Forecast] | None:
    lat, lon = AIRPORTS[code][2], AIRPORTS[code][3]

    def load():
        try:
            with _client() as client:
                points = client.get(NWS_POINTS.format(lat=lat, lon=lon))
                points.raise_for_status()
                periods = client.get(points.json()["properties"]["forecast"])
                periods.raise_for_status()
                return periods.json()["properties"]["periods"]
        except Exception as exc:
            logger.warning("NWS forecast unavailable for %s: %s", code, exc)
            return None

    periods = _cached(f"nws:{code}", 1800, load)
    if periods is None:
        return None
    if travel_date:
        periods = [p for p in periods if p["startTime"][:10] == travel_date.isoformat()] or periods[:2]
    return [Forecast(name=p["name"], summary=p["shortForecast"], temperature=p["temperature"],
                     unit=p["temperatureUnit"], wind=p.get("windSpeed", "")) for p in periods[:2]]


def airport_live(code: str, travel_date: date | None, include_forecast: bool) -> AirportLive:
    status = faa_status()
    return AirportLive(
        airport=code,
        status_available=status is not None,
        alerts=(status or {}).get(code, []),
        forecast=forecast(code, travel_date) if include_forecast else None,
    )

"""Turns computed numbers into short, plain-English advice.

The LLM only rephrases facts we computed and pass in; it never invents statistics. If no API key is
configured or the call fails, a deterministic template produces the same advice.
"""

import json
import logging
from functools import lru_cache

from openai import OpenAI

from app.core.config import get_settings
from app.schemas import Advice, RouteReport

logger = logging.getLogger(__name__)
MONTHS = ["", "January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]
HOURS = {h: f"{(h % 12) or 12} {'AM' if h < 12 else 'PM'}" for h in range(24)}

SYSTEM = (
    "You are a concise travel analyst. Using ONLY the JSON facts provided, write 2-3 short sentences for a traveler: "
    "how reliable this trip usually is, the main reason for delays, and one concrete choice that improves the odds "
    "(airline or departure time). Use the exact numbers given, rounded to whole percents. Calm, helpful tone. "
    "No greetings, no markdown."
)


def facts(report: RouteReport, predicted: float | None) -> dict:
    best_hour = min(report.by_hour, key=lambda s: s.disruption_rate, default=None)
    worst_hour = max(report.by_hour, key=lambda s: s.disruption_rate, default=None)
    return {
        "route": f"{report.origin} to {report.dest}",
        "period": MONTHS[report.month] if report.month else "the past year",
        "flights_analyzed": report.flights_analyzed,
        "on_time_pct": round(report.on_time_rate * 100),
        "cancel_pct": round(report.cancel_rate * 100, 1),
        "typical_delay_when_late_min": report.avg_delay_minutes,
        "top_delay_cause": report.causes[0].label if report.causes else None,
        "top_delay_cause_pct": round(report.causes[0].share * 100) if report.causes else None,
        "most_reliable_airline": report.airlines[0].name if report.airlines else None,
        "most_reliable_airline_on_time_pct": round(report.airlines[0].on_time_rate * 100) if report.airlines else None,
        "safest_departure_hour": HOURS[best_hour.slot] if best_hour else None,
        "riskiest_departure_hour": HOURS[worst_hour.slot] if worst_hour else None,
        "model_disruption_chance_pct": round(predicted * 100) if predicted is not None else None,
    }


def template_advice(f: dict) -> str:
    parts = [f"Across {f['flights_analyzed']:,} past flights in {f['period']}, {f['route']} arrived on time "
             f"{f['on_time_pct']}% of the time, with a typical delay of "
             f"{f['typical_delay_when_late_min']} minutes when late."]
    if f["top_delay_cause"]:
        parts.append(f"The biggest source of delay is {f['top_delay_cause'].lower()} ({f['top_delay_cause_pct']}%).")
    tips = []
    if f["most_reliable_airline"]:
        best = f["most_reliable_airline"]
        tips.append(f"{best} has the best record ({f['most_reliable_airline_on_time_pct']}% on time)")
    if f["safest_departure_hour"]:
        tips.append(f"departures around {f['safest_departure_hour']} are the most reliable")
    if tips:
        parts.append("For better odds: " + " and ".join(tips) + ".")
    return " ".join(parts)


@lru_cache
def _client() -> OpenAI | None:
    s = get_settings()
    return OpenAI(api_key=s.llm_api_key, base_url=s.llm_base_url, timeout=s.llm_timeout_seconds,
                  max_retries=1) if s.llm_api_key else None


def advise(report: RouteReport, predicted: float | None) -> Advice:
    f = facts(report, predicted)
    client = _client()
    if client is not None:
        try:
            response = client.chat.completions.create(
                model=get_settings().llm_model, temperature=0.2, max_tokens=180,
                messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": json.dumps(f)}],
            )
            text = (response.choices[0].message.content or "").strip()
            if text:
                return Advice(text=text, generated_by="llm")
        except Exception as exc:
            logger.warning("LLM advice failed, using template: %s", exc)
    return Advice(text=template_advice(f), generated_by="template")

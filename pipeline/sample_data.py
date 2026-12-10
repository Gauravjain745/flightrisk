"""Synthetic flights in the exact BTS On-Time Performance CSV schema.

Used only for tests and offline development, so the real pipeline code path is exercised end to end.
Real data comes from pipeline/download.py. Effects (winter storms, evening congestion, late-aircraft
cascades) are built in so outputs look plausible, but they are not real statistics.
"""

import csv
import random
from datetime import date, timedelta
from pathlib import Path

from pipeline.airports import AIRPORTS

COLUMNS = [
    "FlightDate", "Month", "DayOfWeek", "Reporting_Airline", "Flight_Number_Reporting_Airline", "Origin", "Dest",
    "CRSDepTime", "CRSArrTime", "DepDelay", "ArrDelay", "Cancelled", "Diverted", "Distance",
    "CarrierDelay", "WeatherDelay", "NASDelay", "SecurityDelay", "LateAircraftDelay",
]

HUB_CARRIERS = {
    "ORD": ["UA", "AA"], "ATL": ["DL"], "DFW": ["AA"], "DEN": ["UA", "WN"], "CLT": ["AA"], "IAH": ["UA"],
    "EWR": ["UA"], "JFK": ["B6", "DL", "AA"], "LGA": ["DL", "AA"], "SEA": ["AS", "DL"], "MSP": ["DL"],
    "DTW": ["DL"], "PHX": ["AA", "WN"], "LAS": ["WN"], "MDW": ["WN"], "SFO": ["UA"], "LAX": ["AA", "DL", "UA"],
}
WINTER_HUBS = {"ORD", "MDW", "DEN", "MSP", "DTW", "BOS", "EWR", "JFK", "LGA", "PHL", "BWI", "DCA", "IAD", "SLC"}
STORM_HUBS = {"MCO", "MIA", "FLL", "TPA", "IAH", "ATL", "DFW", "AUS"}
CARRIER_QUALITY = {"DL": 0.8, "AS": 0.85, "UA": 1.0, "AA": 1.1, "WN": 1.05, "B6": 1.3, "NK": 1.25, "F9": 1.3}


def _delay_pressure(origin: str, dest: str, month: int, hour: int, carrier: str) -> float:
    p = 0.12
    if month in (12, 1, 2) and (origin in WINTER_HUBS or dest in WINTER_HUBS):
        p += 0.09
    if month in (6, 7, 8) and (origin in STORM_HUBS or dest in STORM_HUBS):
        p += 0.08
    if origin in ("EWR", "LGA", "JFK", "ORD", "SFO"):
        p += 0.05
    p += {5: -0.06, 6: -0.06, 7: -0.04, 8: -0.02}.get(hour, 0.0) + (0.07 if 16 <= hour <= 21 else 0.0)
    return max(0.03, p * CARRIER_QUALITY.get(carrier, 1.0))


def generate(path: Path, start: date, days: int, flights_per_day: int = 2500, seed: int = 42) -> int:
    rng = random.Random(seed)
    codes = list(AIRPORTS)
    rows = 0
    with path.open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(COLUMNS)
        for d in range(days):
            day = start + timedelta(days=d)
            for _ in range(flights_per_day):
                origin, dest = rng.sample(codes, 2)
                carriers = HUB_CARRIERS.get(origin) or HUB_CARRIERS.get(dest) or ["WN", "AA", "DL", "UA", "NK"]
                carrier = rng.choice(carriers + ["WN", "NK", "B6"][: rng.randint(0, 1)])
                hour = rng.choices(range(5, 24), weights=[3, 6, 7, 7, 6, 6, 6, 6, 6, 6, 6, 7, 7, 6, 5, 4, 3, 2, 1])[0]
                minute = rng.choice([0, 10, 15, 25, 30, 40, 45, 55])
                block_min = rng.randint(75, 330)
                arr = (hour * 60 + minute + block_min) % 1440
                pressure = _delay_pressure(origin, dest, day.month, hour, carrier)
                cancelled = rng.random() < pressure * 0.12
                causes = [""] * 5
                if cancelled:
                    dep_delay = arr_delay = ""
                elif rng.random() < pressure * 1.6:
                    arr_delay = int(rng.expovariate(1 / 45)) + 16
                    dep_delay = max(0, arr_delay + rng.randint(-12, 6))
                    weights = [0.30, 0.08 + pressure * 0.5, 0.25, 0.01, 0.36]
                    split = [w * rng.random() for w in weights]
                    total = sum(split)
                    mins = [int(arr_delay * s / total) for s in split]
                    mins[4] += arr_delay - sum(mins)
                    causes = mins
                else:
                    arr_delay = rng.randint(-25, 14)
                    dep_delay = max(-10, arr_delay + rng.randint(-6, 6))
                writer.writerow([
                    day.isoformat(), day.month, day.isoweekday(), carrier, rng.randint(100, 3999), origin, dest,
                    f"{hour:02d}{minute:02d}", f"{arr // 60:02d}{arr % 60:02d}", dep_delay, arr_delay,
                    "1.00" if cancelled else "0.00", "0.00", rng.randint(200, 2600), *causes,
                ])
                rows += 1
    return rows

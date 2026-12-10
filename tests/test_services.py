from pathlib import Path

from app.services import advisor
from app.services.layover import BIN_BOUNDS, miss_probability
from app.services.live import parse_faa


def test_miss_probability_interpolates_within_bins():
    bins = [0] * len(BIN_BOUNDS)
    bins[2] = 100                                   # all 100 arrivals were 15-30 min late
    row = [110, 10, *bins]                          # plus 10 cancellations
    assert miss_probability(row, 0) == 1.0
    assert abs(miss_probability(row, 22.5) - (50 + 10) / 110) < 1e-9
    assert abs(miss_probability(row, 60) - 10 / 110) < 1e-9


def test_parse_faa_groups_by_airport():
    alerts = parse_faa((Path(__file__).parent / "fixtures/faa_status.xml").read_text())
    assert set(alerts) == {"EWR", "ORD"}
    assert alerts["EWR"][0].kind == "Ground Delay Programs"
    assert "departure 16 minutes-30 minutes" in alerts["ORD"][0].detail


def test_llm_failure_falls_back_to_template(monkeypatch, client):
    class Broken:
        class chat:  # noqa: N801
            class completions:  # noqa: N801
                @staticmethod
                def create(**_):
                    raise TimeoutError("provider down")

    monkeypatch.setattr(advisor, "_client", lambda: Broken())
    advice = client.get("/api/v1/trips/ATL/MCO/advice", params={"date": "2025-02-10"}).json()
    assert advice["generated_by"] == "template"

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


def test_safest_hour_ignores_thin_samples():
    from app.schemas import RouteReport, SlotRisk

    report = RouteReport(
        origin="ATL", dest="MCO", month=12, time_block=None, flights_analyzed=500, on_time_rate=0.7,
        delay_rate=0.25, cancel_rate=0.05, avg_delay_minutes=60, causes=[], airlines=[], by_day=[],
        by_hour=[SlotRisk(slot=5, flights=4, disruption_rate=0.0), SlotRisk(slot=8, flights=120, disruption_rate=0.15),
                 SlotRisk(slot=19, flights=90, disruption_rate=0.4)],
    )
    f = advisor.facts(report, None)
    assert f["safest_departure_hour"] == "8 AM"
    assert f["riskiest_departure_hour"] == "7 PM"


def test_retired_model_falls_back(monkeypatch):
    class Models:
        @staticmethod
        def list():
            class R:
                data = [type("M", (), {"id": "openai/gpt-oss-120b"})(), type("M", (), {"id": "llama-3.1-8b-instant"})()]
            return R()

    class Client:
        models = Models()

    advisor._model.cache_clear()
    monkeypatch.setattr(advisor, "_client", lambda: Client())
    assert advisor._model() == "openai/gpt-oss-120b"
    advisor._model.cache_clear()

from datetime import date, timedelta
from pathlib import Path

from app.services import live

DATE = "2025-03-14"


def test_trip_report(client):
    r = client.get("/api/v1/trips/ORD/LGA", params={"date": DATE, "time_block": "evening"})
    assert r.status_code == 200
    body = r.json()
    report = body["report"]
    assert report["flights_analyzed"] > 0
    assert 0 <= report["on_time_rate"] <= 1
    assert abs(sum(c["share"] for c in report["causes"]) - 1) < 0.01
    assert report["airlines"] == sorted(report["airlines"], key=lambda a: a["on_time_rate"], reverse=True)
    assert 0 < body["predicted_disruption"] < 1
    assert all(0 < a["predicted_disruption"] < 1 for a in report["airlines"])


def test_lowercase_codes_accepted(client):
    assert client.get("/api/v1/trips/ord/lga", params={"date": DATE}).status_code == 200


def test_unknown_airport_and_same_airport(client):
    assert client.get("/api/v1/trips/XYZ/LGA", params={"date": DATE}).status_code == 404
    assert client.get("/api/v1/trips/ORD/ORD", params={"date": DATE}).status_code == 422


def test_advice_falls_back_to_template_without_llm(client):
    advice = client.get("/api/v1/trips/ORD/LGA/advice", params={"date": DATE}).json()
    assert advice["generated_by"] == "template"
    assert "ORD to LGA" in advice["text"]


def test_layover_more_time_means_more_coverage(client):
    def coverage(minutes):
        return client.get("/api/v1/layover", params={"airport": "ORD", "date": DATE, "time_block": "evening",
                                                      "layover_minutes": minutes}).json()["buffer_coverage"]
    assert coverage(45) < coverage(90) < coverage(180)


def test_meta_reports_dataset_and_model(client):
    meta = client.get("/api/v1/meta").json()
    assert meta["source"] == "sample"
    assert meta["airports"] == 30
    assert "roc_auc" in meta["model"]


def test_live_status_uses_faa_feed(client, monkeypatch):
    parsed = live.parse_faa((Path(__file__).parent / "fixtures/faa_status.xml").read_text())
    monkeypatch.setattr(live, "faa_status", lambda: parsed)
    monkeypatch.setattr(live, "forecast", lambda code, d: None)
    soon = (date.today() + timedelta(days=1)).isoformat()
    body = client.get("/api/v1/live/ORD", params={"date": soon}).json()
    assert body["status_available"] is True
    assert body["alerts"][0]["reason"] == "WX:Snow"
    assert client.get("/api/v1/live/DEN").json()["alerts"] == []


def test_live_status_degrades_gracefully(client, monkeypatch):
    monkeypatch.setattr(live, "faa_status", lambda: None)
    body = client.get("/api/v1/live/ORD").json()
    assert body["status_available"] is False


def test_health_and_dashboard(client):
    assert client.get("/health").json() == {"status": "ok"}
    assert "FlightRisk" in client.get("/").text

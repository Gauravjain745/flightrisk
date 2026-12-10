import csv

import duckdb

from pipeline.sample_data import COLUMNS
from pipeline.transform import build_clean, build_marts


def _row(**overrides):
    base = dict(FlightDate="2025-03-03", Month=3, DayOfWeek=1, Reporting_Airline="UA",
                Flight_Number_Reporting_Airline=1,
                Origin="ORD", Dest="LGA", CRSDepTime="0705", CRSArrTime="1010", DepDelay=0, ArrDelay=0,
                Cancelled="0.00", Diverted="0.00", Distance=733, CarrierDelay="", WeatherDelay="", NASDelay="",
                SecurityDelay="", LateAircraftDelay="")
    return base | overrides


def test_clean_filters_scope_and_handles_cancellations(tmp_path):
    rows = [
        _row(ArrDelay=40, CarrierDelay=10, LateAircraftDelay=30),
        _row(ArrDelay="", Cancelled="1.00"),
        _row(ArrDelay=5, Diverted="1.00"),             # diverted -> dropped
        _row(Origin="ABQ", ArrDelay=0),                 # outside top-30 scope -> dropped
        _row(ArrDelay=-12, CRSDepTime="1830"),
    ]
    path = tmp_path / "raw.csv"
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)

    con = duckdb.connect()
    assert build_clean(con, raw_glob=str(path), out=tmp_path / "clean.parquet") == 3

    stats = {r[4]: r for r in build_marts(con)["route_stats"].fetchall()}
    morning = stats["morning"]
    assert morning[5:8] == (2, 1, 1)                    # flights, cancelled, delayed
    assert morning[8] == 40 and morning[9] == 10 and morning[13] == 30
    assert stats["evening"][7] == 0                     # early arrival is not a delay


def test_arrival_histogram_bins_sum_to_operated(warehouse):
    con = warehouse["con"]
    flights, cancelled, binned = con.sql(
        "SELECT SUM(flights), SUM(cancelled), SUM(bin_0+bin_1+bin_2+bin_3+bin_4+bin_5+bin_6+bin_7+bin_8) "
        "FROM (" + build_marts(con)["arrival_hist"].sql_query() + ")").fetchall()[0]
    assert binned == flights - cancelled


def test_model_beats_chance(warehouse):
    m = warehouse["metrics"]
    assert m["roc_auc"] > 0.55
    assert 0 < m["base_rate"] < 1

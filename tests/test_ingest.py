from datetime import date

from pipeline import ingest as ing
from pipeline.sample_data import generate


def test_candidate_months_go_back_from_last_month():
    months = ing.candidate_months(3, today=date(2026, 2, 15), lookback_extra=1)
    assert months == [(2026, 1), (2025, 12), (2025, 11), (2025, 10)]


def test_ingest_is_incremental_and_prunes(tmp_path, monkeypatch):
    clean, raw = tmp_path / "clean", tmp_path / "raw"
    calls = []

    def fake_fetch(year, month, work_dir):
        calls.append((year, month))
        if (year, month) >= (2026, 1):
            return None                                  # not published yet
        work_dir.mkdir(parents=True, exist_ok=True)
        csv = work_dir / f"{year}_{month}.csv"
        generate(csv, date(year, month, 1), days=2, flights_per_day=50, seed=month)
        return csv

    monkeypatch.setattr(ing, "candidate_months", lambda n, today=None: [(2026, 2), (2026, 1), (2025, 12),
                                                                          (2025, 11), (2025, 10), (2025, 9)])
    clean.mkdir()
    (clean / "flights_2024_01.parquet").write_bytes(b"stale")

    first = ing.ingest(3, clean_dir=clean, raw_dir=raw, fetch=fake_fetch)
    assert [p.name for p in first] == ["flights_2025_10.parquet", "flights_2025_11.parquet",
                                       "flights_2025_12.parquet"]
    assert not (clean / "flights_2024_01.parquet").exists()
    assert not list(raw.glob("*.csv"))                    # raw files deleted after conversion

    calls.clear()
    ing.ingest(3, clean_dir=clean, raw_dir=raw, fetch=fake_fetch)
    assert calls == [(2026, 2), (2026, 1)]                # existing months are not re-downloaded


def test_blocked_newest_month_is_skipped(tmp_path, monkeypatch):
    def flaky_fetch(year, month, work_dir):
        if (year, month) == (2026, 1):
            raise RuntimeError("server disconnected")
        work_dir.mkdir(parents=True, exist_ok=True)
        csv = work_dir / f"{year}_{month}.csv"
        generate(csv, date(year, month, 1), days=1, flights_per_day=30, seed=month)
        return csv

    monkeypatch.setattr(ing, "candidate_months", lambda n, today=None: [(2026, 1), (2025, 12), (2025, 11)])
    kept = ing.ingest(2, clean_dir=tmp_path / "c", raw_dir=tmp_path / "r", fetch=flaky_fetch)
    assert [p.name for p in kept] == ["flights_2025_11.parquet", "flights_2025_12.parquet"]


def test_hf_mirror_ingest_from_parquet(tmp_path):
    import duckdb

    from pipeline.hf_source import ingest_hf

    csv = tmp_path / "src.csv"
    generate(csv, date(2025, 1, 1), days=90, flights_per_day=60, seed=3)
    mirror = tmp_path / "mirror.parquet"
    duckdb.sql(f"COPY (SELECT * EXCLUDE (Month, DayOfWeek) FROM read_csv('{csv}')) TO '{mirror}' (FORMAT parquet)")

    clean = tmp_path / "clean"
    kept = ingest_hf(2, clean_dir=clean, urls=[str(mirror)], raw_dir=tmp_path / "raw")
    assert [p.name for p in kept] == ["flights_2025_02.parquet", "flights_2025_03.parquet"]
    assert not (clean / "_chunks").exists()
    again = ingest_hf(2, clean_dir=clean, urls=[str(mirror)], raw_dir=tmp_path / "raw")
    assert again == kept

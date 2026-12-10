"""Raw BTS CSVs -> cleaned Parquet (DuckDB) -> small serving marts.

Millions of raw rows are reduced to compact aggregate tables so the API answers any route query
in milliseconds from a free-tier Postgres instance.
"""

from pathlib import Path

import duckdb

from pipeline.airports import AIRPORTS

CLEAN_DIR = Path("data/clean")
CLEAN_GLOB = str(CLEAN_DIR / "*.parquet")

# Arrival-delay histogram edges in minutes: (-inf,0], (0,15], (15,30], ... (180, inf)
HIST_EDGES = [0, 15, 30, 45, 60, 90, 120, 180]
HIST_COLUMNS = [f"bin_{i}" for i in range(len(HIST_EDGES) + 1)]

TIME_BLOCK_SQL = """
    CASE WHEN {h} BETWEEN 5 AND 10 THEN 'morning'
         WHEN {h} BETWEEN 11 AND 15 THEN 'midday'
         WHEN {h} BETWEEN 16 AND 20 THEN 'evening'
         ELSE 'night' END
"""

CAUSES = ["carrier", "weather", "nas", "security", "late_aircraft"]


def clean_select(source: str, where: str = "TRUE") -> str:
    """Typed, scoped SELECT over any relation with the BTS On-Time Performance column names."""
    airports = ", ".join(f"'{c}'" for c in AIRPORTS)
    dep_hour = "CAST(CRSDepTime AS INTEGER) // 100 % 24"
    arr_hour = "CAST(CRSArrTime AS INTEGER) // 100 % 24"
    return f"""
        SELECT
            CAST(FlightDate AS DATE)                           AS flight_date,
            month(CAST(FlightDate AS DATE))                    AS month,
            isodow(CAST(FlightDate AS DATE))                   AS dow,
            CAST(Reporting_Airline AS VARCHAR)                 AS carrier,
            CAST(Origin AS VARCHAR)                            AS origin,
            CAST(Dest AS VARCHAR)                              AS dest,
            {dep_hour}                                         AS dep_hour,
            {arr_hour}                                         AS arr_hour,
            {TIME_BLOCK_SQL.format(h=dep_hour)}                AS dep_block,
            {TIME_BLOCK_SQL.format(h=arr_hour)}                AS arr_block,
            TRY_CAST(ArrDelay AS DOUBLE)                       AS arr_delay,
            CAST(Cancelled AS DOUBLE) = 1                      AS cancelled,
            COALESCE(TRY_CAST(CarrierDelay AS DOUBLE), 0)      AS carrier_min,
            COALESCE(TRY_CAST(WeatherDelay AS DOUBLE), 0)      AS weather_min,
            COALESCE(TRY_CAST(NASDelay AS DOUBLE), 0)          AS nas_min,
            COALESCE(TRY_CAST(SecurityDelay AS DOUBLE), 0)     AS security_min,
            COALESCE(TRY_CAST(LateAircraftDelay AS DOUBLE), 0) AS late_aircraft_min
        FROM {source}
        WHERE Origin IN ({airports}) AND Dest IN ({airports})
          AND COALESCE(CAST(Diverted AS DOUBLE), 0) = 0
          AND (CAST(Cancelled AS DOUBLE) = 1 OR TRY_CAST(ArrDelay AS DOUBLE) IS NOT NULL)
          AND ({where})
    """


def clean_csv(con: duckdb.DuckDBPyConnection, csv_glob: str, out: Path) -> int:
    """One raw BTS CSV (or glob) -> one compact, typed Parquet file scoped to the top-30 airports."""
    out.parent.mkdir(parents=True, exist_ok=True)
    source = f"read_csv('{csv_glob}', header = true, union_by_name = true, all_varchar = true)"
    con.execute(f"COPY ({clean_select(source)}) TO '{out}' (FORMAT parquet, COMPRESSION zstd)")
    return con.sql(f"SELECT count(*) FROM read_parquet('{out}')").fetchall()[0][0]


def load_flights(con: duckdb.DuckDBPyConnection, clean_glob: str = CLEAN_GLOB) -> int:
    """Union all monthly Parquet partitions into the in-memory `flights` table used by the marts."""
    con.execute(f"CREATE OR REPLACE TABLE flights AS SELECT * FROM read_parquet('{clean_glob}')")
    return con.sql("SELECT count(*) FROM flights").fetchall()[0][0]


def build_clean(con: duckdb.DuckDBPyConnection, raw_glob: str, out: Path) -> int:
    clean_csv(con, raw_glob, out)
    return load_flights(con, str(out))


def _delayed() -> str:
    return "(NOT cancelled AND arr_delay >= 15)"


def build_marts(con: duckdb.DuckDBPyConnection, source: str = "bts") -> dict[str, "duckdb.DuckDBPyRelation"]:
    cause_sums = ", ".join(f"SUM({c}_min) AS {c}_min" for c in CAUSES)
    bins = []
    lower = None
    for i, edge in enumerate(HIST_EDGES):
        cond = f"arr_delay <= {edge}" if lower is None else f"arr_delay > {lower} AND arr_delay <= {edge}"
        bins.append(f"COUNT(*) FILTER (WHERE NOT cancelled AND {cond}) AS bin_{i}")
        lower = edge
    bins.append(f"COUNT(*) FILTER (WHERE NOT cancelled AND arr_delay > {lower}) AS bin_{len(HIST_EDGES)}")

    return {
        "route_stats": con.sql(f"""
            SELECT origin, dest, carrier, month, dep_block AS time_block,
                   COUNT(*) AS flights,
                   COUNT(*) FILTER (WHERE cancelled) AS cancelled,
                   COUNT(*) FILTER (WHERE {_delayed()}) AS delayed,
                   COALESCE(SUM(arr_delay) FILTER (WHERE {_delayed()}), 0) AS delay_minutes,
                   {cause_sums}
            FROM flights GROUP BY ALL
        """),
        "route_hour": con.sql(f"""
            SELECT origin, dest, month, dep_hour AS hour, COUNT(*) AS flights,
                   COUNT(*) FILTER (WHERE {_delayed()} OR cancelled) AS disrupted
            FROM flights GROUP BY ALL
        """),
        "route_dow": con.sql(f"""
            SELECT origin, dest, month, dow, COUNT(*) AS flights,
                   COUNT(*) FILTER (WHERE {_delayed()} OR cancelled) AS disrupted
            FROM flights GROUP BY ALL
        """),
        "arrival_hist": con.sql(f"""
            SELECT dest AS airport, carrier, month, arr_block AS time_block,
                   COUNT(*) AS flights, COUNT(*) FILTER (WHERE cancelled) AS cancelled, {", ".join(bins)}
            FROM flights GROUP BY ALL
        """),
        "dataset_info": con.sql(f"""
            SELECT 1 AS id, MIN(flight_date) AS period_start, MAX(flight_date) AS period_end,
                   COUNT(*) AS flights, COUNT(DISTINCT origin || dest) AS routes, '{source}' AS source
            FROM flights
        """),
    }

# ✈ FlightRisk

**Know your trip's odds before you book.** FlightRisk turns millions of real US flight records into a clear answer for any route: how often it runs on time, why it gets delayed, which airline and departure time give you the best odds, and whether your layover is long enough. It adds a machine-learning delay estimate for your travel date, live FAA airport status, and a plain-English summary written by an LLM.

**Live demo:** `https://<your-app>.onrender.com` · **API docs:** `/docs`

![FlightRisk dashboard](docs/screenshot.png)

## The problem

Booking sites show price and duration, not reliability. Travelers can't easily see that one airline on a route runs on time 15 points more often than another, that evening departures in winter are delayed far more than morning ones, or that a 50-minute layover at a busy hub in December often isn't enough. The data to answer this is public (the US Department of Transportation records every domestic flight), but it ships as millions of raw rows that nobody can use directly.

## What it does

| Feature | How |
| --- | --- |
| **Route reliability**: on-time %, cancellations, typical delay when late | Aggregated from BTS on-time records for your route and month |
| **Why delays happen**: airline, weather, air traffic, late aircraft, security | BTS delay-cause minutes, normalized to shares |
| **Best airline and departure time** | Per-airline and per-hour disruption rates; day-of-week pattern |
| **Model estimate for your date** | Gradient-boosted classifier trained on historical flights, evaluated on a later time window |
| **Layover check** | Arrival-delay distribution at the connecting airport, interpolated to your exact layover |
| **Live conditions** | FAA National Airspace System status and National Weather Service forecast (within 6 days) |
| **Plain-English advice** | LLM rewrites the computed facts; never invents numbers; template fallback |

## Architecture

```mermaid
flowchart LR
    subgraph Batch pipeline - GitHub Actions, monthly, incremental
        A[BTS on-time CSVs<br/>~7M flights / year] -->|one month at a time| B[DuckDB<br/>clean + filter]
        B --> C[(Monthly Parquet partitions<br/>GitHub Release, public)]
        C --> D[Serving marts<br/>route, hour, day, arrival histograms]
        C --> E[scikit-learn<br/>delay model + metrics]
    end
    D -->|atomic reload| F[(PostgreSQL<br/>Supabase)]
    E -->|versioned in git| G[FastAPI]
    F --> G
    H[FAA NAS status] -. live, cached .-> G
    I[NWS forecast] -. live, cached .-> G
    G --> J[LLM via OpenAI-compatible API<br/>Groq Llama 3.3]
    G --> K[Web app + REST API]
```

## Engineering decisions

| Decision | Why |
| --- | --- |
| **DuckDB for heavy transforms, Postgres for serving** | Millions of raw rows are crunched in-process in seconds, then reduced to compact marts so every API query is a small indexed aggregate that fits a free-tier database. |
| **Incremental, month-by-month ingestion** | Each month is downloaded, converted to a compressed Parquet partition and the raw CSV deleted immediately, so disk use stays at about one raw month. Months already processed are skipped, and a rolling 24-month window is kept. |
| **Free, public data lake on GitHub Releases** | Cleaned partitions live as release assets: versioned, free, and queryable by URL from DuckDB or pandas. No laptop or paid bucket is needed. |
| **Two interchangeable sources** | The default source is the public Hugging Face mirror of BTS On-Time Performance (identical BTS columns, in Parquet). DuckDB reads only the needed columns over HTTP in a single pass. The direct BTS downloader is kept as a second source, because transtats.bts.gov often refuses scripted and cloud traffic. |
| **Resilient downloader** | The BTS server drops non-browser clients, so the downloader streams with browser headers over HTTP/1.1, alternates hosts and retries with backoff. |
| **Atomic mart reload** | All tables are replaced in one transaction, so users never see a half-loaded dataset. |
| **Time-based model validation** | The model trains on earlier months and is scored on the latest 2 months (ROC-AUC, Brier), so the metric reflects predicting the future rather than memorizing the past. |
| **Histogram-based layover math** | Arrival delays are stored as distributions, not averages, so the app can answer "what share of arrivals fit inside a 55-minute buffer" for any layover length. |
| **LLM only rephrases computed facts** | The prompt contains only numbers the backend calculated, which prevents hallucinated statistics. If the provider fails, a deterministic template takes over. |
| **Live feeds degrade gracefully** | FAA and NWS calls are cached with timeouts; an outage shows "unavailable" instead of breaking the page. |
| **Monthly retraining in CI** | A scheduled workflow downloads new BTS data, reloads Postgres, retrains, and commits the new model, which triggers a redeploy. |
| **Honest data labeling** | Synthetic sample data (for tests and offline work) is flagged end to end; the UI shows a "Demo data" badge when it is in use. |

## Tech stack

**Data:** DuckDB · Parquet · PostgreSQL (Supabase) · SQLAlchemy 2 · Alembic
**ML / AI:** scikit-learn (HistGradientBoosting) · LLM via OpenAI-compatible API (Groq)
**Backend:** FastAPI · Pydantic v2 · structured JSON logging
**Frontend:** HTML/CSS/JS · Chart.js
**Ops:** Docker · GitHub Actions (CI + scheduled pipeline) · Render

## Project structure

```
pipeline/        download (BTS) -> ingest (monthly Parquet) -> transform (DuckDB) -> load (Postgres) -> train
app/
  services/      risk report, layover math, ML predictor, live feeds, LLM advisor
  api.py         REST endpoints
  models.py      serving marts (SQLAlchemy)
  static/        web app
migrations/      Alembic
models/          trained model + evaluation metrics
tests/           runs the full pipeline on synthetic data, then tests every layer
```

## Run it

Everything heavy runs in GitHub Actions. Your machine only needs the code.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt && cp .env.example .env
pytest -q                                    # runs the full pipeline on synthetic data

# Offline demo (synthetic data, clearly labeled in the UI)
alembic upgrade head && python -m pipeline.run --sample && uvicorn app.main:app --reload

# Real data: set DATABASE_URL (Supabase) and run the "Refresh data and retrain" workflow,
# or locally: python -m pipeline.run --months 24
```

## Open dataset

The cleaned data is published as Parquet on this repo's `data` release, one file per month. You can query it directly:

```python
import duckdb
duckdb.sql("""
    SELECT carrier, AVG((arr_delay >= 15)::INT) AS delay_rate
    FROM read_parquet('https://github.com/Gauravjain745/flightrisk/releases/download/data/flights_2026_01.parquet')
    GROUP BY carrier ORDER BY delay_rate
""").show()
```

## Tests and CI

```bash
ruff check . && pytest -q
```

On every push: lint, Alembic upgrade and downgrade against a real Postgres container, the full test suite (which runs the real pipeline end to end on synthetic data), and a Docker build.

## Data sources

- [Bureau of Transportation Statistics: Airline On-Time Performance](https://www.transtats.bts.gov/) (original source)
- [Hugging Face mirror of the BTS data: rwcitek/bts](https://huggingface.co/datasets/rwcitek/bts) (default ingestion source)
- [FAA National Airspace System Status](https://nasstatus.faa.gov/)
- [National Weather Service API](https://www.weather.gov/documentation/services-web-api)

Odds describe historical patterns, not guarantees.

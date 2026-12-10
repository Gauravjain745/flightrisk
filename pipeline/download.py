"""Fetch one month of BTS On-Time Performance data.

Source: https://www.transtats.bts.gov (Reporting Carrier On-Time Performance, 1987-present).
The BTS server drops connections from non-browser clients, so requests use browser headers,
HTTP/1.1 and retries with backoff. The zip is streamed to disk to keep memory flat.
"""

import logging
import time
import zipfile
from pathlib import Path

import httpx

HOSTS = ["https://transtats.bts.gov", "https://www.transtats.bts.gov"]
PATH = "/PREZIP/On_Time_Reporting_Carrier_On_Time_Performance_1987_present_{year}_{month}.zip"
HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
                   "(KHTML, like Gecko) Version/17.0 Safari/605.1.15"),
    "Accept": "application/zip,application/octet-stream,*/*",
}
ATTEMPTS = 5
logger = logging.getLogger(__name__)


def fetch_month(year: int, month: int, work_dir: Path) -> Path | None:
    """Download and unzip one month. Returns the CSV path, or None if BTS hasn't published it."""
    work_dir.mkdir(parents=True, exist_ok=True)
    zip_path = work_dir / f"bts_{year}_{month:02d}.zip"
    csv_path = work_dir / f"bts_{year}_{month:02d}.csv"

    for attempt in range(1, ATTEMPTS + 1):
        host = HOSTS[(attempt - 1) % len(HOSTS)]
        try:
            url = host + PATH.format(year=year, month=month)
            timeout = httpx.Timeout(60, read=300)
            with (httpx.Client(timeout=timeout, headers=HEADERS, follow_redirects=True) as client,
                  client.stream("GET", url) as response):
                if response.status_code == 404:
                    return None
                response.raise_for_status()
                with zip_path.open("wb") as f:
                    for chunk in response.iter_bytes(1 << 20):
                        f.write(chunk)
            if not zipfile.is_zipfile(zip_path):
                logger.info("%s-%02d not published yet", year, month)
                return None
            with zipfile.ZipFile(zip_path) as archive:
                name = next(n for n in archive.namelist() if n.lower().endswith(".csv"))
                with archive.open(name) as src, csv_path.open("wb") as dst:
                    while chunk := src.read(1 << 20):
                        dst.write(chunk)
            logger.info("downloaded %s-%02d (%.0f MB)", year, month, csv_path.stat().st_size / 1e6)
            return csv_path
        except (httpx.HTTPError, OSError) as exc:
            wait = 10 * attempt
            logger.warning("attempt %d/%d for %s-%02d failed (%s); retrying in %ds",
                           attempt, ATTEMPTS, year, month, exc, wait)
            time.sleep(wait)
        finally:
            zip_path.unlink(missing_ok=True)
    raise RuntimeError(f"Could not download {year}-{month:02d} after {ATTEMPTS} attempts")

import logging
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from app.api import router
from app.core.config import get_settings
from app.core.db import engine
from app.core.logging import configure_logging, log_event

settings = get_settings()
configure_logging(settings.log_level)
logger = logging.getLogger("flightrisk")
STATIC = Path(__file__).parent / "static"

app = FastAPI(
    title="FlightRisk",
    version="1.0.0",
    description="Know your trip's real odds before you book: route reliability from millions of US flights, "
                "an ML delay model, layover checks, live FAA status and AI-written advice.",
)
app.add_middleware(GZipMiddleware, minimum_size=1000)


@app.middleware("http")
async def request_logging(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID", uuid.uuid4().hex[:12])
    start = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    if request.url.path.startswith("/api"):
        log_event(logger, "request", request_id=request_id, method=request.method, path=request.url.path,
                  status=response.status_code, ms=round((time.perf_counter() - start) * 1000, 1))
    return response


@app.get("/health", tags=["ops"])
def health():
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return {"status": "ok"}


app.include_router(router)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(STATIC / "index.html")

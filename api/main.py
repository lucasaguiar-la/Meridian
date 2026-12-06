import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from api.routers import (
    collector,
    free_space,
    languages,
    market,
    repositories,
    reports,
    signals,
)
from config.logger import setup_logging
from config.settings import settings
from db.session import engine

setup_logging("meridian.api")
logger = logging.getLogger("meridian.api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Meridian API starting up. Version: %s", settings.app_version)
    yield
    logger.info("Meridian API shutting down.")


app = FastAPI(
    title="Meridian API",
    description="GitHub repository insights platform",
    version=settings.app_version,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

app.include_router(languages.router)
app.include_router(market.router)
app.include_router(repositories.router)
app.include_router(reports.router)
app.include_router(signals.router)
app.include_router(free_space.router)
app.include_router(collector.router)


@app.get("/health", tags=["system"])
def health_check():
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        db_status = "connected"
    except Exception as exc:
        logger.error("Health check: DB connection failed: %s", exc)
        db_status = "unavailable"

    return {
        "status": "ok" if db_status == "connected" else "degraded",
        "db": db_status,
        "version": settings.app_version,
    }

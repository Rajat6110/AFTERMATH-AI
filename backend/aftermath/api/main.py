"""FastAPI application entry point: ``uvicorn aftermath.api.main:app``."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from aftermath import __version__
from aftermath.api.routers import (
    account,
    analyses,
    auth,
    github,
    graph,
    investigations,
    metrics,
    repos,
    runs,
    system,
)
from aftermath.auth import AuthMiddleware
from aftermath.config import get_settings
from aftermath.telemetry import RequestLogMiddleware, setup_logging, setup_tracing


@asynccontextmanager
async def lifespan(_app: FastAPI):
    from aftermath import access

    try:
        access.ensure_owner()  # before any request, so sign-in never has to create it
    except Exception:  # noqa: BLE001 — e.g. migrations not applied yet; requests will say so
        logging.getLogger(__name__).warning("could not ensure the owner account", exc_info=True)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    setup_logging(settings.log_format)
    setup_tracing(settings.otel_endpoint, "aftermath-api")
    settings.repos_dir.mkdir(parents=True, exist_ok=True)

    app = FastAPI(
        title="Aftermath API",
        version=__version__,
        description="Codebase intelligence: ingestion, dependency graphs and change impact.",
        lifespan=lifespan,
    )
    app.add_middleware(AuthMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(RequestLogMiddleware)  # outermost: sees every request and its status
    app.include_router(auth.router)
    app.include_router(account.router)
    app.include_router(system.router)
    app.include_router(repos.router)
    app.include_router(runs.router)
    app.include_router(graph.router)
    app.include_router(analyses.router)
    app.include_router(investigations.router)
    app.include_router(github.router)
    app.include_router(metrics.router)
    return app


app = create_app()

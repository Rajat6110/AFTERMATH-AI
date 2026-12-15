"""FastAPI application entry point: ``uvicorn aftermath.api.main:app``."""

from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from aftermath import __version__
from aftermath.api.routers import analyses, auth, github, graph, investigations, repos, runs, system
from aftermath.auth import AuthMiddleware
from aftermath.config import get_settings


def create_app() -> FastAPI:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = get_settings()
    settings.repos_dir.mkdir(parents=True, exist_ok=True)

    app = FastAPI(
        title="Aftermath API",
        version=__version__,
        description="Codebase intelligence: ingestion, dependency graphs and change impact.",
    )
    app.add_middleware(AuthMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(auth.router)
    app.include_router(system.router)
    app.include_router(repos.router)
    app.include_router(runs.router)
    app.include_router(graph.router)
    app.include_router(analyses.router)
    app.include_router(investigations.router)
    app.include_router(github.router)
    return app


app = create_app()

"""FastAPI application entry point. Owner: Person A.

    cd api && uvicorn app.main:app --reload --port 8000

create_app() wires the configured adapters (app/api/deps.py) and every route in SCHEMA.md §4.1 (app/api/routes.py).
Tests build their own app with a temporary database and a chosen reasoning adapter.

Environment: DATABASE_PATH (default api/data/sardar.db), FIXTURES_DIR (default fixtures/), CORS_ORIGINS,
GROQ_API_KEY / GROQ_MODEL (read by Person B's Groq adapter; without them the llm adapter falls back to rules).

CORS: the Next.js UI (http://localhost:3000) calls this API from the browser, so its origin must be allowed.
Override the list with CORS_ORIGINS (comma-separated), e.g. CORS_ORIGINS=http://localhost:3001.
"""
from __future__ import annotations

import os
from typing import Any, Callable, Optional

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import deps, errors
from app.api.routes import router
from app.config import AppConfig

DEFAULT_CORS_ORIGINS = "http://localhost:3000,http://127.0.0.1:3000"


def cors_origins() -> list[str]:
    raw = os.environ.get("CORS_ORIGINS", DEFAULT_CORS_ORIGINS)
    return [o.strip().rstrip("/") for o in raw.split(",") if o.strip()]


def create_app(cfg: Optional[AppConfig] = None, db_path: Optional[str] = None, fixtures: Optional[str] = None,
               reasoning_factory: Optional[Callable[[Any], Any]] = None) -> FastAPI:
    app = FastAPI(title="Sardar", version="0.3.0",
                  description="Bounded AI incident commander for the CHA-BAGAN OPS AI challenge.")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins(),
        allow_methods=["GET", "POST", "PUT", "PATCH"],     # the methods in SCHEMA.md §4.1
        allow_headers=["Content-Type"],
        allow_credentials=False,                          # no cookies: roles travel in the request body
    )
    errors.install(app)
    app.state.container = deps.build(cfg, db_path, fixtures, reasoning_factory)
    app.include_router(router())
    return app


app = create_app()

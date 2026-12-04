"""FastAPI application entry point.

    cd api && uvicorn app.main:app --reload --port 8000

Scaffold (Prompt A0): only GET /health so far. The full /health shape in SCHEMA.md §4.1
({api, db, ai, mode}) and the other routes arrive with app/api/routes.py in P3.

CORS: the Next.js UI (http://localhost:3000) calls this API from the browser, so its origin must be allowed.
Override the list with CORS_ORIGINS (comma-separated), e.g. CORS_ORIGINS=http://localhost:3001.
"""
from __future__ import annotations

import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

DEFAULT_CORS_ORIGINS = "http://localhost:3000,http://127.0.0.1:3000"


def cors_origins() -> list[str]:
    raw = os.environ.get("CORS_ORIGINS", DEFAULT_CORS_ORIGINS)
    return [o.strip().rstrip("/") for o in raw.split(",") if o.strip()]


app = FastAPI(title="Sardar", version="0.1.0",
              description="Bounded AI incident commander for the CHA-BAGAN OPS AI challenge.")
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins(),
    allow_methods=["GET", "POST", "PUT", "PATCH"],     # the methods in SCHEMA.md §4.1
    allow_headers=["Content-Type"],
    allow_credentials=False,                          # no cookies: roles travel in the request body
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"api": "ok"}

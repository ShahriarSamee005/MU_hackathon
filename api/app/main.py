"""FastAPI application entry point.

    cd api && uvicorn app.main:app --reload --port 8000

Scaffold (Prompt A0): only GET /health so far. The full /health shape in SCHEMA.md §4.1
({api, db, ai, mode}) and the other routes arrive with app/api/routes.py in P3.
"""
from __future__ import annotations

from fastapi import FastAPI

app = FastAPI(title="Sardar", version="0.1.0",
              description="Bounded AI incident commander for the CHA-BAGAN OPS AI challenge.")


@app.get("/health")
def health() -> dict[str, str]:
    return {"api": "ok"}

"""GET /health (SCHEMA.md §4.1) and CORS. Also guards against dependency breakage: a broken FastAPI/OpenTelemetry
pairing turns every request into a 500. Uses a test app on a temporary database, never api/data/sardar.db."""
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

from app.adapters.rules_reasoning import RulesReasoning
from app.main import create_app

app = create_app(db_path=str(Path(tempfile.mkdtemp()) / "health.db"), reasoning_factory=lambda _: RulesReasoning())


def test_health_ok():
    client = TestClient(app)
    body = client.get("/health").json()
    assert body["api"] == "ok" and body["db"] == "ok" and body["mode"] in ("normal", "degraded")
    assert body["ai"] == {"adapter": "rules", "available": True}
    assert client.get("/no-such-route").status_code == 404


def test_cors_allows_the_ui_origin():
    client = TestClient(app)
    ui = "http://localhost:3000"
    got = client.get("/health", headers={"Origin": ui})
    assert got.headers.get("access-control-allow-origin") == ui
    preflight = client.options("/health", headers={"Origin": ui, "Access-Control-Request-Method": "POST",
                                                   "Access-Control-Request-Headers": "content-type"})
    assert preflight.status_code == 200
    assert preflight.headers.get("access-control-allow-origin") == ui


def test_cors_refuses_other_origins():
    got = TestClient(app).get("/health", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in got.headers

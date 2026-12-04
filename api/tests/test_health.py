"""GET /health answers {"api": "ok"} (Prompt A0 VERIFY). Also guards against dependency breakage: a broken
FastAPI/OpenTelemetry pairing turns every request into a 500."""
from fastapi.testclient import TestClient

from app.main import app


def test_health_ok():
    client = TestClient(app)
    assert client.get("/health").json() == {"api": "ok"}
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

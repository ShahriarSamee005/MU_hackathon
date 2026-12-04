"""GET /health answers {"api": "ok"} (Prompt A0 VERIFY). Also guards against dependency breakage: a broken
FastAPI/OpenTelemetry pairing turns every request into a 500."""
from fastapi.testclient import TestClient

from app.main import app


def test_health_ok():
    client = TestClient(app)
    assert client.get("/health").json() == {"api": "ok"}
    assert client.get("/no-such-route").status_code == 404

"""Rebuild the UI mocks from the API's own samples and fixtures. Owner: Person B.

    cd api && .venv/Scripts/python ../web/mocks/sync_mocks.py      (Windows)
    cd api && .venv/bin/python ../web/mocks/sync_mocks.py          (macOS/Linux)

Run it whenever api/samples/*.json change, so the mocks never drift from what the API returns.
  incident_<S>.json  = api/samples/incident_<S>.json as-is; ai is filled from api/samples/ai_<S>.json
                       (a real, guardrail-checked Groq output) when that file exists, otherwise left null
  incidents.json     = the GET /incidents list built from those incidents
  evidence.json      = {scenario_id: {evidence_id: record}}: ids repeat across scenarios (CFG-014 is in A and G)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
API = REPO / "api"
sys.path.insert(0, str(API))

from app.adapters.fixture_telemetry import FixtureTelemetry  # noqa: E402
from app.config import load_config, observe_settings  # noqa: E402

SAMPLES = API / "samples"
MOCKS = Path(__file__).resolve().parent


def write(name: str, obj) -> None:
    (MOCKS / name).write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> None:
    cfg = load_config()
    service = observe_settings(cfg).service      # the edge-path service slo.yaml observes
    incidents, evidence = [], {}
    for path in sorted(SAMPLES.glob("incident_*.json")):
        inc = json.loads(path.read_text(encoding="utf-8"))
        sid = inc["scenario_id"]
        ai_path = SAMPLES / f"ai_{sid}.json"
        if inc.get("ai") is None and ai_path.exists():
            inc["ai"] = {"adapter": "llm", "available": True,
                         "output": json.loads(ai_path.read_text(encoding="utf-8")), "rejections": []}
        write(f"incident_{sid}.json", inc)

        attr = inc.get("attribution") or {}
        incidents.append({
            "id": inc["id"], "scenario_id": sid, "status": inc["status"], "severity": inc.get("severity"),
            "service": service, "failing_edge": attr.get("failing_edge"),
            "burn": inc["observe"]["burn"]["short_burn"], "budget_consumed_pct": inc["budget"]["consumed_pct"],
            "created_at": inc["decision_time"], "updated_at": inc["decision_time"],
        })

        data = FixtureTelemetry(REPO / "fixtures", inc["reading"], cfg.slo.safety.bot_authors_pattern).load(sid)
        records = [*data.metrics, *data.logs, *data.spans, *data.revisions, *data.change_events]
        evidence[sid] = {r.id: r.model_dump(mode="json") for r in records}

    write("incidents.json", incidents)
    write("evidence.json", evidence)
    print(f"mocks: {len(incidents)} incidents ({', '.join(i['scenario_id'] for i in incidents)}), "
          f"{sum(map(len, evidence.values()))} evidence records")


if __name__ == "__main__":
    main()

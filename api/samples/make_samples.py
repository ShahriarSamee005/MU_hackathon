"""Write api/samples/incident_A.json and incident_B.json for Person B (Prompt A1).

IncidentDetail shape from SCHEMA.md §4.2 with `observe` filled from the real engine and every later section null
(attribution, impact, ai, plan, verification are P2/P3). Regenerate whenever ObserveResult changes:

    cd api && python samples/make_samples.py

Times in the samples are shown in the configured display offset (UTC+6), as the UI will show them.
"""
from __future__ import annotations

import json
import sys
from datetime import timedelta, timezone
from pathlib import Path

API = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(API))

from app.adapters.fixture_telemetry import FixtureTelemetry  # noqa: E402
from app.config import load_config, observe_settings  # noqa: E402
from app.domain.slo import recompute  # noqa: E402

FIXTURES = API.parent / "fixtures"


def display_tz(offset: str) -> timezone:
    sign = -1 if offset.startswith("-") else 1
    hours, minutes = offset.lstrip("+-").split(":")
    return timezone(sign * timedelta(hours=int(hours), minutes=int(minutes)))


def incident(incident_id: str, scenario_id: str) -> dict:
    cfg = load_config()
    tz = display_tz(cfg.slo.timezone.display)
    data = FixtureTelemetry(FIXTURES, cfg.slo.reading, cfg.slo.safety.bot_authors_pattern).load(scenario_id)
    observe = recompute(data, observe_settings(cfg))
    at = data.decision_time.astimezone(tz).isoformat()
    status = "DETECTED" if observe.is_burning else "NO_PAGE"
    history = [
        {"event_type": "incident_detected", "actor": "pipeline", "at": at,
         "note": f"scenario {scenario_id} replayed ({data.reading} reading)"},
        {"event_type": "indicator_computed", "actor": "pipeline", "at": at,
         "note": f"user-visible {observe.user_visible_errors:,}/{observe.user_visible_total:,} = "
                 f"{observe.user_visible_error_rate:.2%}, burn {observe.burn.short_burn:.1f}x "
                 f"({observe.burn.assumption})"},
    ]
    if not observe.is_burning:
        history.append({"event_type": "no_page_recorded", "actor": "pipeline", "at": at,
                        "note": "user-visible SLO not burning on any tier"})
    return {
        "id": incident_id, "scenario_id": scenario_id, "reading": data.reading, "status": status,
        "severity": None, "severity_reason": None, "autonomy_level": cfg.agent.autonomy.default,
        "manual_review": False, "decision_time": at,
        "observe": observe.model_dump(mode="json"),
        "attribution": None, "impact": None, "ai": None, "injections": [], "plan": None, "actions": [],
        "verification": None,
        "budget": {"consumed": observe.budget_consumed, "consumed_pct": round(observe.budget_consumed_pct, 2),
                   "remaining_pct": round(observe.budget_remaining_pct, 2)},
        "history": history,
    }


if __name__ == "__main__":
    out = Path(__file__).resolve().parent
    for incident_id, sid in (("INC-0001", "A"), ("INC-0002", "B")):
        path = out / f"incident_{sid}.json"
        path.write_text(json.dumps(incident(incident_id, sid), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"wrote {path.relative_to(API)}")

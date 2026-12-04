"""Write api/samples/incident_<X>.json for Person B (Prompts A1 and A2).

IncidentDetail shape from SCHEMA.md §4.2 with `observe`, `attribution` and `impact` filled from the real engine;
ai, plan, actions and verification stay empty until P2 (B) and P3. Regenerate whenever the models change:

    cd api && python samples/make_samples.py

Status follows SCHEMA.md §2 up to attribution: not burning -> NO_PAGE (still attributed, with a severity);
attributed -> ATTRIBUTED; ranked or abstained -> NEEDS_REVIEW. Times use the display offset (UTC+6).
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
from app.domain.attribution import attribute  # noqa: E402
from app.domain.severity import assess_impact  # noqa: E402
from app.domain.slo import recompute  # noqa: E402

FIXTURES = API.parent / "fixtures"
SAMPLES = (("INC-0001", "A"), ("INC-0002", "B"), ("INC-0003", "E"), ("INC-0004", "F"), ("INC-0005", "G"),
           ("INC-0006", "H"))


def display_tz(offset: str) -> timezone:
    sign = -1 if offset.startswith("-") else 1
    hours, minutes = offset.lstrip("+-").split(":")
    return timezone(sign * timedelta(hours=int(hours), minutes=int(minutes)))


def incident(incident_id: str, scenario_id: str) -> dict:
    cfg = load_config()
    settings = observe_settings(cfg)
    tz = display_tz(cfg.slo.timezone.display)
    data = FixtureTelemetry(FIXTURES, cfg.slo.reading, cfg.slo.safety.bot_authors_pattern).load(scenario_id)
    observe = recompute(data, settings)
    attribution = attribute(data, observe)
    impact = assess_impact(data, observe, attribution, settings)
    at = data.decision_time.astimezone(tz).isoformat()

    if not observe.is_burning:
        status = "NO_PAGE"
    elif attribution.outcome == "attributed":
        status = "ATTRIBUTED"
    else:
        status = "NEEDS_REVIEW"

    history = [
        {"event_type": "incident_detected", "actor": "pipeline", "at": at,
         "note": f"scenario {scenario_id} replayed ({data.reading} reading)"},
        {"event_type": "indicator_computed", "actor": "pipeline", "at": at,
         "note": f"user-visible {observe.user_visible_errors:,}/{observe.user_visible_total:,} = "
                 f"{observe.user_visible_error_rate:.2%}, burn {observe.burn.short_burn:.1f}x "
                 f"({observe.burn.assumption})"},
    ]
    if attribution.outcome == "attributed":
        cause = f"{attribution.object_kind}/{attribution.object_name}"
        if attribution.fields:
            cause += " " + ", ".join(f"{f.field.rsplit('.', 1)[-1]} {f.previous_value}->{f.current_value}"
                                     for f in attribution.fields)
        if attribution.change_event:
            cause += f" ({attribution.change_event})"
        history.append({"event_type": "cause_attributed", "actor": "pipeline", "at": at,
                        "note": f"{attribution.mechanism}: {cause}"})
    else:
        history.append({"event_type": "cause_declined", "actor": "pipeline", "at": at,
                        "note": "; ".join(attribution.missing_evidence) or attribution.outcome})
    history.append({"event_type": "severity_changed", "actor": "pipeline", "at": at,
                    "note": f"{impact.severity}: {impact.severity_reason}"})
    if status == "NO_PAGE":
        history.append({"event_type": "no_page_recorded", "actor": "pipeline", "at": at,
                        "note": "user-visible SLO not burning on any tier the data covers"})

    return {
        "id": incident_id, "scenario_id": scenario_id, "reading": data.reading, "status": status,
        "severity": impact.severity, "severity_reason": impact.severity_reason,
        "autonomy_level": cfg.agent.autonomy.default, "manual_review": False, "decision_time": at,
        "observe": observe.model_dump(mode="json"),
        "attribution": attribution.model_dump(mode="json"),
        "impact": impact.model_dump(mode="json"),
        "ai": None, "injections": [], "plan": None, "actions": [], "verification": None,
        "budget": {"consumed": observe.budget_consumed, "consumed_pct": round(observe.budget_consumed_pct, 2),
                   "remaining_pct": round(observe.budget_remaining_pct, 2)},
        "history": history,
    }


if __name__ == "__main__":
    out = Path(__file__).resolve().parent
    for incident_id, sid in SAMPLES:
        path = out / f"incident_{sid}.json"
        path.write_text(json.dumps(incident(incident_id, sid), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"wrote {path.relative_to(API)}")

"""Blast radius (TECHSPEC.md §7). Pure Python. Owner: Person A.

    blast_radius(scenario_data, observe, attribution, settings) -> list[str]

The services and routes on the edge path that actually carry failing user-visible requests, with counts. A failure
confined to a subset (one pod, the canary subset, requests shed at the edge) is reported as that subset only.
Never widened to services that merely share a team, a namespace or a dependency in the other direction.
"""
from __future__ import annotations

from collections import Counter
from typing import Any, Iterable

from app.domain.attribution import normalise_service
from app.domain.models import Attribution, ObserveResult, ScenarioData
from app.domain.slo import ObserveSettings, user_visible_requests


def _flatten(path: Any) -> list[str]:
    if isinstance(path, (list, tuple)):
        return [s for p in path for s in _flatten(p)]
    return [str(path)] if path else []


def failing_routes(data: ScenarioData, settings: ObserveSettings) -> Counter:
    return Counter(r.route for r in user_visible_requests(data, settings) if r.outcome == "error")


def blast_radius(data: ScenarioData, observe: ObserveResult, attribution: Attribution,
                 settings: ObserveSettings) -> list[str]:
    mech = attribution.mechanism
    edge = _flatten(data.context.get("edge_path"))
    caller, callee = _edge_parts(attribution.failing_edge)

    if mech == "UC" and attribution.object_kind == "Pod":
        pods = data.context.get("pods", {}).get(caller or settings.service) or []
        size = f", 1 of {len(pods)} replicas" if pods else ""
        return [f"pod {attribution.object_name} ({caller or settings.service}{size}): "
                f"{observe.user_visible_errors:,} failed requests"]
    if mech == "CANARY":
        weight = _canary_weight(data)
        canary = next((e.removed for e in observe.exclusions if "is_canary" in e.explain and e.removed), 0)
        return [f"{callee or 'upstream'} canary subset{weight}: {canary:,} canary requests failing "
                f"(excluded from the user-visible SLI)"]
    if mech == "RL":
        shed = next((e.removed for e in observe.exclusions if "mesh_rejected" in e.explain and e.removed), 0)
        out = [f"{caller or settings.measured_at or 'edge'} local rate limiter: {shed:,} of {observe.raw_total:,} "
               f"requests shed ({shed / observe.raw_total:.0%})" if observe.raw_total else "edge local rate limiter"]
        return out + _route_lines(failing_routes(data, settings), observe)

    services = []
    for name in (settings.measured_at, caller, callee):
        n = normalise_service(name)
        if n and n in edge and n not in services:
            services.append(n)
    lines = [f"service {s}" for s in services]
    return lines + _route_lines(failing_routes(data, settings), observe)


def _route_lines(routes: Counter, observe: ObserveResult) -> list[str]:
    if not routes:
        return []
    return [f"route {route}: {n:,} failed user-visible requests" for route, n in routes.most_common()]


def _edge_parts(edge: str | None) -> tuple[str | None, str | None]:
    if not edge:
        return None, None
    if "->" in edge:
        a, b = [p.strip() for p in edge.split("->", 1)]
        return a, b
    return edge.strip(), None


def _canary_weight(data: ScenarioData) -> str:
    weights: Iterable = [r.get("weight_percent") for r in data.context.get("active_canary_routes", [])
                         if isinstance(r, dict) and r.get("weight_percent") is not None]
    weights = list(weights)
    return f" ({weights[0]}% of traffic)" if weights else ""

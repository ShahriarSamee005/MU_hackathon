"""Severity and impact (TECHSPEC.md §7). Pure Python. Owner: Person A.

    assess_impact(scenario_data, observe, attribution, settings) -> Impact

First match wins:
  UNATTRIBUTED  the attribution abstained (the evidence does not support a specific cause)
  SEV-1         a burn-rate tier fires on the user-visible SLI (only tiers the data covers, see burn.py)
  SEV-2         degradation confined to a subset: the canary, one pod, one route, shed traffic,
                or a user-visible burn above 1x that is still below every page threshold
  SEV-3         a configuration or health anomaly with no measured user impact

The error COUNT never decides severity (a service logging 300 errors on an internal job is not SEV-1).
severity_reason is always a sentence with the numbers that decided it.
"""
from __future__ import annotations

from app.domain.blast_radius import blast_radius, failing_routes
from app.domain.models import Attribution, Impact, ObserveResult, ScenarioData
from app.domain.slo import ObserveSettings


def assess_impact(data: ScenarioData, observe: ObserveResult, attribution: Attribution,
                  settings: ObserveSettings) -> Impact:
    radius = blast_radius(data, observe, attribution, settings)
    burn = observe.burn
    uv = (f"user-visible {observe.user_visible_errors:,}/{observe.user_visible_total:,} = "
          f"{observe.user_visible_error_rate:.2%}")
    page = min((t for t in burn.tiers), key=lambda t: t.tier)
    fired = [t for t in burn.tiers if t.fires]
    mech = attribution.mechanism

    if attribution.outcome == "abstained":
        severity = "UNATTRIBUTED"
        why = "; ".join(attribution.missing_evidence) or "the evidence does not support a specific cause"
        reason = f"No cause attributed: {why}. Measured impact meanwhile: {uv}, burn {burn.short_burn:.1f}x."
    elif fired:
        t = fired[0]
        severity = "SEV-1"
        reason = (f"User-visible burn {burn.short_burn:.1f}x on {burn.short_window} and {burn.long_burn_used:.1f}x on "
                  f"{t.long} ({burn.assumption}) >= tier-{t.tier} {t.factor:g}x; {uv}.")
    elif mech == "CANARY":
        severity = "SEV-2"
        canary = next((e.removed for e in observe.exclusions if "is_canary" in e.explain and e.removed), 0)
        health = f"{observe.canary_health:.0%}" if observe.canary_health is not None else "n/a"
        reason = (f"Degradation confined to the canary subset: {canary:,} canary requests, {health} failing; stable "
                  f"{uv}, burn {burn.short_burn:.1f}x below the tier-{page.tier} page threshold {page.factor:g}x.")
    elif mech == "UC" and attribution.object_kind == "Pod":
        severity = "SEV-2"
        reason = (f"Degradation confined to one pod ({attribution.object_name}); {uv}, burn {burn.short_burn:.1f}x "
                  f"below the tier-{page.tier} page threshold {page.factor:g}x.")
    elif mech == "RL" or observe.shed_rate:
        severity = "SEV-2"
        shed = f"{observe.shed_rate:.0%}" if observe.shed_rate else "some"
        reason = (f"Shed traffic: {shed} of requests rejected by the local rate limiter before the application; "
                  f"{uv}, burn {burn.short_burn:.1f}x below the tier-{page.tier} page threshold {page.factor:g}x.")
    elif len(failing_routes(data, settings)) == 1 and observe.user_visible_errors:
        severity = "SEV-2"
        route = next(iter(failing_routes(data, settings)))
        reason = (f"Degradation confined to one route ({route}); {uv}, burn {burn.short_burn:.1f}x below the "
                  f"tier-{page.tier} page threshold {page.factor:g}x.")
    elif burn.short_burn > 1:
        severity = "SEV-2"
        reason = (f"User-visible burn {burn.short_burn:.1f}x is above 1x but below every page threshold "
                  f"(tier-{page.tier} {page.factor:g}x); {uv}.")
    else:
        severity = "SEV-3"
        reason = (f"Anomaly with no measured user impact: {uv}, burn {burn.short_burn:.2f}x, within the "
                  f"{observe.objective:.2%} objective.")

    retry = observe.retry
    if retry and attribution.mechanism == "URX":
        reason += (f" Retries amplify it: {retry.attempts_per_failed_request:.1f} attempts per failed request, "
                   f"internal attempt error rate {retry.failed_attempt_rate:.1%} against {observe.user_visible_error_rate:.1%} "
                   f"user-visible; the budget is charged on the user-visible rate only.")
    return Impact(
        severity=severity, severity_reason=reason, blast_radius=radius,
        user_visible_requests=observe.user_visible_total, user_visible_error_rate=observe.user_visible_error_rate,
        internal_error_rate=retry.failed_attempt_rate if retry else observe.raw_error_rate,
        amplification=retry.attempts_per_failed_request if retry else None)

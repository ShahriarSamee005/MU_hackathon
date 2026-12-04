"""Mechanism table (TECHSPEC.md §6.1) as data. Pure Python. Owner: Person A.

Each mechanism says: which response flag / signal shows it, which config object and fields control it, which
direction of change can cause it, how location is checked, which metrics are evidence for it, and whether it is
a cause or an amplifier. attribution.py reads this table; it holds no mechanism knowledge of its own.

Location kinds
  callee    object_name must equal the failing edge's callee exactly (normalised identity, never similarity)
  route     a VirtualService; the fixtures carry no host binding, so it is matched by kind only (stated)
  reporter  an EnvoyFilter on the reporting workload; matched by kind only (stated)
  subset    the field must address the active canary subset exactly, e.g. subsets[canary]
  runtime   no configuration controls it (crashed pod, upstream down); the cause is a runtime object

Flag sources, in order (TECHSPEC §6.1): span attribute response_flags -> log field response_flags -> AI reading of
the log text (added in P2 by the reasoning adapter). An explicit flag beats the AI reading.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

NO_FLAG = ("", "-", None)


@dataclass(frozen=True)
class MetricMatch:
    """A metric that is evidence for a mechanism. Label values may use placeholders filled from the incident:
    {flag} {caller} {callee} {pod} {service} {subset}. A placeholder with no value skips the metric."""
    name: str
    labels: dict[str, str] = field(default_factory=dict)
    note: str = ""


@dataclass(frozen=True)
class Mechanism:
    code: str
    name: str
    object_kind: Optional[str]                  # config object that controls it; None = not configuration
    field_patterns: tuple[str, ...]             # regex on the revision's field path ({subset} is filled in)
    direction: str                              # "decrease" | "increase" | "any" | "none"
    location: str                               # callee | route | reporter | subset | runtime
    metrics: tuple[MetricMatch, ...]
    role: str = "cause"                         # "cause" | "amplifier"
    runtime_kind: Optional[str] = None          # Pod | Deployment | Service when the cause is not configuration
    explanation: str = ""

    def field_matches(self, field_path: str, subset: Optional[str] = None) -> bool:
        for pattern in self.field_patterns:
            if "{subset}" in pattern:
                if not subset:
                    continue
                pattern = pattern.replace("{subset}", re.escape(subset))
            if re.search(pattern, field_path or ""):
                return True
        return False


_UPSTREAM_READY = MetricMatch("kube_deployment_status_replicas_ready", {"deployment": "{callee}"},
                              "replicas ready on the callee: tells 'overflowing' from 'down'")

MECHANISMS: dict[str, Mechanism] = {
    "UO": Mechanism(
        "UO", "client-side connection pool overflow", "DestinationRule",
        (r"(^|\.)connectionPool\.tcp\.maxConnections$", r"(^|\.)connectionPool\.http\.http1MaxPendingRequests$",
         r"(^|\.)connectionPool\.http\.http2MaxRequests$"),
        "decrease", "callee",
        (MetricMatch("envoy_cluster_upstream_rq_pending_overflow", note="requests refused because the pending "
                     "queue was full: counts the 503s (UO)"),
         MetricMatch("envoy_cluster_upstream_cx_overflow", note="connection limit reached: the early signal, "
                     "it queues before it fails"),
         MetricMatch("envoy_cluster_upstream_rq_active_overflow", note="HTTP/2 max-requests limit reached"),
         MetricMatch("istio_requests_total", {"response_flags": "{flag}"}, "mesh-reported requests with flag UO"),
         _UPSTREAM_READY),
        explanation="the caller's sidecar refused requests because a pool limit it was told to enforce was reached"),
    "UH": Mechanism(
        "UH", "no healthy upstream (ejection or upstream down)", "DestinationRule",
        (r"(^|\.)outlierDetection\.",), "any", "callee",
        (MetricMatch("envoy_cluster_outlier_detection_ejections_active", note="hosts ejected by outlier detection"),
         _UPSTREAM_READY,
         MetricMatch("up", note="scrape target health")),
        runtime_kind="Deployment",
        explanation="the caller had no healthy upstream host: ejected by outlier detection or the upstream is down"),
    "UT": Mechanism(
        "UT", "upstream request timeout", "VirtualService", (r"(^|\.)timeout$",), "decrease", "route",
        (MetricMatch("istio_requests_total", {"response_flags": "{flag}"}, "mesh-reported timeouts (504 UT)"),),
        explanation="the route's deadline expired before the upstream answered"),
    "URX": Mechanism(
        "URX", "retries exhausted (retry amplification)", "VirtualService",
        (r"(^|\.)retries\.attempts$", r"(^|\.)retries\."), "increase", "route",
        (MetricMatch("envoy_cluster_upstream_rq_retry", note="retried attempts"),
         MetricMatch("envoy_cluster_upstream_rq_total", note="all attempts, retries included"),
         MetricMatch("envoy_cluster_upstream_rq_retry_limit_exceeded", note="requests that ran out of retries"),
         MetricMatch("envoy_cluster_upstream_rq_retry_overflow", note="retries refused by the retry budget")),
        role="amplifier",
        explanation="each failed request was retried, so every user-visible failure became several failed attempts"),
    "RL": Mechanism(
        "RL", "local rate limit (shed with 429)", "EnvoyFilter", (r"(^|\.)token_bucket\.",), "decrease", "reporter",
        (MetricMatch("envoy_http_local_rate_limited", note="requests shed by the local limiter"),
         MetricMatch("envoy_http_local_rate_limit_enforced", note="limiter enforcing"),
         MetricMatch("http_requests_errors_total", {"status": "429"}, "edge errors answered 429")),
        explanation="the edge's local rate limiter shed requests before the application saw them"),
    "UC": Mechanism(
        "UC", "upstream connection terminated (pod crash / restart)", None, (), "none", "runtime",
        (MetricMatch("kube_pod_status_ready", {"pod": "{pod}"}, "the crashing pod is not ready"),
         MetricMatch("kube_pod_container_status_restarts_total", {"pod": "{pod}"}, "container restarts"),
         MetricMatch("kube_deployment_status_replicas_ready", {"deployment": "{service}"}, "replicas ready"),
         MetricMatch("kube_deployment_spec_replicas", {"deployment": "{service}"}, "replicas wanted")),
        runtime_kind="Pod",
        explanation="connections to one replica were terminated because that pod is crash-looping"),
    "CANARY": Mechanism(
        "CANARY", "canary subset failing", "DestinationRule", (r"subsets\[{subset}\]",), "any", "subset",
        (MetricMatch("http_requests_errors_total", {"rollout": "{subset}"}, "edge errors on canary traffic"),
         MetricMatch("http_requests_total", {"rollout": "{subset}"}, "edge requests on canary traffic"),
         MetricMatch("rollout_canary_weight_percent", note="share of traffic sent to the canary")),
        explanation="the new version behind the canary subset fails; stable traffic is healthy"),
    "UPSTREAM_5XX": Mechanism(
        "UPSTREAM_5XX", "genuine upstream error (mesh exonerated)", None, (), "none", "runtime",
        (MetricMatch("istio_requests_total", {"destination_service": "{callee}"}, "requests to the upstream"),),
        runtime_kind="Service",
        explanation="the upstream itself returned 5xx with no mesh flag; mesh configuration is not the cause"),
}

# When several flags appear, the one with more failing spans wins; this order breaks ties.
PRIORITY = ("UO", "UH", "UT", "RL", "URX", "UC")


def numeric(value: Optional[str]) -> Optional[float]:
    """'20' -> 20.0, '2s' -> 2.0, '500ms' -> 0.5, 'v42' -> None."""
    if value is None:
        return None
    m = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*(ms|s|m|h)?\s*", str(value))
    if not m:
        return None
    scale = {"ms": 0.001, "s": 1, "m": 60, "h": 3600, None: 1}[m.group(2)]
    return float(m.group(1)) * scale


def direction_of(previous: Optional[str], current: Optional[str]) -> Optional[str]:
    """'decrease' | 'increase' | 'same' for numbers; 'changed' | 'same' for anything else."""
    a, b = numeric(previous), numeric(current)
    if a is not None and b is not None:
        return "decrease" if b < a else "increase" if b > a else "same"
    return "same" if (previous or "") == (current or "") else "changed"


def direction_can_cause(mechanism: Mechanism, previous: Optional[str], current: Optional[str]) -> bool:
    got = direction_of(previous, current)
    if mechanism.direction == "any":
        return got != "same"
    return got == mechanism.direction

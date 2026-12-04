"""Attribution (TECHSPEC.md §6.2-6.4). Rules only, no LLM. Pure Python. Owner: Person A.

    attribute(scenario_data, observe_result) -> Attribution

1. Flags   span attribute response_flags, then the log field for the same trace. If both exist and disagree, the
           span wins and the disagreement is recorded as evidence. (The AI reading of log text comes in P2/B.)
2. Edge    failing CLIENT spans give caller -> callee (server.address). Without them, the failing SERVER span's
           service is the reporter (an edge limiter, a crashing pod). For the failing traces, a missing or healthy
           callee SERVER span is evidence that the break is in the link, not the callee.
3. Mechanism  the dominant flag (mechanisms.MECHANISMS). No flag, but the callee itself failed: CANARY when the
           failures sit on the active canary subset, else UPSTREAM_5XX (mesh exonerated).
4. Candidates every config revision, grouped by (commit, object): one commit touching two fields is one candidate.
           Score in strict order: mechanism match, location match, direction match, then timing (closer before
           the decision time wins, tie-break only). Every loser gets a ruled-out reason.
5. Outcome  attributed: exactly one candidate passes mechanism + location + direction, with >= 1 metric, >= 1 log,
           >= 1 span and >= 1 ruled-out alternative.
           ranked: two or more pass and differ only on timing; both are shown and a human picks.
           abstained: nothing passes, or evidence is missing; missing_evidence says what.
           Runtime causes (crashed pod, upstream down) are attributed to the runtime object with no config cause.

Identity is exact after normalisation (lower case, cluster suffix and Envoy cluster prefix removed):
fx-rates-service != fx-rates-cache. No scenario letters, IDs or names are known here.
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional

from app.domain.mechanisms import MECHANISMS, NO_FLAG, PRIORITY, Mechanism, direction_can_cause, direction_of
from app.domain.models import (
    Attribution, Candidate, ConfigRevision, EvidenceRef, FieldChange, LogLine, ObserveResult, ScenarioData,
    TraceSpan,
)

NO_TIMING = -10 ** 6          # timing score for a change made after the decision time (cannot be the cause)
SYMPTOM_METRIC = "http_requests_errors_total"


def normalise_service(name: Optional[str]) -> Optional[str]:
    """'outbound|8080||ledger-service.payments.svc.cluster.local' -> 'ledger-service'. Exact identity otherwise."""
    if not name:
        return None
    n = str(name).strip().lower()
    if "||" in n:
        n = n.rsplit("||", 1)[1]
    if n.endswith(".svc.cluster.local") or n.count(".") >= 2:
        n = n.split(".", 1)[0]
    return n or None


def _flag(value: Any) -> Optional[str]:
    return None if value in NO_FLAG else str(value)


def _message_fields(log: LogLine) -> dict[str, Any]:
    text = (log.message or "").strip()
    if not text.startswith("{"):
        return {}
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


@dataclass
class _Signals:
    flag: Optional[str] = None
    mechanism: Optional[Mechanism] = None
    caller: Optional[str] = None
    callee: Optional[str] = None
    reporter: Optional[str] = None
    pod: Optional[str] = None
    subset: Optional[str] = None
    failing_spans: list[TraceSpan] = field(default_factory=list)
    notes: list[EvidenceRef] = field(default_factory=list)       # span-level evidence notes


@dataclass
class _Group:
    commit_sha: Optional[str]
    object_kind: str
    object_name: str
    revisions: list[ConfigRevision]


# ── 1-3: signals ──────────────────────────────────────────────
def _signals(data: ScenarioData, observe: ObserveResult) -> _Signals:
    sig = _Signals()
    logs_by_trace: dict[str, list[LogLine]] = defaultdict(list)
    for log in data.logs:
        if log.trace_id:
            logs_by_trace[log.trace_id].append(log)
    spans_by_trace: dict[str, list[TraceSpan]] = defaultdict(list)
    for s in data.spans:
        spans_by_trace[s.trace_id].append(s)

    errors = [s for s in data.spans if s.status_code == "ERROR"]
    # One flag per failing trace (one trace = one failing request). Explicit span flags win; a log flag only
    # fills a trace where no span carries one. A log that disagrees with a span is recorded, never followed.
    flagged: list[tuple[str, TraceSpan]] = []
    error_traces: dict[str, list[TraceSpan]] = defaultdict(list)
    for s in errors:
        error_traces[s.trace_id].append(s)
    for trace_id, spans in error_traces.items():
        log_flags = {f for f in (_flag(l.response_flags) for l in logs_by_trace.get(trace_id, [])) if f}
        explicit = [(f, s) for s in spans if (f := _flag(s.attributes.get("response_flags")))]
        if explicit:
            explicit.sort(key=lambda fs: fs[1].span_kind != "CLIENT")          # the CLIENT span speaks first
            chosen, span = explicit[0]
            if log_flags and chosen not in log_flags:
                sig.notes.append(EvidenceRef(kind="span", id=span.id, note=f"span flag {chosen} disagrees with log "
                                             f"flag {', '.join(sorted(log_flags))}; the span wins"))
            flagged.append((chosen, span))
        elif log_flags:
            span = sorted(spans, key=lambda s: s.span_kind != "CLIENT")[0]
            flagged.append((sorted(log_flags)[0], span))

    if flagged:
        counts = Counter(f for f, _ in flagged)
        best = max(counts.values())
        tied = [f for f, n in counts.items() if n == best]
        sig.flag = sorted(tied, key=lambda f: PRIORITY.index(f) if f in PRIORITY else len(PRIORITY))[0]
        sig.mechanism = MECHANISMS.get(sig.flag)
        on_flag = [s for f, s in flagged if f == sig.flag]
        clients = [s for s in on_flag if s.span_kind == "CLIENT"]
        sig.failing_spans = clients or on_flag
    else:
        # no flag: did the callee itself fail? (CLIENT error whose trace holds a failing SERVER span downstream)
        clients = [s for s in errors if s.span_kind == "CLIENT"]
        sig.failing_spans = clients or [s for s in errors if s.span_kind == "SERVER"]
        if sig.failing_spans:
            sig.subset = _canary_subset(data, observe, sig.failing_spans, spans_by_trace)
            sig.mechanism = MECHANISMS["CANARY"] if sig.subset else MECHANISMS["UPSTREAM_5XX"]
            sig.flag = None

    if sig.failing_spans:
        client = next((s for s in sig.failing_spans if s.span_kind == "CLIENT"), None)
        if client is not None:
            sig.caller = normalise_service(client.service)
            sig.callee = normalise_service(client.attributes.get("server.address")
                                           or client.attributes.get("upstream_cluster"))
            sig.reporter = sig.caller
        else:
            sig.reporter = normalise_service(sig.failing_spans[0].service)
        pods = {s.attributes.get("k8s.pod.name") for s in sig.failing_spans if s.attributes.get("k8s.pod.name")}
        sig.pod = next(iter(pods)) if len(pods) == 1 else None
        if sig.subset is None and sig.mechanism and sig.mechanism.location == "subset":
            sig.subset = _canary_subset(data, observe, sig.failing_spans, spans_by_trace)
        sig.notes += _link_evidence(sig, spans_by_trace, data.spans)
    return sig


def _canary_subset(data: ScenarioData, observe: ObserveResult, failing: list[TraceSpan],
                   spans_by_trace: dict[str, list[TraceSpan]]) -> Optional[str]:
    """The active canary subset, if the failures carry it and Observe removed canary traffic."""
    removed_canary = observe.canary_health is not None and observe.canary_health > 0
    subsets = {r.get("subset") for r in data.context.get("active_canary_routes", []) if isinstance(r, dict)}
    subsets.discard(None)
    if not removed_canary or not subsets:
        return None
    for s in failing:
        tags = {s.attributes.get("subset"), s.attributes.get("rollout")}
        for other in spans_by_trace.get(s.trace_id, []):
            tags |= {other.attributes.get("subset"), other.attributes.get("rollout")}
        hit = subsets & tags
        if hit:
            return sorted(hit)[0]
    return None


def _link_evidence(sig: _Signals, spans_by_trace: dict[str, list[TraceSpan]],
                   all_spans: list[TraceSpan]) -> list[EvidenceRef]:
    out = []
    if not sig.callee:
        return out
    for s in sig.failing_spans:
        if s.span_kind != "CLIENT":
            continue
        callee_spans = [o for o in spans_by_trace.get(s.trace_id, [])
                        if o.span_kind == "SERVER" and normalise_service(o.service) == sig.callee]
        if not callee_spans:
            out.append(EvidenceRef(kind="span", id=s.id, note=f"no {sig.callee} SERVER span in trace {s.trace_id}: "
                                   "the request never reached the callee, the break is in the link"))
        elif all(o.status_code == "OK" for o in callee_spans):
            out.append(EvidenceRef(kind="span", id=callee_spans[0].id, note=f"{sig.callee} answered OK in the "
                                   "failing trace: the break is in the link"))
        else:
            out.append(EvidenceRef(kind="span", id=callee_spans[0].id, note=f"{sig.callee} SERVER span failed too: "
                                   "the callee itself returned the error"))
    healthy = [o for o in all_spans if o.span_kind == "SERVER" and normalise_service(o.service) == sig.callee
               and o.status_code == "OK"]
    if healthy:
        out.append(EvidenceRef(kind="span", id=healthy[0].id, note=f"{sig.callee} serves other requests OK: "
                               "it is up, not down"))
    return out


# ── 4: candidates ─────────────────────────────────────────────
def _groups(revisions: list[ConfigRevision]) -> list[_Group]:
    groups: dict[tuple, _Group] = {}
    for r in revisions:
        key = (r.commit_sha, r.object_kind, normalise_service(r.object_name))
        groups.setdefault(key, _Group(r.commit_sha, r.object_kind, r.object_name, [])).revisions.append(r)
    return list(groups.values())


def _score(group: _Group, sig: _Signals, decision: datetime) -> tuple[Candidate, dict[str, Any]]:
    mech = sig.mechanism
    relevant = [r for r in group.revisions if mech and mech.object_kind == group.object_kind
                and mech.field_matches(r.field, sig.subset)]
    mech_ok = bool(relevant)
    if not mech or mech.location == "runtime" or not mech_ok:
        loc_ok = False
    elif mech.location == "callee":
        loc_ok = normalise_service(group.object_name) == sig.callee
    elif mech.location == "subset":
        loc_ok = bool(sig.subset) and all(f"subsets[{sig.subset}]" in r.field for r in relevant)
    else:                                                         # route / reporter: kind only (stated)
        loc_ok = True
    dir_ok = mech_ok and any(direction_can_cause(mech, r.previous_value, r.current_value) for r in relevant)
    committed = min(r.committed_at for r in group.revisions)
    minutes = (decision - committed).total_seconds() / 60
    timing = -round(minutes) if minutes >= 0 else NO_TIMING
    cand = Candidate(
        commit_sha=group.commit_sha, object_kind=group.object_kind, object_name=group.object_name,
        fields=[FieldChange(field=r.field, previous_value=r.previous_value, current_value=r.current_value)
                for r in group.revisions],
        mechanism_match=mech_ok, location_match=loc_ok, direction_match=dir_ok,
        minutes_before_decision=round(minutes, 1), score_tuple=[int(mech_ok), int(loc_ok), int(dir_ok), timing],
        ruled_out_reason=None)
    return cand, {"group": group, "relevant": relevant, "minutes": minutes}


def _why_not(cand: Candidate, info: dict[str, Any], sig: _Signals, winner: Optional[Candidate]) -> str:
    mech = sig.mechanism
    ident = f"{cand.object_kind}/{cand.object_name}"
    changes = ", ".join(f"{_short(f.field)} {f.previous_value}->{f.current_value}" for f in cand.fields)
    if cand.minutes_before_decision is not None and cand.minutes_before_decision < 0:
        return f"{ident} ({changes}) was committed after the decision time; it cannot have caused the failure"
    if mech is None:
        return f"{ident} ({changes}): no failure mechanism was identified to compare it with"
    if not cand.mechanism_match:
        if mech.object_kind is None:
            return f"{ident} ({changes}): mechanism {mech.code} ({mech.name}) is not controlled by configuration"
        return (f"{ident} ({changes}) does not control mechanism {mech.code} ({mech.name}), which is set by "
                f"{mech.object_kind} fields such as {', '.join(_pattern_names(mech))}")
    if not cand.location_match:
        target = sig.callee or sig.subset or "the failing edge"
        return f"{ident} targets {cand.object_name}, not {target} on the failing edge {_edge(sig)}"
    if not cand.direction_match:
        r = info["relevant"][0]
        did = direction_of(r.previous_value, r.current_value)
        return (f"{ident} {_short(r.field)} {r.previous_value}->{r.current_value} is an {did}; mechanism "
                f"{mech.code} needs a {mech.direction}, so this change cannot cause it")
    if winner is not None:
        return (f"{ident} also matches {mech.code} but was committed {cand.minutes_before_decision:.0f} min before "
                f"the decision, against {winner.minutes_before_decision:.0f} min for the attributed change")
    return f"{ident} matches but is tied with another candidate"


def _short(path: str) -> str:
    return path.rsplit(".", 1)[-1] if path else path


def _pattern_names(mech: Mechanism) -> list[str]:
    names = []
    for p in mech.field_patterns:
        core = p.replace("(^|\\.)", "").replace("\\.", ".").replace("$", "").replace("\\[", "[").replace("\\]", "]")
        names.append(core.rstrip("."))
    return names


def _edge(sig: _Signals) -> str:
    if sig.caller and sig.callee:
        return f"{sig.caller} -> {sig.callee}"
    return sig.reporter or "unknown"


# ── evidence ──────────────────────────────────────────────────
def _metric_evidence(data: ScenarioData, sig: _Signals) -> list[EvidenceRef]:
    if not sig.mechanism:
        return []
    values = {"flag": sig.flag, "caller": sig.caller, "callee": sig.callee, "pod": sig.pod,
              "service": sig.reporter, "subset": sig.subset}
    out, seen = [], set()
    for match in sig.mechanism.metrics:
        wanted = {}
        skip = False
        for k, v in match.labels.items():
            if v.startswith("{") and v.endswith("}"):
                filled = values.get(v[1:-1])
                if not filled:
                    skip = True
                    break
                wanted[k] = filled
            else:
                wanted[k] = v
        if skip:
            continue
        for m in data.metrics:
            if m.name == match.name and m.id not in seen and all(
                    normalise_service(m.labels.get(k)) == normalise_service(v) if k in ("deployment", "destination_service")
                    else m.labels.get(k) == v for k, v in wanted.items()):
                seen.add(m.id)
                out.append(EvidenceRef(kind="metric", id=m.id, note=f"{m.name} = {m.value:g}: {match.note}".rstrip(": ")))
    # the user-facing symptom: the edge error counter (aggregate series first). Evidence that the failure exists,
    # labelled as such; mechanism-specific metrics above are the evidence for the cause.
    symptom = sorted((m for m in data.metrics if m.name == SYMPTOM_METRIC and m.id not in seen),
                     key=lambda m: len(m.labels))
    if symptom:
        m = symptom[0]
        out.append(EvidenceRef(kind="metric", id=m.id, note=f"{m.name} = {m.value:g}: edge errors, the user-facing "
                               "symptom (not by itself evidence of the cause)"))
    return out


def _log_evidence(data: ScenarioData, sig: _Signals, object_ident: Optional[str]) -> list[EvidenceRef]:
    traces = {s.trace_id for s in sig.failing_spans}
    out, seen = [], set()

    def add(log: LogLine, why: str):
        if log.id not in seen:
            seen.add(log.id)
            out.append(EvidenceRef(kind="log", id=log.id, note=why))

    for log in data.logs:
        fields = _message_fields(log)
        if log.trace_id and log.trace_id in traces:
            add(log, f"{log.service} log in failing trace {log.trace_id}"
                     + (f" (flag {log.response_flags})" if _flag(log.response_flags) else ""))
        elif sig.flag and _flag(log.response_flags) == sig.flag:
            add(log, f"{log.service} log with flag {sig.flag}")
        elif sig.pod and fields.get("pod") == sig.pod:
            add(log, f"log for pod {sig.pod}: {fields.get('reason') or fields.get('msg', '')}".rstrip(": "))
        elif object_ident and str(fields.get("resource", "")).lower() == object_ident.lower():
            add(log, f"{log.service} log about {object_ident}: {fields.get('msg', '')}".rstrip(": "))
        elif (sig.callee and normalise_service(log.service) == sig.callee
              and str(log.level).lower() in ("error", "fatal", "critical")):
            add(log, f"{sig.callee} {log.level} log: {fields.get('msg', log.message)[:120]}")
    return out


def _span_evidence(sig: _Signals) -> list[EvidenceRef]:
    out = [EvidenceRef(kind="span", id=s.id, note=f"{s.service} {s.span_kind} span failed"
                       + (f" with {sig.flag}" if sig.flag else "")
                       + (f", status {s.attributes.get('http.response.status_code')}"
                          if s.attributes.get("http.response.status_code") else ""))
           for s in sig.failing_spans]
    ids = {e.id for e in out}
    return out + [n for n in sig.notes if n.id not in ids or "break" in n.note or "disagrees" in n.note]


# ── the failing service as an alternative (Decision 2) ────────
def _service_alternative(data: ScenarioData, observe: ObserveResult, sig: _Signals,
                         winner_ident: Optional[str]) -> Optional[Candidate]:
    service = sig.reporter
    if not service or not sig.mechanism or winner_ident == f"Service/{service}":
        return None
    code = sig.mechanism.code
    if code == "UC" and sig.pod:
        pods = data.context.get("pods", {}).get(service) or []
        reason = (f"{service} is not the cause: failures are confined to pod {sig.pod}"
                  + (f", 1 of {len(pods)} replicas" if pods else ""))
    elif code == "CANARY":
        reason = (f"{service} and the stable {sig.callee or 'upstream'} are healthy: stable user-visible traffic fails "
                  f"{observe.user_visible_errors:,}/{observe.user_visible_total:,} = "
                  f"{observe.user_visible_error_rate:.2%}; only the {sig.subset} subset fails")
    elif code == "RL":
        shed = next((e.removed for e in observe.exclusions if e.removed and "mesh_rejected" in e.explain), 0)
        reason = (f"the application behind {service} is not the cause: it failed {observe.user_visible_errors:,} of "
                  f"{observe.user_visible_total:,} requests it saw; the {shed:,} shed requests never reached it")
    elif sig.callee and sig.caller:
        reason = (f"{sig.caller} reports the failures but is not the broken thing: its CLIENT calls to "
                  f"{sig.callee} fail with {sig.flag or 'an upstream error'}; restarting or scaling it would not help")
    else:
        return None
    return Candidate(commit_sha=None, object_kind="Service", object_name=service, fields=[],
                     mechanism_match=False, location_match=False, direction_match=False,
                     minutes_before_decision=None, score_tuple=[0, 0, 0, NO_TIMING], ruled_out_reason=reason)


def _runtime_winner(data: ScenarioData, sig: _Signals) -> Optional[tuple[str, str, str]]:
    """(kind, name, why) when the cause is a runtime object, not configuration."""
    mech = sig.mechanism
    if not mech or not mech.runtime_kind:
        return None
    if mech.runtime_kind == "Pod" and sig.pod:
        return "Pod", sig.pod, f"pod {sig.pod} is crash-looping; no configuration change is involved"
    if mech.runtime_kind == "Deployment" and sig.callee:
        ready = [m for m in data.metrics if m.name == "kube_deployment_status_replicas_ready"
                 and normalise_service(m.labels.get("deployment")) == sig.callee]
        if ready and all(m.value == 0 for m in ready):
            return "Deployment", sig.callee, f"{sig.callee} has 0 replicas ready: the upstream is down"
    if mech.runtime_kind == "Service" and sig.callee:
        return "Service", sig.callee, f"{sig.callee} itself returns errors; mesh configuration is exonerated"
    return None


def _remediation_note(data: ScenarioData, ident: str) -> Optional[str]:
    attempt = data.context.get("remediation_attempt")
    if isinstance(attempt, dict) and str(attempt.get("target", "")).lower() == ident.lower():
        return (f"an earlier remediation ({attempt.get('action')}) at {attempt.get('at')} applied value "
                f"{attempt.get('applied_value')!r} to {ident}: {attempt.get('note', '')}".rstrip(": "))
    return None


# ── entry point ───────────────────────────────────────────────
def attribute(data: ScenarioData, observe: ObserveResult) -> Attribution:
    sig = _signals(data, observe)
    decision = data.decision_time
    scored = [_score(g, sig, decision) for g in _groups(data.revisions)]
    scored.sort(key=lambda ci: ci[0].score_tuple, reverse=True)
    passing = [(c, i) for c, i in scored if c.mechanism_match and c.location_match and c.direction_match
               and c.score_tuple[3] != NO_TIMING]

    winner: Optional[Candidate] = None
    winner_info: Optional[dict[str, Any]] = None
    runtime = None
    outcome = "abstained"
    ranked: list[Candidate] = []
    missing: list[str] = []
    if len(passing) >= 2 and passing[0][0].score_tuple[:3] == passing[1][0].score_tuple[:3]:
        outcome = "ranked"
        ranked = [c for c, _ in passing]
    elif len(passing) == 1:
        winner, winner_info = passing[0]
        outcome = "attributed"
    else:
        runtime = _runtime_winner(data, sig)
        if runtime:
            outcome = "attributed"
        elif sig.mechanism is None:
            missing.append("no failure signal: no failing span with a response flag or a failing upstream span")
        else:
            missing.append(f"no configuration change matches mechanism {sig.mechanism.code} ({sig.mechanism.name}) "
                           f"on the failing edge {_edge(sig)}")

    winner_ident = (f"{winner.object_kind}/{winner.object_name}" if winner
                    else f"{runtime[0]}/{runtime[1]}" if runtime else None)
    ruled_out = []
    for cand, info in scored:
        if winner is not None and cand is winner:
            continue
        if outcome == "ranked" and cand in ranked:
            continue
        ruled_out.append(cand.model_copy(update={"ruled_out_reason": _why_not(cand, info, sig, winner)}))
    service_alt = _service_alternative(data, observe, sig, winner_ident)
    if service_alt is not None:
        ruled_out.append(service_alt)
    if runtime and winner_ident:
        note = _remediation_note(data, f"{sig.mechanism.object_kind}/{runtime[1]}") if sig.mechanism.object_kind else None
        if note:
            ruled_out = [c.model_copy(update={"ruled_out_reason": f"{c.ruled_out_reason}; {note}"})
                         if c.commit_sha and c.object_name.lower() == runtime[1].lower() else c for c in ruled_out]

    evidence = _metric_evidence(data, sig) + _log_evidence(data, sig, winner_ident) + _span_evidence(sig)
    if winner_info:
        role = ""
        if sig.mechanism.role == "amplifier":
            role = (f" (amplifier, not the root: it multiplies failures that {sig.callee or 'the upstream'} itself "
                    "returns; the upstream errors need their own fix)")
        evidence += [EvidenceRef(kind="revision", id=r.id, note=f"{r.object_kind}/{r.object_name} {_short(r.field)} "
                                 f"{r.previous_value}->{r.current_value} in {r.commit_sha} by {r.author}{role}")
                     for r in winner_info["group"].revisions]
    kinds = {e.kind for e in evidence}

    if outcome == "attributed":
        for kind in ("metric", "log", "span"):
            if kind not in kinds:
                missing.append(f"no {kind} evidence for {winner_ident}")
        if not ruled_out:
            missing.append("no alternative was ruled out")
        if missing:
            missing.insert(0, f"{winner_ident} is correlated with the failure but the evidence is incomplete")
            outcome, winner, runtime = "abstained", None, None

    first = winner_info["group"].revisions[0] if (winner_info and winner) else None
    return Attribution(
        outcome=outcome,
        mechanism=sig.mechanism.code if sig.mechanism else None,
        failing_edge=_edge(sig) if sig.mechanism else None,
        object_kind=winner.object_kind if winner else (runtime[0] if runtime else None),
        object_name=winner.object_name if winner else (runtime[1] if runtime else None),
        fields=list(winner.fields) if winner else [],
        change_event=winner.commit_sha if winner else None,
        author=first.author if first else None,
        author_type=first.author_type if first else None,
        change_age_minutes=round(winner_info["minutes"], 1) if (winner_info and winner) else None,
        evidence=evidence,
        ruled_out=ruled_out,
        ranked=ranked,
        missing_evidence=missing,
        wording="caused_by" if outcome == "attributed" else "correlated_with",
    )

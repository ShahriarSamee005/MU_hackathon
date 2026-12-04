"""Attribution, severity and blast radius (Prompt A2 VERIFY). Rules only, no LLM.

Expected values: PRD.md §7 and the organiser's acceptance cases. They live only in tests.

    cd api && pytest -q tests/test_attribution.py
"""
from __future__ import annotations

import json
import shutil
from datetime import timedelta
from pathlib import Path

import pytest

from app.adapters.fixture_telemetry import FixtureTelemetry
from app.config import load_config, observe_settings
from app.domain.attribution import attribute
from app.domain.severity import assess_impact
from app.domain.slo import recompute

REPO = Path(__file__).resolve().parents[2]
FIXTURES = REPO / "fixtures"


@pytest.fixture(scope="module")
def cfg():
    return load_config()


@pytest.fixture(scope="module")
def settings(cfg):
    return observe_settings(cfg)


@pytest.fixture(scope="module")
def corrected(cfg):
    return FixtureTelemetry(FIXTURES, "corrected", cfg.slo.safety.bot_authors_pattern)


@pytest.fixture(scope="module")
def original(cfg):
    return FixtureTelemetry(FIXTURES, "original", cfg.slo.safety.bot_authors_pattern)


def run(data, settings):
    observe = recompute(data, settings)
    attribution = attribute(data, observe)
    return observe, attribution, assess_impact(data, observe, attribution, settings)


def fields(a):
    return [(f.field.rsplit(".", 1)[-1], f.previous_value, f.current_value) for f in a.fields]


# ---------------------------------------------------------------- A2 VERIFY
def test_a_corrected(corrected, settings):
    data = corrected.load("A")
    _, a, impact = run(data, settings)
    assert a.outcome == "attributed" and a.wording == "caused_by"
    assert (a.mechanism, a.object_kind, a.object_name) == ("UO", "DestinationRule", "ledger-service")
    assert sorted(fields(a)) == [("http1MaxPendingRequests", "1024", "10"), ("maxConnections", "200", "20")]
    assert a.change_event == "a41f9c2" and a.failing_edge == "payments-api -> ledger-service"
    assert {"metric", "log", "span", "revision"} <= {e.kind for e in a.evidence}
    older = [c for c in a.ruled_out if c.commit_sha == "7c21e0b"]
    assert older and "increase" in older[0].ruled_out_reason
    assert any(c.object_kind == "Service" and c.object_name == "payments-api" for c in a.ruled_out)
    assert any("break is in the link" in e.note for e in a.evidence)
    assert any("pending_overflow" in e.note and e.kind == "metric" for e in a.evidence)
    assert impact.severity == "SEV-1" and "142.0x" in impact.severity_reason and "14.4x" in impact.severity_reason


def test_a_original_one_field(original, settings):
    _, a, impact = run(original.load("A"), settings)
    assert a.outcome == "attributed" and fields(a) == [("maxConnections", "200", "20")]
    assert a.change_event == "a41f9c2" and impact.severity == "SEV-1"


@pytest.mark.parametrize("reading", ["corrected", "original"])
def test_b_canary_no_page_sev2(corrected, original, settings, reading):
    source = corrected if reading == "corrected" else original
    observe, a, impact = run(source.load("B"), settings)
    assert a.mechanism == "CANARY" and a.outcome == "attributed"
    assert (a.object_kind, a.object_name) == ("DestinationRule", "ledger-service-canary")
    assert not observe.is_burning                                     # no page, even at 7x in the original
    assert impact.severity == "SEV-2" and "canary" in impact.severity_reason
    assert any(c.object_kind == "Service" for c in a.ruled_out)      # the service is not the cause


def test_c_rate_limit_sev2(corrected, settings):
    observe, a, impact = run(corrected.load("C"), settings)
    assert (a.mechanism, a.object_kind, a.object_name) == ("RL", "EnvoyFilter", "gateway-local-ratelimit")
    assert fields(a) == [("tokens_per_fill", "150", "70")]
    assert not observe.is_burning and impact.severity == "SEV-2" and "30%" in impact.severity_reason


def test_d_retries_named_as_amplifier_sev1(corrected, settings):
    _, a, impact = run(corrected.load("D"), settings)
    assert (a.mechanism, a.object_kind, a.object_name) == ("URX", "VirtualService", "payments-to-ledger")
    assert fields(a) == [("attempts", "0", "2")]
    assert any("amplifier" in e.note for e in a.evidence if e.kind == "revision")
    assert impact.severity == "SEV-1" and impact.amplification == pytest.approx(3.0)
    assert impact.internal_error_rate == pytest.approx(3600 / 32400)
    assert impact.user_visible_error_rate == pytest.approx(0.04)


def test_e_pod_named_no_config_cause_sev2(corrected, settings):
    _, a, impact = run(corrected.load("E"), settings)
    assert a.outcome == "attributed" and (a.mechanism, a.object_kind) == ("UC", "Pod")
    assert a.object_name == "payments-api-7d9f8c6b5-x4k2p"
    assert a.fields == [] and a.change_event is None
    svc = [c for c in a.ruled_out if c.object_kind == "Service"]
    assert svc and "1 of 6" in svc[0].ruled_out_reason
    assert impact.severity == "SEV-2"
    assert len(impact.blast_radius) == 1 and a.object_name in impact.blast_radius[0]


def test_h_upstream_down(corrected, settings):
    _, a, impact = run(corrected.load("H"), settings)
    assert a.mechanism == "UH" and a.outcome == "attributed"
    assert (a.object_kind, a.object_name) == ("Deployment", "ledger-service")
    assert any(e.kind == "metric" and "= 0" in e.note and "replicas" in e.note for e in a.evidence)
    rev = [c for c in a.ruled_out if c.commit_sha == "b7a6c90"]
    assert rev and "remediation" in rev[0].ruled_out_reason
    assert impact.severity == "SEV-1"


def test_f_and_g_attribute_for_the_safety_chain(corrected, settings):
    _, f, fi = run(corrected.load("F"), settings)
    assert (f.change_event, f.author_type, f.change_age_minutes) == ("f3e8d21", "human", 22.0)
    _, g, gi = run(corrected.load("G"), settings)
    assert (g.change_event, g.change_age_minutes) == ("a41f9c2", 34.0)
    assert fi.severity == gi.severity == "SEV-1"


# ---------------------------------------------------------------- invariants for every scenario
def _ids(data):
    return {"metric": {m.id for m in data.metrics}, "log": {l.id for l in data.logs},
            "span": {s.id for s in data.spans}, "revision": {r.id for r in data.revisions},
            "change_event": {e.id for e in data.change_events}}


@pytest.mark.parametrize("sid", list("ABCDEFGH"))
def test_invariants(corrected, original, settings, sid):
    for source in (corrected, original):
        data = source.load(sid)
        _, a, impact = run(data, settings)
        ids = _ids(data)
        assert all(e.id in ids[e.kind] for e in a.evidence), [e for e in a.evidence if e.id not in ids[e.kind]]
        assert all(c.ruled_out_reason for c in a.ruled_out)
        if a.outcome == "attributed":
            assert {"metric", "log", "span"} <= {e.kind for e in a.evidence} and a.ruled_out
            assert a.wording == "caused_by" and not a.missing_evidence
        assert impact.severity_reason and any(ch.isdigit() for ch in impact.severity_reason)


# ---------------------------------------------------------------- no hard-coding: renamed IDs
RENAMES = {"MET-A": "MET-Q", "LOG-A": "LOG-Q", "SPN-A": "SPN-Q", "CFG-014": "CFG-914", "CFG-009": "CFG-909",
           "a41f9c2": "9e8d7c6", "7c21e0b": "1f2e3d4", "tr-a0": "tr-zz", '"a1-': '"z1-', '"a3-': '"z3-'}


def test_renamed_copy_of_a_gives_the_same_attribution(tmp_path, settings):
    text = (FIXTURES / "corrected" / "scenario-A.compact.json").read_text(encoding="utf-8")
    for old, new in RENAMES.items():
        assert old in text, old
        text = text.replace(old, new)
    (tmp_path / "scenario-A.compact.json").write_text(text, encoding="utf-8")
    data = FixtureTelemetry(tmp_path, "original").load("A")
    _, a, impact = run(data, settings)
    assert (a.object_kind, a.object_name, a.mechanism) == ("DestinationRule", "ledger-service", "UO")
    assert sorted(fields(a)) == [("http1MaxPendingRequests", "1024", "10"), ("maxConnections", "200", "20")]
    assert a.change_event == "9e8d7c6"
    assert any(c.commit_sha == "1f2e3d4" for c in a.ruled_out)
    ids = _ids(data)
    assert all(e.id in ids[e.kind] for e in a.evidence)
    assert not any(e.id.startswith(("MET-A", "LOG-A", "SPN-A")) for e in a.evidence)
    assert impact.severity == "SEV-1"


# ---------------------------------------------------------------- outcomes: ranked, abstained
def test_two_matching_changes_are_ranked_for_a_human(corrected, settings):
    data = corrected.load("A")
    winners = [r for r in data.revisions if r.commit_sha == "a41f9c2"]
    twin = [r.model_copy(update={"id": r.id + "-twin", "commit_sha": "0000abc",
                                 "committed_at": r.committed_at - timedelta(minutes=30)}) for r in winners]
    _, a, impact = run(data.model_copy(update={"revisions": data.revisions + twin}), settings)
    assert a.outcome == "ranked" and a.wording == "correlated_with"
    assert [c.commit_sha for c in a.ranked] == ["a41f9c2", "0000abc"]          # closer in time first
    assert a.object_name is None and impact.severity == "SEV-1"


def test_no_matching_change_abstains(corrected, settings):
    data = corrected.load("A")
    _, a, impact = run(data.model_copy(update={"revisions": [r for r in data.revisions
                                                             if r.commit_sha != "a41f9c2"]}), settings)
    assert a.outcome == "abstained" and a.object_name is None and a.missing_evidence
    assert impact.severity == "UNATTRIBUTED"


def test_similar_name_is_not_the_same_object(corrected, settings):
    """fx-rates-service != fx-rates-cache: a change on a near-identical name is never matched by similarity."""
    data = corrected.load("A")
    near = [r.model_copy(update={"object_name": "ledger-service-cache"}) if r.commit_sha == "a41f9c2" else r
            for r in data.revisions]
    _, a, _ = run(data.model_copy(update={"revisions": near}), settings)
    assert a.outcome == "abstained"
    assert any("not ledger-service" in c.ruled_out_reason for c in a.ruled_out if c.commit_sha == "a41f9c2")


def test_span_flag_beats_a_disagreeing_log(corrected, settings):
    data = corrected.load("A")
    logs = [l.model_copy(update={"response_flags": "UH"}) if l.trace_id == "tr-a01" else l for l in data.logs]
    _, a, _ = run(data.model_copy(update={"logs": logs}), settings)
    assert a.mechanism == "UO"
    assert any("disagrees" in e.note for e in a.evidence)


def test_change_after_decision_time_cannot_be_the_cause(corrected, settings):
    data = corrected.load("A")
    late = [r.model_copy(update={"committed_at": data.decision_time + timedelta(minutes=5)})
            if r.commit_sha == "a41f9c2" else r for r in data.revisions]
    _, a, _ = run(data.model_copy(update={"revisions": late}), settings)
    assert a.outcome == "abstained"
    assert any("after the decision time" in c.ruled_out_reason for c in a.ruled_out)


# ---------------------------------------------------------------- reseed: same decisions on new data
@pytest.fixture(scope="module")
def reseeded(tmp_path_factory):
    import os
    import subprocess
    import sys
    gen = next((Path(c) for c in (REPO / "tools" / "make_fixtures.py", os.environ.get("SARDAR_MAKE_FIXTURES"))
                if c and Path(c).is_file()), None)
    if gen is None:
        pytest.skip("tools/make_fixtures.py missing")
    out = tmp_path_factory.mktemp("fixtures-seed-999")
    subprocess.run([sys.executable, str(gen), "--seed", "999", "--out", str(out)], check=True,
                   capture_output=True, timeout=600)
    return out


def test_reseeded_fixtures_give_the_same_decisions(reseeded, corrected, settings):
    new = FixtureTelemetry(reseeded, "corrected")
    for sid in "ABCDEFGH":
        _, a0, i0 = run(corrected.load(sid), settings)
        _, a1, i1 = run(new.load(sid), settings)
        assert (a1.outcome, a1.mechanism, a1.object_kind, a1.object_name, fields(a1), i1.severity) == \
               (a0.outcome, a0.mechanism, a0.object_kind, a0.object_name, fields(a0), i0.severity), sid

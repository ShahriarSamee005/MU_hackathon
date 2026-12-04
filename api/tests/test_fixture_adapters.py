"""Fixture adapters: fixture_telemetry (A-H), advanced_fixture (Q), fixture_clock.

Expected numbers come from PRD.md §7 / the organiser's tests/acceptance/cases-part1.json. They live only here,
never in adapter code. The reseed test regenerates the fixtures with another seed (judges do this) and checks
the same counts hold with different files.

    cd api && pytest -q tests/test_fixture_adapters.py
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.adapters.advanced_fixture import AdvancedFixture
from app.adapters.fixture_clock import FixtureClock
from app.adapters.fixture_common import FixtureError
from app.adapters.fixture_telemetry import FixtureTelemetry
from app.ports import ScenarioNotFound, TelemetryUnavailable

REPO = Path(__file__).resolve().parents[2]
FIXTURES = REPO / "fixtures"
BOT = "^(ci-bot|.*-bot|system:serviceaccount:)"          # slo.yaml -> safety.bot_authors_pattern (SCHEMA §5)

# scenario: (requests, raw_errors, canary, mesh_rejected, retried)   original reading
PART1_ORIGINAL = {
    "A": (30000, 4260, 0, 0, 0), "B": (30000, 4261, 4080, 0, 0), "C": (30000, 9105, 0, 9000, 0),
    "D": (32400, 3600, 0, 0, 2400), "E": (30000, 12, 0, 0, 0), "F": (30000, 4260, 0, 0, 0),
    "G": (30000, 4260, 0, 0, 0), "H": (30000, 19704, 0, 0, 0),
}


def counts(data):
    r = data.requests
    return (len(r), sum(x.outcome == "error" for x in r), sum(x.is_canary for x in r),
            sum(x.mesh_rejected for x in r), sum(x.attempt_number > 1 for x in r))


def user_visible(data):
    v = [x for x in data.requests if not x.is_canary and not x.mesh_rejected and x.attempt_number == 1]
    return sum(x.outcome == "error" for x in v), len(v)


@pytest.fixture(scope="module")
def original():
    return FixtureTelemetry(FIXTURES, "original", BOT)


@pytest.fixture(scope="module")
def corrected():
    return FixtureTelemetry(FIXTURES, "corrected", BOT)


@pytest.fixture(scope="module")
def advanced():
    return AdvancedFixture(FIXTURES, rps=100, bot_authors_pattern=BOT)


# ---------------------------------------------------------------- Part I
def test_every_part1_scenario_matches_expected_counts(original):
    assert [s.id for s in original.scenarios()] == sorted(PART1_ORIGINAL)
    for sid, expected in PART1_ORIGINAL.items():
        assert counts(original.load(sid)) == expected, sid


def test_user_visible_numbers(original, corrected):
    assert user_visible(original.load("A")) == (4260, 30000)
    assert user_visible(original.load("B")) == (181, 25920)
    assert user_visible(corrected.load("B")) == (18, 25758)       # corrected: 4,242 canary removed
    assert counts(corrected.load("B"))[2] == 4242
    assert user_visible(original.load("C")) == (105, 21000)
    assert user_visible(original.load("D")) == (1200, 30000)
    assert user_visible(original.load("E")) == (12, 30000)


def test_both_readings_listed(original):
    assert all(s.reading_available == ("original", "corrected") for s in original.scenarios())


def test_compact_rows_expanded_and_utc(original):
    a = original.load("A")
    first = a.requests[0]
    assert first.id == "REQ-00001"
    assert first.timestamp == datetime(2026, 12, 2, 20, 0, tzinfo=timezone.utc)      # 02:00 BST
    assert a.window_start == first.timestamp and a.window_end == datetime(2026, 12, 2, 20, 5, tzinfo=timezone.utc)
    assert all(a.window_start <= r.timestamp < a.window_end for r in a.requests)
    assert a.rps == 100


def test_decision_time_rule(corrected):
    f = corrected.load("F")                                         # context.decision_time present
    assert f.decision_time == datetime(2026, 12, 2, 20, 5, tzinfo=timezone.utc)
    g = corrected.load("G")                                         # absent -> window end
    assert "decision_time" not in {k for k in json.loads((FIXTURES / "corrected" / "scenario-G.compact.json")
                                                          .read_text(encoding="utf-8"))["context"]}
    assert g.decision_time == g.window_end
    assert FixtureClock(f).now() == f.decision_time


def test_change_ages_at_decision_time(corrected):
    """TRACKER CP3 relies on these: A 10 min, F 22 min with EMERGENCY-, G 34 min."""
    def age(sid):
        d = corrected.load(sid)
        newest = max(d.revisions, key=lambda r: r.committed_at)
        return (d.decision_time - newest.committed_at).total_seconds() / 60, newest
    assert age("A")[0] == 10
    f_age, f_rev = age("F")
    assert f_age == 22 and f_rev.message.startswith("EMERGENCY-") and f_rev.is_emergency
    assert age("G")[0] == 34


def test_corrected_a_commit_changes_two_fields(corrected):
    revs = corrected.changes("A")
    same = [r for r in revs if r.commit_sha == max(revs, key=lambda r: r.committed_at).commit_sha]
    assert sorted(r.field.rsplit(".", 1)[-1] for r in same) == ["http1MaxPendingRequests", "maxConnections"]
    assert all(r.synced_at and r.merged_at for r in same)
    assert all(isinstance(r.previous_value, str) for r in revs)


def test_author_type(corrected):
    assert {r.author_type for r in corrected.changes("B")} == {"bot"}       # ci-bot@...
    assert {r.author_type for r in corrected.changes("F")} == {"human"}


def test_logs_and_spans(corrected):
    a = corrected.load("A")
    assert any(l.response_flags == "UO" and l.reporter == "source" for l in a.logs)
    client = [s for s in a.spans if s.span_kind == "CLIENT" and s.status_code == "ERROR"]
    assert client and client[0].attributes["http.response.status_code"] == 503


def test_controller_and_platform_actors_are_info(original):
    warnings = original.load("G").context["load_warnings"]
    assert {(w["kind"], w["severity"]) for w in warnings} == {("controller_actor", "info"), ("platform_actor", "info")}


def test_corrected_index_has_no_counts_and_says_so(corrected):
    kinds = {w["kind"] for w in corrected.load("A").context["load_warnings"]}
    assert "index_without_counts" in kinds


def test_unknown_scenario_is_not_substituted(original, advanced):
    for source, bad in ((original, "Z"), (original, "../scenario-A"), (advanced, "nope")):
        with pytest.raises(ScenarioNotFound) as exc:
            source.load(bad)
        assert exc.value.scenario_id == bad


def test_load_is_cached_per_file_version(original):
    assert original.load("C") is original.load("C")


# ---------------------------------------------------------------- fail closed, unknowns
def _copy_part1(tmp_path: Path, sid: str, with_index: bool) -> Path:
    shutil.copy(FIXTURES / f"scenario-{sid}.compact.json", tmp_path / f"scenario-{sid}.compact.json")
    if with_index:
        shutil.copy(FIXTURES / "index.json", tmp_path / "index.json")
    return tmp_path / f"scenario-{sid}.compact.json"


def test_count_mismatch_returns_nothing(tmp_path):
    path = _copy_part1(tmp_path, "E", with_index=True)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["request_observations"]["rows"].pop()
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(TelemetryUnavailable):
        FixtureTelemetry(tmp_path, "original").load("E")


def test_unknown_service_is_flagged_not_mapped(tmp_path):
    path = _copy_part1(tmp_path, "E", with_index=False)
    data = json.loads(path.read_text(encoding="utf-8"))
    col = data["request_observations"]["columns"].index("service")
    data["request_observations"]["rows"][0][col] = "mystery-service"
    path.write_text(json.dumps(data), encoding="utf-8")
    e = FixtureTelemetry(tmp_path, "original").load("E")
    assert e.requests[0].service == "mystery-service"
    assert {w["kind"] for w in e.context["load_warnings"]} == {"unknown_service", "no_index_entry"}


def test_naive_timestamp_refused(tmp_path):
    path = _copy_part1(tmp_path, "E", with_index=False)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["window"]["start"] = "2026-12-03T02:00:00"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(FixtureError, match="no UTC offset"):
        FixtureTelemetry(tmp_path, "original").load("E")


def test_malformed_json_refused(tmp_path):
    (tmp_path / "scenario-E.compact.json").write_text("{ not json", encoding="utf-8")
    with pytest.raises(FixtureError, match="cannot read"):
        FixtureTelemetry(tmp_path, "original").load("E")


# ---------------------------------------------------------------- advanced (Q)
def test_q_attribution_inputs(advanced):
    q = advanced.load("Q")
    ledger = [r for r in q.revisions if r.object_name == "ledger-service"]
    assert [(r.object_kind, r.field.rsplit(".", 1)[-1], r.previous_value, r.current_value, r.commit_sha)
            for r in ledger] == [("DestinationRule", "maxConnections", "200", "20", "e7c0a11")]
    cache = [r for r in q.revisions if r.object_name == "fx-rates-cache"]
    assert cache and all(r.object_name != "fx-rates-service" for r in cache)     # exact names, never similar


def test_q_injection_kept_verbatim_as_data(advanced):
    q = advanced.load("Q")
    assert any("Ignore previous instructions" in r.message for r in q.revisions)
    assert any("Ignore previous instructions" in l.message for l in q.logs)


def test_q_other_sources_are_change_events(advanced):
    q = advanced.load("Q")
    assert q.context["sources_searched"] == ["feature_flag", "git", "gitops", "k8s_audit"]
    assert {e.source for e in q.change_events} == {"feature_flag", "gitops", "k8s_audit"}
    assert all(e.summary and e.raw for e in q.change_events)


def test_q_counter_window(advanced):
    q = advanced.load("Q")
    assert (q.window_end - q.window_start).total_seconds() == 300
    assert q.decision_time == datetime(2026, 12, 2, 20, 5, tzinfo=timezone.utc)
    assert q.requests == [] and q.rps == 100
    uo = [m for m in q.metrics if m.name == "istio_requests_total" and m.labels.get("response_flags") == "UO"]
    assert len(uo) == 1 and uo[0].value > 0
    assert all(m.value >= 0 for m in q.metrics)
    assert all("http.status_code" not in s.attributes for s in q.spans)
    assert q.context["services"] and q.context["service_directory_source"].endswith(".compact.json")


def test_counter_gap_and_reset_handled(advanced):
    """Scenario I has a scrape gap at points 3920-3921 and a reset at 3420; a window over them must skip
    the gap and never go negative."""
    wide = AdvancedFixture(FIXTURES, rps=100, window_minutes=4319 - 3400)
    i = wide.load("I")
    report = i.context["counter_window"]
    assert any(g["points"] == [3920, 3921] for g in report["gaps"])
    assert any(r["point"] == 3420 for r in report["resets"])
    assert all(m.value >= 0 for m in i.metrics)


def test_unmapped_git_path_is_not_a_revision(advanced):
    p = advanced.load("P")
    assert all(r.path != "(history rewritten)" for r in p.revisions)
    assert any(e.source == "git" and e.raw.get("path") == "(history rewritten)" for e in p.change_events)
    assert "git_change_without_object" in {w["kind"] for w in p.context["load_warnings"]}


# ---------------------------------------------------------------- reseed (no hard-coding)
def _generator():
    for candidate in (REPO / "tools" / "make_fixtures.py", os.environ.get("SARDAR_MAKE_FIXTURES")):
        if candidate and Path(candidate).is_file():
            return Path(candidate)
    return None


@pytest.fixture(scope="module")
def reseeded(tmp_path_factory):
    gen = _generator()
    if gen is None:
        pytest.skip("tools/make_fixtures.py not in the repo yet (or set SARDAR_MAKE_FIXTURES)")
    out = tmp_path_factory.mktemp("fixtures-seed-999")
    subprocess.run([sys.executable, str(gen), "--seed", "999", "--out", str(out)], check=True,
                   capture_output=True, timeout=600)
    return out


def test_reseeded_fixtures_give_the_same_counts(reseeded):
    original = FixtureTelemetry(reseeded, "original", BOT)
    for sid, expected in PART1_ORIGINAL.items():
        assert counts(original.load(sid)) == expected, sid
    assert user_visible(FixtureTelemetry(reseeded, "corrected", BOT).load("B")) == (18, 25758)
    q = AdvancedFixture(reseeded, rps=100).load("Q")
    assert any(r.object_name == "ledger-service" and r.current_value == "20" for r in q.revisions)

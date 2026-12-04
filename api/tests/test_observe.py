"""Observe engine (Prompt A1 VERIFY): SLI, exclusions, budget, burn, tiers, metric path, recompute.

Expected values: the organiser's tests/acceptance/cases-part1.json and PRD.md §7 (99.9% objective, 5-minute
window). They live only in tests.

    cd api && pytest -q tests/test_observe.py
"""
from __future__ import annotations

import dataclasses
import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.adapters.fixture_telemetry import FixtureTelemetry
from app.config import load_config, observe_settings
from app.domain.burn import window_seconds
from app.domain.slo import ExclusionConfig, recompute

REPO = Path(__file__).resolve().parents[2]
FIXTURES = REPO / "fixtures"

# scenario: (removed by rule {rule_id: n}, user-visible errors, user-visible total, burn)
EXPECTED_ORIGINAL = {
    "A": ({}, 4260, 30000, 142.0),
    "B": ({"canary-route": 4080}, 181, 25920, 7.0),
    "C": ({"mesh-local-rate-limit": 9000}, 105, 21000, 5.0),
    "D": ({"retried-attempt": 2400}, 1200, 30000, 40.0),
    "E": ({}, 12, 30000, 0.4),
}
EXPECTED_CORRECTED_B = ({"canary-route": 4242}, 18, 25758, 0.7)


@pytest.fixture(scope="module")
def cfg():
    return load_config()


@pytest.fixture(scope="module")
def settings(cfg):
    return observe_settings(cfg)


@pytest.fixture(scope="module")
def original(cfg):
    return FixtureTelemetry(FIXTURES, "original", cfg.slo.safety.bot_authors_pattern)


@pytest.fixture(scope="module")
def corrected(cfg):
    return FixtureTelemetry(FIXTURES, "corrected", cfg.slo.safety.bot_authors_pattern)


def check(result, expected):
    removed, errors, total, burn = expected
    got_removed = {e.rule_id: e.removed for e in result.exclusions if e.removed}
    assert got_removed == removed
    assert (result.user_visible_errors, result.user_visible_total) == (errors, total)
    assert result.burn.short_burn == pytest.approx(burn, abs=0.05)


# ---------------------------------------------------------------- A1 VERIFY numbers
@pytest.mark.parametrize("sid", sorted(EXPECTED_ORIGINAL))
def test_original_reading(original, settings, sid):
    check(recompute(original.load(sid), settings), EXPECTED_ORIGINAL[sid])


def test_corrected_b(corrected, settings):
    check(recompute(corrected.load("B"), settings), EXPECTED_CORRECTED_B)


def test_a_is_14_2_percent_and_tier_1_fires_sustained(original, settings):
    a = recompute(original.load("A"), settings)
    assert a.user_visible_error_rate == pytest.approx(0.142)
    assert a.burn.assumption == "sustained"
    assert a.burn.long_burn_used == pytest.approx(142.0)
    assert a.burn.tiers[0].tier == 1 and a.burn.tiers[0].fires
    assert a.is_burning


def test_a_clean_prior_long_burn_and_tier_1_not_firing(original, settings):
    a = recompute(original.load("A"), dataclasses.replace(settings, long_window_assumption="clean_prior"))
    assert a.burn.long_burn_clean_prior == pytest.approx(11.83, abs=0.01)
    assert a.burn.long_burn_used == a.burn.long_burn_clean_prior
    assert not a.burn.tiers[0].fires
    sustained = recompute(original.load("A"), settings)
    assert sustained.burn.long_burn_clean_prior == pytest.approx(11.83, abs=0.01)   # both always returned


def test_objective_change_recomputes_without_reload(original, settings):
    data = original.load("A")                       # the same object is reused: no file is read again
    at_99 = recompute(data, dataclasses.replace(settings, objective=0.99))
    assert at_99.burn.short_burn == pytest.approx(14.2)
    assert at_99.objective == 0.99
    assert not at_99.burn.tiers[0].fires            # 14.2 < 14.4
    assert at_99.budget_total == pytest.approx(30 * 86400 * 100 * 0.01)
    assert recompute(data, settings).burn.short_burn == pytest.approx(142.0)


def test_single_window_and_window_names(original, settings):
    a = recompute(original.load("A"), settings)
    assert (a.burn.short_window, a.burn.long_window) == ("5m", "1h")
    assert a.burn.single_window_burn == a.burn.short_burn
    assert [(t.long, t.short, t.factor) for t in a.burn.tiers] == [
        ("1h", "5m", 14.4), ("6h", "30m", 6.0), ("1d", "2h", 3.0), ("3d", "6h", 1.0)]


def test_e_does_not_burn(original, settings):
    e = recompute(original.load("E"), settings)
    assert not e.is_burning and not any(t.fires for t in e.burn.tiers)


# ---------------------------------------------------------------- budget
def test_budget(original, settings):
    a = recompute(original.load("A"), settings)
    assert a.budget_total == pytest.approx(259200)
    assert a.budget_consumed == 4260
    assert a.budget_consumed_pct == pytest.approx(1.64, abs=0.005)
    assert a.budget_remaining_pct == pytest.approx(98.36, abs=0.005)


# ---------------------------------------------------------------- exclusions
def test_each_rule_reports_sli_without_it(corrected, settings):
    b = recompute(corrected.load("B"), settings)
    canary = next(e for e in b.exclusions if e.rule_id == "canary-route")
    assert canary.explain == "removed 4,242 requests: canary-route (is_canary = true)"
    assert canary.sli_without_rule == pytest.approx(1 - 4260 / 30000)
    others = [e for e in b.exclusions if e.rule_id != "canary-route"]
    assert all(e.removed == 0 and e.sli_without_rule == pytest.approx(b.sli) for e in others)


def test_disabled_rule_changes_the_sli_and_says_what_it_would_remove(corrected, settings):
    rules = tuple(dataclasses.replace(e, enabled=(e.id != "canary-route")) for e in settings.exclusions)
    b = recompute(corrected.load("B"), dataclasses.replace(settings, exclusions=rules))
    canary = next(e for e in b.exclusions if e.rule_id == "canary-route")
    assert not canary.enabled and canary.removed == 0 and "4,242" in canary.explain
    assert (b.user_visible_errors, b.user_visible_total) == (4260, 30000)


def test_a_request_is_removed_by_the_first_matching_rule_only(corrected, settings):
    data = corrected.load("B")
    first = data.requests[0].model_copy(update={"is_canary": True, "mesh_rejected": True})
    small = data.model_copy(update={"requests": [first] + data.requests[1:4]})
    result = recompute(small, settings)
    removed = {e.rule_id: e.removed for e in result.exclusions}
    assert removed["canary-route"] >= 1 and removed["mesh-local-rate-limit"] == 0
    assert sum(removed.values()) + result.user_visible_total == len(small.requests)


def test_unknown_match_field_is_refused(original, settings):
    bad = settings.exclusions + (ExclusionConfig("typo", True, {"is_canry": True}),)
    with pytest.raises(ValueError, match="not a request field"):
        recompute(original.load("A"), dataclasses.replace(settings, exclusions=bad))


# ---------------------------------------------------------------- metric path and extras
@pytest.mark.parametrize("sid", list("ABCDEFGH"))
def test_metric_path_agrees_with_request_path(original, corrected, settings, sid):
    for source in (original, corrected):
        r = recompute(source.load(sid), settings)
        assert r.metric_path_error_rate == pytest.approx(r.user_visible_error_rate, abs=1e-9), sid
        assert r.path_mismatch_warning is None


def test_path_mismatch_warning(original, settings):
    data = original.load("A")
    metrics = [m.model_copy(update={"value": 0.0}) if m.name == "http_requests_errors_total" else m
               for m in data.metrics]
    r = recompute(data.model_copy(update={"metrics": metrics}), settings)
    assert r.metric_path_error_rate == 0.0 and "differ by more than 0.5" in r.path_mismatch_warning


def test_canary_health_and_shed_rate(original, settings):
    assert recompute(original.load("B"), settings).canary_health == pytest.approx(1.0)
    c = recompute(original.load("C"), settings)
    assert c.shed_rate == pytest.approx(0.30) and c.canary_health is None
    assert recompute(original.load("A"), settings).shed_rate is None


def test_retry_stats_d(original, settings):
    d = recompute(original.load("D"), settings)
    assert (d.retry.upstream_rq_total, d.retry.upstream_rq_retry) == (32400, 2400)
    assert d.retry.failed_attempt_rate == pytest.approx(3600 / 32400)
    assert d.retry.attempts_per_failed_request == pytest.approx(3.0)
    assert d.retry.load_amplification == pytest.approx(1.08)
    assert d.raw_error_rate == pytest.approx(3600 / 32400)      # internal attempts, not charged to the budget
    assert d.budget_consumed == 1200
    assert recompute(original.load("A"), settings).retry is None


def test_window_parsing():
    assert [window_seconds(w) for w in ("5m", "30m", "1h", "1d", "3d")] == [300, 1800, 3600, 86400, 259200]
    with pytest.raises(ValueError):
        window_seconds("an hour")


def test_no_requests_and_no_counters_does_not_crash(cfg, settings):
    """A source with neither request rows nor mesh request counters: nothing to measure, and it says so.
    (Advanced files with counters are measured from the counters: see test_showpieces.py.)"""
    from app.adapters.advanced_fixture import AdvancedFixture
    q = AdvancedFixture(FIXTURES, rps=cfg.slo.rps).load("Q")
    empty = q.model_copy(update={"metrics": [m for m in q.metrics if m.name != "istio_requests_total"]})
    r = recompute(empty, settings)
    assert r.user_visible_total == 0 and not r.is_burning and "no request observations" in r.path_mismatch_warning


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
        pytest.skip("tools/make_fixtures.py missing")
    out = tmp_path_factory.mktemp("fixtures-seed-999")
    subprocess.run([sys.executable, str(gen), "--seed", "999", "--out", str(out)], check=True,
                   capture_output=True, timeout=600)
    return out


def test_reseeded_fixtures_give_the_same_rates(reseeded, cfg, settings):
    original = FixtureTelemetry(reseeded, "original", cfg.slo.safety.bot_authors_pattern)
    for sid, expected in EXPECTED_ORIGINAL.items():
        check(recompute(original.load(sid), settings), expected)
    check(recompute(FixtureTelemetry(reseeded, "corrected").load("B"), settings), EXPECTED_CORRECTED_B)


# ---------------------------------------------------------------- covered tiers only (team decision, P2)
def test_only_tiers_the_data_covers_can_fire(original, settings):
    a = recompute(original.load("A"), settings)
    assert [t.fires for t in a.burn.tiers] == [True, False, False, False]    # 30m/2h/6h short windows: no data
    for sid in ("B", "C"):                                                   # 7x and 5x: below tier 1, no page
        r = recompute(original.load(sid), settings)
        assert not r.is_burning and not any(t.fires for t in r.burn.tiers), sid
    assert recompute(original.load("D"), settings).is_burning               # 40x >= 14.4x

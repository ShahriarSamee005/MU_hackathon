"""Burn rate and the multi-window ladder (TECHSPEC.md §5.3). Pure Python. Owner: Person A.

    burn = error_rate / (1 - objective)

The fixture window (5 minutes) is the only window with data. Every other window is extrapolated by the configured
long_window_assumption, and BOTH readings are always returned:

  sustained    the rate held for the whole window (Appendix C "if the rate held"). Default.
  clean_prior  there were no errors before the fixture window, with the same request mix (errata item 5):
               rate over W = user_visible_errors / (user_visible_total * W / fixture_seconds), for W > fixture.
               Scenario A: 4,260 / (30,000 * 12) / 0.001 = 11.8x at 1 h, so tier 1 does not fire.

A tier fires only if its long AND its short window are both at or above its factor. The BurnResult headline
(long_window, long_burn_*) is the first tier's long window; single_window_burn is the fixture window alone.

Covered tiers only (team decision, P2): a tier is judged only when the data covers its SHORT window
(short <= the fixture window). A tier whose short window is longer than the data (30m, 2h, 6h against a 5-minute
fixture) is not evaluated and does not fire: we never page on time we did not observe. With 5-minute fixtures
that leaves tier 1, so A, D, F, G, H page and B (7x original), C (5x) and E do not, as PRD §7 expects.
A UI shows an unevaluated tier as "not enough data": its `short` is longer than BurnResult.short_window.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.domain.models import BurnResult, TierResult

ASSUMPTIONS = ("sustained", "clean_prior")
_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400}


@dataclass(frozen=True)
class TierConfig:
    tier: int
    long: str
    short: str
    factor: float


def window_seconds(text: str) -> int:
    """'5m' -> 300, '1h' -> 3600, '3d' -> 259200."""
    m = re.fullmatch(r"\s*(\d+)\s*([smhd])\s*", str(text))
    if not m:
        raise ValueError(f"window {text!r} is not like 30s, 5m, 1h or 3d")
    return int(m.group(1)) * _UNITS[m.group(2)]


def window_label(seconds: int) -> str:
    for unit, size in (("d", 86400), ("h", 3600), ("m", 60)):
        if seconds % size == 0 and seconds >= size:
            return f"{seconds // size}{unit}"
    return f"{seconds}s"


def burn_factor(error_rate: float, objective: float) -> float:
    if not 0 < objective < 1:
        raise ValueError(f"objective must be between 0 and 1, got {objective}")
    return error_rate / (1 - objective)


def rate_over(window_s: int, *, errors: int, total: int, fixture_s: int, assumption: str) -> float:
    """Error rate over a window of window_s seconds, extrapolated from the fixture window by the assumption."""
    if assumption not in ASSUMPTIONS:
        raise ValueError(f"long_window_assumption must be one of {ASSUMPTIONS}, got {assumption!r}")
    if total <= 0:
        return 0.0
    if assumption == "sustained" or window_s <= fixture_s:
        return errors / total
    return errors / (total * window_s / fixture_s)


def is_covered(tier: TierConfig, fixture_seconds: int) -> bool:
    """True when the data spans the tier's short window, so the tier can be judged at all."""
    return window_seconds(tier.short) <= fixture_seconds


def compute_burn(*, errors: int, total: int, fixture_seconds: int, objective: float, ladder: list[TierConfig],
                 assumption: str) -> BurnResult:
    if not ladder:
        raise ValueError("burn_rate_ladder is empty")
    if fixture_seconds <= 0:
        raise ValueError("fixture window must be longer than zero seconds")

    def burn(window_s: int, how: str) -> float:
        return burn_factor(rate_over(window_s, errors=errors, total=total, fixture_s=fixture_seconds,
                                     assumption=how), objective)

    tiers = []
    for t in sorted(ladder, key=lambda t: t.tier):
        long_b, short_b = burn(window_seconds(t.long), assumption), burn(window_seconds(t.short), assumption)
        tiers.append(TierResult(tier=t.tier, factor=t.factor, long=t.long, short=t.short,
                                fires=is_covered(t, fixture_seconds) and long_b >= t.factor and short_b >= t.factor))
    headline = min(ladder, key=lambda t: t.tier)
    long_s = window_seconds(headline.long)
    short_burn = burn(fixture_seconds, assumption)
    sustained, clean = burn(long_s, "sustained"), burn(long_s, "clean_prior")
    return BurnResult(
        short_window=window_label(fixture_seconds), long_window=headline.long, short_burn=short_burn,
        long_burn_sustained=sustained, long_burn_clean_prior=clean,
        long_burn_used=sustained if assumption == "sustained" else clean, assumption=assumption,
        single_window_burn=short_burn, tiers=tiers)

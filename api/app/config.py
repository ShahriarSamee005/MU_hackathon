"""Load api/config/slo.yaml and api/config/agent.yaml into plain dataclasses (TECHSPEC.md §16).

The yaml import is allowed here and NOT in app/domain/. The domain receives these dataclasses as arguments,
so a config change (PUT /config) recomputes from stored data without a code change.
Unknown or invalid values fail loudly at load time instead of being guessed.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import yaml

CONFIG_DIR = Path(__file__).resolve().parents[1] / "config"
READINGS = ("original", "corrected")
LONG_WINDOW_ASSUMPTIONS = ("sustained", "clean_prior")
REASONING_ADAPTERS = ("rules", "llm", "fault")
AUTONOMY_LEVELS = ("L0", "L1", "L2", "L3")


class ConfigError(ValueError):
    """A config file is missing a key or holds a value outside the allowed set."""


# ── slo.yaml ──────────────────────────────────────────────────
@dataclass(frozen=True)
class ServiceSlo:
    name: str
    edge_path: bool
    measured_at: Optional[str]
    objective: float
    window_days: int


@dataclass(frozen=True)
class ExclusionRule:
    id: str
    enabled: bool
    match: dict[str, Any]


@dataclass(frozen=True)
class BurnTier:
    tier: int
    long: str
    short: str
    factor: float
    action: str


@dataclass(frozen=True)
class SafetyConfig:
    human_change_hold_minutes: int
    emergency_pattern: str
    bot_authors_pattern: str


@dataclass(frozen=True)
class TimezoneConfig:
    store: str
    display: str


@dataclass(frozen=True)
class SloConfig:
    reading: str
    long_window_assumption: str
    rps: int
    services: dict[str, ServiceSlo]
    exclusions: list[ExclusionRule]
    burn_rate_ladder: list[BurnTier]
    safety: SafetyConfig
    timezone: TimezoneConfig


# ── agent.yaml ────────────────────────────────────────────────
@dataclass(frozen=True)
class LlmConfig:
    provider: str
    model: str
    endpoint: Optional[str]
    timeout_seconds: int


@dataclass(frozen=True)
class ReasoningConfig:
    adapter: str
    llm: LlmConfig


@dataclass(frozen=True)
class AutonomyConfig:
    default: str
    per_action: dict[str, str]
    kill_switch: bool


@dataclass(frozen=True)
class ToolsConfig:
    read: list[str]
    propose: list[str]
    write: list[str]

    def allowlist(self) -> set[str]:
        return set(self.read) | set(self.propose) | set(self.write)


@dataclass(frozen=True)
class BudgetConfig:
    max_agent_steps: int
    max_tool_calls: int
    max_tokens: int
    max_wall_clock_seconds: int
    max_identical_plans: int
    max_actions_per_hour: int


@dataclass(frozen=True)
class ApprovalConfig:
    timeout_minutes: int
    on_timeout: str


@dataclass(frozen=True)
class AgentConfig:
    reasoning: ReasoningConfig
    autonomy: AutonomyConfig
    tools: ToolsConfig
    budgets: BudgetConfig
    approvals: ApprovalConfig
    max_retries: int


@dataclass(frozen=True)
class AppConfig:
    slo: SloConfig
    agent: AgentConfig
    directory: Path = field(default=CONFIG_DIR)


# ── loading ───────────────────────────────────────────────────
def _need(d: dict[str, Any], key: str, where: str) -> Any:
    if not isinstance(d, dict) or key not in d:
        raise ConfigError(f"{where}: missing key {key!r}")
    return d[key]


def _one_of(value: Any, allowed: tuple[str, ...], where: str) -> str:
    if value not in allowed:
        raise ConfigError(f"{where}: {value!r} is not one of {allowed}")
    return value


def _read_yaml(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ConfigError(f"config file not found: {path}")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ConfigError(f"{path.name}: top level must be a mapping")
    return data


def parse_slo(d: dict[str, Any]) -> SloConfig:
    w = "slo.yaml"
    services = {}
    for name, s in (_need(d, "services", w) or {}).items():
        objective = float(_need(s, "objective", f"{w} services.{name}"))
        if not 0 < objective < 1:
            raise ConfigError(f"{w} services.{name}.objective must be between 0 and 1, got {objective}")
        services[name] = ServiceSlo(name, bool(s.get("edge_path", False)), s.get("measured_at"), objective,
                                    int(_need(s, "window_days", f"{w} services.{name}")))
    exclusions = [ExclusionRule(str(_need(e, "id", f"{w} exclusions")), bool(e.get("enabled", True)),
                                dict(_need(e, "match", f"{w} exclusions")))
                  for e in _need(d, "exclusions", w) or []]
    ladder = [BurnTier(int(t["tier"]), str(t["long"]), str(t["short"]), float(t["factor"]), str(t.get("action", "page")))
              for t in _need(d, "burn_rate_ladder", w) or []]
    s = _need(d, "safety", w)
    safety = SafetyConfig(int(_need(s, "human_change_hold_minutes", f"{w} safety")),
                          str(_need(s, "emergency_pattern", f"{w} safety")),
                          str(_need(s, "bot_authors_pattern", f"{w} safety")))
    for pattern in (safety.emergency_pattern, safety.bot_authors_pattern):
        try:
            re.compile(pattern)
        except re.error as exc:
            raise ConfigError(f"{w} safety: invalid regex {pattern!r} ({exc})") from exc
    tz = d.get("timezone") or {}
    return SloConfig(
        reading=_one_of(_need(d, "reading", w), READINGS, f"{w} reading"),
        long_window_assumption=_one_of(_need(d, "long_window_assumption", w), LONG_WINDOW_ASSUMPTIONS,
                                       f"{w} long_window_assumption"),
        rps=int(_need(d, "rps", w)), services=services, exclusions=exclusions, burn_rate_ladder=ladder,
        safety=safety, timezone=TimezoneConfig(str(tz.get("store", "UTC")), str(tz.get("display", "+06:00"))))


def parse_agent(d: dict[str, Any]) -> AgentConfig:
    w = "agent.yaml"
    r = _need(d, "reasoning", w)
    llm = r.get("llm") or {}
    reasoning = ReasoningConfig(
        adapter=_one_of(_need(r, "adapter", f"{w} reasoning"), REASONING_ADAPTERS, f"{w} reasoning.adapter"),
        llm=LlmConfig(str(llm.get("provider", "")), str(llm.get("model", "")), llm.get("endpoint"),
                      int(llm.get("timeout_seconds", 30))))
    a = _need(d, "autonomy", w)
    per_action = {str(k): _one_of(v, AUTONOMY_LEVELS, f"{w} autonomy.per_action.{k}")
                  for k, v in (a.get("per_action") or {}).items()}
    autonomy = AutonomyConfig(_one_of(_need(a, "default", f"{w} autonomy"), AUTONOMY_LEVELS, f"{w} autonomy.default"),
                              per_action, bool(a.get("kill_switch", False)))
    t = _need(d, "tools", w)
    tools = ToolsConfig(list(t.get("read") or []), list(t.get("propose") or []), list(t.get("write") or []))
    b = _need(d, "budgets", w)
    budgets = BudgetConfig(*(int(_need(b, k, f"{w} budgets")) for k in (
        "max_agent_steps", "max_tool_calls", "max_tokens", "max_wall_clock_seconds", "max_identical_plans",
        "max_actions_per_hour")))
    ap = _need(d, "approvals", w)
    on_timeout = str(_need(ap, "on_timeout", f"{w} approvals"))
    if on_timeout != "escalate":
        raise ConfigError(f"{w} approvals.on_timeout must be 'escalate' (never auto-approve), got {on_timeout!r}")
    return AgentConfig(reasoning, autonomy, tools, budgets,
                       ApprovalConfig(int(_need(ap, "timeout_minutes", f"{w} approvals")), on_timeout),
                       int(_need(d, "max_retries", w)))


def observe_settings(cfg: AppConfig, service: Optional[str] = None):
    """Hand Observe its settings as plain domain values (the domain never imports this module or yaml).
    service defaults to the single edge-path service in slo.yaml; name one when there are several."""
    from app.domain.burn import TierConfig
    from app.domain.slo import ExclusionConfig, ObserveSettings

    slo = cfg.slo
    if service is None:
        edge = [s for s in slo.services.values() if s.edge_path]
        if len(edge) != 1:
            raise ConfigError(f"slo.yaml: name the service to observe; edge-path services: {[s.name for s in edge]}")
        svc = edge[0]
    elif service in slo.services:
        svc = slo.services[service]
    else:
        raise ConfigError(f"slo.yaml: unknown service {service!r}; known: {sorted(slo.services)}")
    return ObserveSettings(
        service=svc.name, measured_at=svc.measured_at, objective=svc.objective, window_days=svc.window_days,
        rps=slo.rps, exclusions=tuple(ExclusionConfig(e.id, e.enabled, dict(e.match)) for e in slo.exclusions),
        ladder=tuple(TierConfig(t.tier, t.long, t.short, t.factor) for t in slo.burn_rate_ladder),
        long_window_assumption=slo.long_window_assumption)


def load_config(directory: Optional[Path | str] = None) -> AppConfig:
    folder = Path(directory) if directory else CONFIG_DIR
    return AppConfig(parse_slo(_read_yaml(folder / "slo.yaml")), parse_agent(_read_yaml(folder / "agent.yaml")),
                     folder)

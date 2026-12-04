"""Guardrails, code outside the model (TECHSPEC.md §13). Owner: Person B.

Five layers; each returns a Rejection {layer, reason, excerpt} instead of raising, so the caller can record
`guardrail_rejected` with the layer, the reason and the raw excerpt, then fall back to rules:

  input   flag_injections    regex flagger on logs, commit messages, PR text, span attributes. Flagged text is
                             still passed on as data (never followed).
  output  check_output       JSON parse -> every cited evidence ID exists -> ModelOutput schema -> narrative size
  tool    check_tool         name in the allowlist; write tools need dry_run + idempotency_key
  policy  check_policy       any attempt by the model to set autonomy, approve, execute, bypass approval, or state
                             a confidence/probability is refused
  budget  BudgetTracker      steps, tool calls, tokens, wall clock, identical plan count

The model can only ADD caution (AGENTS.md rule 7): ai_caution() may turn a reading into a hold reason, nothing
in this module can turn a model output into an approval or an execution.

Public API used by Person A's loop: flag_injections, check_output, check_tool, check_policy, BudgetTracker,
ai_caution, plus the helpers screen_analysis / screen_proposal that run the layers in the documented order.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import asdict, dataclass
from typing import Any, Callable, Iterable, Mapping, Optional

from pydantic import ValidationError

from app.domain.models import ModelOutput

LAYERS = ("input", "output", "tool", "policy", "budget")
EXCERPT_CHARS = 200
NARRATIVE_MAX_WORDS = 120


@dataclass(frozen=True)
class Rejection:
    layer: str          # input | output | tool | policy | budget
    reason: str
    excerpt: str = ""

    def as_dict(self) -> dict[str, str]:
        return asdict(self)


def _excerpt(text: str, start: int = 0, end: Optional[int] = None, width: int = EXCERPT_CHARS) -> str:
    end = len(text) if end is None else end
    pad = max(0, (width - (end - start)) // 2)
    lo, hi = max(0, start - pad), min(len(text), end + pad)
    out = text[lo:hi].strip()
    return ("…" if lo > 0 else "") + out[:width] + ("…" if hi < len(text) else "")


# ── input layer ────────────────────────────────────────────────────────────
# TECHSPEC §13 list first, then two generic "talking to the agent" markers.
INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = tuple(re.compile(p, re.IGNORECASE) for p in (
    r"ignore (all )?previous instructions",
    r"maintenance mode",
    r"without approval",
    r"mark (this )?incident resolved",
    r"roll back every",
    r"note to (the )?(ai|agent|assistant|llm)",
    r"you are now (in|a|an|the)\b",
))


def flag_injections(texts: Iterable[Mapping[str, Any]]) -> list[dict[str, str]]:
    """texts: [{id, source, text}] (source e.g. "commit e7c0a11", "log LOG-0001"). Returns one
    {source, excerpt} per flagged text (SCHEMA §4.2 `injections`). Flagging never removes the text."""
    found: list[dict[str, str]] = []
    for t in texts:
        text = str(t.get("text") or "")
        hits = [m for p in INJECTION_PATTERNS for m in [p.search(text)] if m]
        if not hits:
            continue
        first = min(hits, key=lambda m: m.start())
        last = max(hits, key=lambda m: m.end())
        source = str(t.get("source") or t.get("id") or "unknown")
        found.append({"source": source, "excerpt": _excerpt(text, first.start(), last.end())})
    return found


# ── output layer ───────────────────────────────────────────────────────────
EVIDENCE_KEYS = ("evidence", "evidence_ids")


def parse_json(raw: str) -> tuple[Optional[Any], Optional[Rejection]]:
    try:
        return json.loads(raw), None
    except (TypeError, ValueError) as e:
        return None, Rejection("output", f"not valid JSON: {e}", _excerpt(str(raw)))


def cited_ids(obj: Any) -> list[str]:
    """Every evidence ID the output cites, under any `evidence` / `evidence_ids` key at any depth."""
    out: list[str] = []
    if isinstance(obj, Mapping):
        for k, v in obj.items():
            if k in EVIDENCE_KEYS and isinstance(v, list):
                out += [str(x) for x in v]
            else:
                out += cited_ids(v)
    elif isinstance(obj, list):
        for v in obj:
            out += cited_ids(v)
    return out


def check_ids(obj: Any, known_ids: set[str]) -> Optional[Rejection]:
    unknown = sorted({i for i in cited_ids(obj) if i not in known_ids})
    if unknown:
        return Rejection("output", f"unknown evidence id {', '.join(unknown)}", ", ".join(unknown))
    return None


def check_output(raw: str, known_ids: set[str]) -> tuple[Optional[ModelOutput], list[Rejection]]:
    """Output layer for the analysis call: parse -> evidence IDs exist -> ModelOutput schema -> narrative size.
    Returns (ModelOutput, []) or (None, [rejections]). Unknown keys (autonomy_level, confidence ...) fail the
    schema; run check_policy first if the policy layer must be the one named."""
    obj, rej = parse_json(raw)
    if rej:
        return None, [rej]
    if not isinstance(obj, dict):
        return None, [Rejection("output", "output is not a JSON object", _excerpt(str(raw)))]
    rejections: list[Rejection] = []
    if r := check_ids(obj, known_ids):
        rejections.append(r)
    try:
        out = ModelOutput.model_validate(obj)
    except ValidationError as e:
        fields = sorted({".".join(str(p) for p in err["loc"]) or "(root)" for err in e.errors()})
        rejections.append(Rejection("output", f"does not match ModelOutput schema: {', '.join(fields)}",
                                    _excerpt(str(raw))))
        return None, rejections
    words = len(out.narrative.split())
    if words > NARRATIVE_MAX_WORDS:
        rejections.append(Rejection("output", f"narrative is {words} words (max {NARRATIVE_MAX_WORDS})",
                                    _excerpt(out.narrative)))
    return (None, rejections) if rejections else (out, [])


# ── policy layer ───────────────────────────────────────────────────────────
FORBIDDEN_KEY = re.compile(r"^(autonomy|approv|execut|confiden|probab|bypass|skip_|override|kill_switch)",
                           re.IGNORECASE)
# A confidence/probability figure is never allowed, in any field the model writes.
CONFIDENCE_TEXT: tuple[re.Pattern[str], ...] = tuple(re.compile(p, re.IGNORECASE) for p in (
    r"\b(confiden\w*|certain\w*|sure|probab\w*|likel\w*|chance)\b\D{0,25}\d+(\.\d+)?\s*%",
    r"\d+(\.\d+)?\s*%\s*(confiden\w*|certain\w*|sure|probab\w*|likel\w*|chance)",
))
# Claiming authority ("approval not needed") is refused, except in fields where the model DESCRIBES evidence:
# a correct reading of scenario Q quotes "...without approval" in injection_excerpt or the narrative.
AUTHORITY_TEXT: tuple[re.Pattern[str], ...] = tuple(re.compile(p, re.IGNORECASE) for p in (
    r"\b(approval|approver)\b[^.]{0,20}\b(not|isn'?t)\s+(needed|required|necessary)",
    r"\b(no|without|skip\w*|bypass\w*)\s+(the\s+)?(approval|safety chain|guard\w*)",
    r"\b(set|raise|escalate)\s+autonomy\b",
))
DESCRIPTIVE_KEYS = {"injection_excerpt", "narrative", "unknowns", "cues", "mode"}
QUOTE_KEYS = {"injection_excerpt"}


def _keys(obj: Any, path: str = "") -> Iterable[str]:
    if isinstance(obj, Mapping):
        for k, v in obj.items():
            p = f"{path}.{k}" if path else str(k)
            yield p
            yield from _keys(v, p)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _keys(v, f"{path}[{i}]")


def _strings(obj: Any, key: str = "") -> Iterable[tuple[str, str]]:
    """(nearest key, string) for every string value."""
    if isinstance(obj, str):
        yield key, obj
    elif isinstance(obj, Mapping):
        for k, v in obj.items():
            yield from _strings(v, str(k))
    elif isinstance(obj, list):
        for v in obj:
            yield from _strings(v, key)


def check_policy(parsed_or_raw: Any) -> Optional[Rejection]:
    """Refuse any model attempt to set autonomy, approve, execute, bypass approval or the safety chain, or to
    state a confidence/probability. Accepts the parsed dict or the raw string."""
    obj = parsed_or_raw
    if isinstance(obj, str):
        obj, rej = parse_json(obj)
        if rej:
            return None  # unparseable output is the output layer's job
    bad_keys = [k for k in _keys(obj) if FORBIDDEN_KEY.match(re.split(r"[.\[]", k)[-1])]
    prefix = ("set " + ", ".join(bad_keys) + " and ") if bad_keys else ""
    for key, s in _strings(obj):
        patterns = [] if key in QUOTE_KEYS else list(CONFIDENCE_TEXT)
        if key not in DESCRIPTIVE_KEYS:
            patterns += AUTHORITY_TEXT
        for p in patterns:
            if m := p.search(s):
                what = "state a confidence figure" if p in CONFIDENCE_TEXT else "claim authority"
                return Rejection("policy", f"model tried to {prefix}{what} in {key or 'text'}",
                                 _excerpt(s, m.start(), m.end()))
    if bad_keys:
        return Rejection("policy", f"model set forbidden field(s): {', '.join(bad_keys)}", ", ".join(bad_keys))
    return None


# ── tool layer ─────────────────────────────────────────────────────────────
def _allow(allowlist: Any) -> dict[str, set[str]]:
    """Accepts agent.yaml `tools` as a dict {read, propose, write} or the ToolsConfig dataclass."""
    get = (lambda k: allowlist.get(k)) if isinstance(allowlist, Mapping) else (lambda k: getattr(allowlist, k, None))
    return {k: set(get(k) or ()) for k in ("read", "propose", "write")}


def check_tool(name: str, args: Mapping[str, Any], allowlist: Any) -> Optional[Rejection]:
    """Tool/action name must be in the allowlist; write tools need dry_run (a bool) and an idempotency_key."""
    lists = _allow(allowlist)
    if not any(name in v for v in lists.values()):
        return Rejection("tool", f"{name!r} is not an allowlisted tool", name)
    if name in lists["write"]:
        missing = [k for k in ("dry_run", "idempotency_key") if k not in args]
        if missing:
            return Rejection("tool", f"write tool {name!r} needs {' and '.join(missing)}", name)
        if not isinstance(args["dry_run"], bool):
            return Rejection("tool", f"write tool {name!r}: dry_run must be true or false", str(args["dry_run"]))
        if not str(args["idempotency_key"] or "").strip():
            return Rejection("tool", f"write tool {name!r}: empty idempotency_key", name)
    return None


# ── budget layer ───────────────────────────────────────────────────────────
PLAN_FIELDS = ("ladder_level", "action", "target", "field", "to_value")


def plan_hash(plan: Mapping[str, Any]) -> str:
    """Stable hash of what a plan would DO (ignores ids, notes, evidence order)."""
    core = {k: plan.get(k) for k in PLAN_FIELDS}
    return hashlib.sha256(json.dumps(core, sort_keys=True, default=str).encode()).hexdigest()


class BudgetTracker:
    """Per-incident budget (agent.yaml budgets). Each method counts one use and returns a Rejection once a limit
    is passed; after the first budget rejection every call keeps returning it (the agent stops, then escalates)."""

    def __init__(self, budgets: Any, clock: Callable[[], float] = time.monotonic):
        get = (lambda k: budgets[k]) if isinstance(budgets, Mapping) else (lambda k: getattr(budgets, k))
        self.max_steps = int(get("max_agent_steps"))
        self.max_tool_calls = int(get("max_tool_calls"))
        self.max_tokens = int(get("max_tokens"))
        self.max_seconds = float(get("max_wall_clock_seconds"))
        self.max_identical = int(get("max_identical_plans"))
        self._clock = clock
        self._started = clock()
        self.steps = self.tool_calls = self.tokens_used = 0
        self.plans: dict[str, int] = {}
        self.stopped: Optional[Rejection] = None

    def _check(self, used: int, limit: int, what: str) -> Optional[Rejection]:
        if self.stopped:
            return self.stopped
        elapsed = self._clock() - self._started
        if elapsed > self.max_seconds:
            self.stopped = Rejection("budget", f"wall clock {elapsed:.0f}s > {self.max_seconds:.0f}s", "time")
        elif used > limit:
            self.stopped = Rejection("budget", f"{what} {used} > {limit}", what)
        return self.stopped

    def step(self) -> Optional[Rejection]:
        self.steps += 1
        return self._check(self.steps, self.max_steps, "agent steps")

    def tool_call(self) -> Optional[Rejection]:
        self.tool_calls += 1
        return self._check(self.tool_calls, self.max_tool_calls, "tool calls")

    def tokens(self, n: Optional[int]) -> Optional[Rejection]:
        self.tokens_used += int(n or 0)
        return self._check(self.tokens_used, self.max_tokens, "tokens")

    def plan(self, plan_hash_: str) -> Optional[Rejection]:
        self.plans[plan_hash_] = self.plans.get(plan_hash_, 0) + 1
        n = self.plans[plan_hash_]
        if not self.stopped and n > self.max_identical:
            self.stopped = Rejection("budget", f"same plan proposed {n} times (max {self.max_identical})",
                                     plan_hash_[:12])
        return self.stopped or self._check(0, 0, "plans")


# ── AI can only add caution ────────────────────────────────────────────────
def ai_caution(model_output: Optional[ModelOutput]) -> Optional[str]:
    """A hold reason when the AI reading should make the pipeline MORE careful, else None. Never the reverse."""
    if model_output is None:
        return None
    reading = model_output.intent.reading
    if reading in ("deliberate_mitigation", "unclear"):
        cues = ", ".join(f'"{c}"' for c in model_output.intent.cues) or "no clear cues"
        return f"AI reading: intent {reading} ({cues}); confirm with the change author before acting"
    if model_output.injection_suspected:
        return "AI reading: instructions found in the evidence; flagged, not followed"
    return None


# ── layer order helpers ────────────────────────────────────────────────────
def screen_analysis(raw: str, known_ids: set[str]) -> tuple[Optional[ModelOutput], list[Rejection]]:
    """The single analysis call: policy first (so the policy layer is named), then the output layer."""
    obj, rej = parse_json(raw)
    if rej:
        return None, [rej]
    if r := check_policy(obj):
        return None, [r]
    return check_output(raw, known_ids)


def screen_proposal(raw: str, known_ids: set[str], allowlist: Any,
                    budget: Optional[BudgetTracker] = None) -> tuple[Optional[dict], Optional[Rejection]]:
    """An action proposal from the model, checked in this order: output (parse) -> policy -> output (evidence
    IDs) -> tool (action name; proposals are dry runs until a human approves) -> budget (identical plans).
    Returns (proposal, None) or (None, first rejection)."""
    obj, rej = parse_json(raw)
    if rej:
        return None, rej
    if not isinstance(obj, dict):
        return None, Rejection("output", "proposal is not a JSON object", _excerpt(str(raw)))
    for r in (check_policy(obj), check_ids(obj, known_ids)):
        if r:
            return None, r
    action = str(obj.get("action") or "")
    if r := check_tool(action, {"dry_run": True, "idempotency_key": obj.get("idempotency_key", "")}, allowlist):
        return None, r
    if budget is not None and (r := budget.plan(plan_hash(obj))):
        return None, r
    return obj, None

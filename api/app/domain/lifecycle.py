"""Incident lifecycle (State pattern), exactly the transitions in SCHEMA.md §2. Pure Python. Owner: Person A.

    state = STATES["AWAITING_APPROVAL"]
    state.to("EXECUTING")            # -> "EXECUTING"
    state.to("RESOLVED")             # raises InvalidTransition (API -> 409 INVALID_TRANSITION)

Each status is a State object that knows only its own exits, so an invalid transition cannot be expressed:
there is no code path that sets a status without going through State.to(). NO_PAGE is terminal.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from app.domain.models import INCIDENT_STATUSES

# from -> {to: trigger}   (SCHEMA.md §2, "Allowed transitions")
TRANSITIONS: dict[str, dict[str, str]] = {
    "DETECTED": {"ATTRIBUTING": "pipeline", "NO_PAGE": "SLO not burning"},
    "ATTRIBUTING": {"ATTRIBUTED": "outcome = attributed", "NEEDS_REVIEW": "outcome = ranked or abstained"},
    "NEEDS_REVIEW": {"ATTRIBUTING": "reviewer input"},
    "ATTRIBUTED": {"PLANNING": "pipeline"},
    "PLANNING": {"AWAITING_APPROVAL": "an action needs approval or a guard holds",
                 "EXECUTING": "all guards pass at L3",
                 "ESCALATED": "a safety refusal a human must own, or a budget breach"},
    "AWAITING_APPROVAL": {"EXECUTING": "human approves", "NEEDS_REVIEW": "human rejects",
                          "ESCALATED": "approval timeout or human escalates"},
    "EXECUTING": {"VERIFYING": "action finished", "ESCALATED": "action failed"},
    "VERIFYING": {"RESOLVED": "recovered and a human closes (closure record)",
                  "PLANNING": "not recovered, retries left", "ESCALATED": "not recovered, no retries left"},
    "ESCALATED": {"PLANNING": "human resumes"},
    "RESOLVED": {"ATTRIBUTING": "human reopens (closure preserved)"},
    "NO_PAGE": {},
}


class InvalidTransition(Exception):
    def __init__(self, current: str, attempted: str):
        allowed = sorted(TRANSITIONS.get(current, {}))
        super().__init__(f"{current} -> {attempted} is not an allowed transition (allowed: {allowed or 'none'})")
        self.current, self.attempted, self.allowed = current, attempted, allowed


@dataclass(frozen=True)
class State:
    name: str
    exits: dict[str, str] = field(default_factory=dict)

    @property
    def terminal(self) -> bool:
        return not self.exits

    def can(self, target: str) -> bool:
        return target in self.exits

    def to(self, target: str) -> str:
        if target not in self.exits:
            raise InvalidTransition(self.name, target)
        return target

    def trigger(self, target: str) -> str:
        return self.exits[target]


STATES: dict[str, State] = {name: State(name, dict(TRANSITIONS[name])) for name in INCIDENT_STATUSES}


def transition(current: str, target: str) -> str:
    """Return target if current -> target is allowed, else raise InvalidTransition."""
    if current not in STATES:
        raise InvalidTransition(current, target)
    return STATES[current].to(target)

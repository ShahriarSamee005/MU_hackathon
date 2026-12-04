"""Recovery ladder: retry_with_backoff -> refresh -> circuit_break -> fall_back -> roll_back -> quarantine ->
escalate. Each PlannedAction carries idempotency class, reversibility, blast radius, target, field,
to_value, requires_approval. Never plan 'restart the failing service' first. TECHSPEC §8.1.

Owner: Person A. Not implemented yet (scaffold, Prompt A0).
"""

"""Guardrails, code outside the model: input (injection flagger), output (JSON -> schema -> evidence IDs exist
-> no probabilities), tool (allowlist, args, dry_run + idempotency_key), policy (no autonomy/approval/bypass
from the model), budget (steps, tools, tokens, time, identical plans). Every rejection writes
guardrail_rejected. TECHSPEC §13.

Owner: Person B. Not implemented yet (scaffold, Prompt A0).
"""

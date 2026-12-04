"""Bounded agent loop with a fixed tool sequence: observe_sli -> classify_signals -> list_changes ->
propose_attribution -> reasoning.analyse -> guardrails.check_output -> propose_plan -> safety_chain -> stop
or (L3) apply_simulated_action -> verify. Budgets, kill switch (L0 before every step), approval timeout ->
escalate; never writes incident state directly. TECHSPEC §11.

Owner: Person A. Not implemented yet (scaffold, Prompt A0).
"""

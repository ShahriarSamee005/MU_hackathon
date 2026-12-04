"""Reasoning adapter for Groq: OpenAI-compatible chat completions in JSON mode; GROQ_API_KEY and GROQ_MODEL
from .env; timeout from agent.yaml; cache by sha256(canonical input) in llm_cache; on any failure record
ai_unavailable, keep the input, fall back to rules and set manual_review. TECHSPEC §12.1-12.2.

Owner: Person B. Not implemented yet (scaffold, Prompt A0).
"""

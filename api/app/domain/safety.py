"""Safety chain (Chain of Responsibility), in order: human_recency, emergency_pattern, self_heal_owner,
target_value_sanity, reversibility, blast_radius, autonomy, approval. Each guard returns pass or
refuse(guard, reason, detail); AI intent can only add a hold; a new guard never changes existing ones.
TECHSPEC §8.2.

Owner: Person A. Not implemented yet (scaffold, Prompt A0).
"""

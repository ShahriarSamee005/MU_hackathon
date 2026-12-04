"""Attribution: localise the failing edge from CLIENT error spans, build candidates from every revision
(grouped by commit), score mechanism -> location -> direction -> timing (timing only breaks ties), give
every non-winner a ruled-out reason; outcome attributed | ranked | abstained (missing_evidence). Exact
normalised identity only (fx-rates-service != fx-rates-cache). TECHSPEC §6.2-6.4.

Owner: Person A. Not implemented yet (scaffold, Prompt A0).
"""

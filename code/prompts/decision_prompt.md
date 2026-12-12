# Decision prompt template

Inputs (per case): request fields, brief facts, ranked placement metrics
(spend, settled qualifying outcomes, primary metric, secondary metric with
numerator/denominator and pending dates), resolved caps, the allocation plan,
and the citation ledger.

Task: produce a structured decision containing allocations, the unallocated
balance, decision metrics with statuses and limit verdicts, a concise
evidence-cited rationale, and, where the request asks for them, creative
recommendations and comparison findings or a proposed test.

Return strict JSON matching `code/schemas.py`. The deterministic layer
validates every field; malformed output is rejected and retried, never patched
into the CSV by hand.

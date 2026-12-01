"""Deterministic financial engines (Phase 2+).

Contract for every module in this package:
- Pure functions: no database, no network, no LLM calls.
- Decimal arithmetic only (see app.core.money); never float for money.
- Deterministic: same inputs always give the same outputs; results carry an algorithm version.
- Unit-tested against hand-checked INR examples.
The AI copilot may call these functions as tools; it must never do the arithmetic itself.
"""

# AI Coding Agent Instructions

This repository implements an enterprise-grade Investment Banking Research & Valuation AI Agent. Treat the codebase as production-style financial software, not a notebook or demo.

## Architecture Rules

- Keep modules separated by responsibility:
  - `forecasting.py` parses financial statements and builds operating forecasts.
  - `valuation.py` performs DCF and comparable-company valuation math.
  - `report.py` turns model outputs into structured equity research.
  - `agent.py` orchestrates the end-to-end AI agent workflow.
  - `core.py` provides a stable facade for external callers.
- Preserve deterministic outputs. Do not add randomness, time-dependent output, external APIs, or network calls.
- Keep the repository dependency-free unless a future owner explicitly approves a dependency.
- Prefer clear OOP and explicit calculations over clever abstractions.

## Financial Correctness Rules

- Revenue forecasts should use an explicit assumption when supplied, otherwise historical CAGR, otherwise the default 5.0%.
- EBITDA should follow stable margin logic unless a clear historical trend exists.
- Free cash flow should remain transparent: EBIT after tax, plus D&A, less capex and the change in working capital, with each rate a configurable assumption.
- DCF should discount projected free cash flows and use the Gordon Growth Model for terminal value.
- Multiples should use peer medians of positive multiples when comparables are supplied and DCF-implied multiples otherwise; comps must also be applied to the target (implied valuation / football field), not just reported.
- Equity value bridges via net debt (EV - debt + cash). Recommendations use implied upside versus current share price when supplied, and state their basis either way.
- Every new financial metric should be unit-tested with deterministic expectations.

## Output Rules

- CLI and library outputs must be structured JSON-compatible dictionaries.
- Do not print natural-language commentary from the package during normal execution.
- Keep report language institutional, concise, and grounded in model outputs.
- Avoid placeholders in sample data and sample output.

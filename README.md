# Investment Banking Research & Valuation Agent

A deterministic, dependency-free Python valuation engine that packages the
junior-analyst workflow — forecast, DCF, comparable companies, sensitivity,
scenarios, and an equity-research-style conclusion — into one auditable
pipeline with structured JSON in and out.

**Honest positioning:** there is no LLM or external API in the loop. That is
deliberate. Every number is reproducible from the inputs and assumptions,
which is what you want when a valuation has to be defended in an interview,
a hackathon judging panel, or a deal team. An LLM narrative layer can sit on
top of the JSON output later without touching the finance core.

## What it does

Given structured historical financials, the agent:

1. **Parses and validates** revenue, EBITDA, net income, and cash-flow
   series, plus debt, cash, shares outstanding, an optional current share
   price, assumptions, and comparable companies.
2. **Forecasts** five years of revenue (with an optional growth fade toward
   the terminal rate), EBITDA (stable or moderated-trend margins, capped),
   EBIT, and free cash flow.
3. **Values** the company by DCF (Gordon Growth terminal value), bridging
   enterprise value to equity value via net debt (`EV - debt + cash`) and
   computing implied upside/(downside) versus the current share price.
4. **Cross-checks with comps**: peer-median EV/EBITDA and P/E applied to the
   target's latest EBITDA and net income, a football-field per-share range
   across DCF and comps, and the DCF-vs-comps gap. Peers with non-positive
   multiples or denominators are excluded and counted.
5. **Stresses the answer**: a WACC × terminal-growth sensitivity table of
   implied per-share value, plus bear/base/bull scenarios (growth, margin,
   and discount-rate deltas).
6. **Writes the report**: thesis, drivers, risks (leverage, terminal-value
   share of EV, method disagreement), and a BUY/HOLD/SELL recommendation —
   driven by implied upside (>15% BUY, <-15% SELL) when a share price is
   supplied, otherwise by a clearly-labelled fundamentals heuristic.

## Architecture

```text
Input JSON
   |
   v
FinancialModel -> ForecastingEngine -> ValuationEngine -> ResearchReportGenerator
 (parse/validate)   (forecast/FCF)      (DCF/comps/        (thesis/risks/
                                          sensitivity/      recommendation)
                                          scenarios)
                                |
                                v
                       InvestmentBankingAgent
                                |
                                v
                       Structured JSON Output
```

```text
investment_banking_agent/
  __init__.py      public API
  __main__.py      CLI (argparse, --output, stdin support)
  core.py          stable facade for external callers
  agent.py         workflow orchestration
  forecasting.py   input parsing, assumptions, forecast & FCF build
  valuation.py     DCF, comps, sensitivity, scenarios
  report.py        structured equity-research report
tests/             unittest suite (27 tests)
data/              sample input
outputs/           sample output (generated from the sample input)
```

## Finance logic

- **Revenue**: explicit `revenue_growth_rate`, else historical CAGR capped
  at 30%, else 5%. Optional `revenue_growth_fade_rate` decays growth
  geometrically toward the terminal rate so a high starting rate does not
  run flat for five years.
- **EBITDA margin**: average historical margin, or half the observed trend
  if the margin moved at least 1pp, capped to [-20%, 50%].
- **Free cash flow** (all rates configurable):
  `FCF = EBIT x (1 - tax_rate) + D&A - capex - change in working capital`,
  where `EBIT = EBITDA - D&A`, and D&A, capex, and working capital are
  percentages of revenue (working capital on incremental revenue).
  Defaults (tax 25%, capex 10%, D&A 0%, working capital 0%) reproduce the
  original EBITDA-less-tax-and-capex proxy, so old inputs still work.
- **DCF**: forecast FCF discounted at `discount_rate`; Gordon Growth
  terminal value; equity value = EV - debt + cash; per-share value divides
  by shares outstanding (keep units consistent: EV in millions and shares
  in millions gives a per-share price in currency units).
- **Comps**: peer medians of positive EV/EBITDA and P/E only, applied to
  latest EBITDA/net income; football field spans DCF and both comps methods.
- **Sensitivity**: implied per-share value at discount rate ±1%/±2% and
  terminal growth ±0.5pp/±1pp.
- **Scenarios**: bear/base/bull default to growth ∓5pp, margin ∓2pp,
  discount rate ±1pp; override per scenario via the `scenarios` input.

## Input format

```json
{
  "company_name": "Nimbus Analytics Software",
  "sector": "AI-enabled workflow software",
  "currency": "USD",
  "units": "millions",
  "revenue": [620.0, 760.0, 930.0],
  "ebitda": [112.0, 160.0, 223.0],
  "net_income": [52.0, 82.0, 124.0],
  "cash_flow": [72.0, 105.0, 151.0],
  "debt": 420.0,
  "cash": 180.0,
  "shares_outstanding": 85.0,
  "current_share_price": 24.0,
  "assumptions": {
    "revenue_growth_rate": 0.16,
    "revenue_growth_fade_rate": 0.10,
    "discount_rate": 0.105,
    "terminal_growth_rate": 0.03,
    "tax_rate": 0.25,
    "capex_percent_of_revenue": 0.08,
    "depreciation_percent_of_revenue": 0.03,
    "working_capital_percent_of_revenue": 0.05
  },
  "comparables": [
    {"name": "CloudWorkflow Systems", "enterprise_value": 5200.0,
     "ebitda": 550.0, "market_cap": 5000.0, "net_income": 280.0}
  ]
}
```

`cash`, `current_share_price`, `comparables`, `scenarios`, and every
assumption are optional. Invalid inputs (empty company name, negative cash,
non-positive share price, out-of-range rates, malformed comparables) raise
clear `ValueError`s instead of being silently ignored.

## How to run

```bash
python -m investment_banking_agent data/sample_input.json
python -m investment_banking_agent data/sample_input.json --output out.json
cat data/sample_input.json | python -m investment_banking_agent
python -m unittest discover -v
```

Library usage:

```python
from investment_banking_agent import InvestmentBankingAgent

result = InvestmentBankingAgent().run({
    "company_name": "ExampleCo",
    "revenue": [100, 110, 121],
    "ebitda": [20, 22, 24],
    "net_income": [8, 10, 12],
    "cash_flow": [10, 12, 14],
    "debt": 50,
    "cash": 20,
    "shares_outstanding": 10,
    "current_share_price": 15.0,
    "assumptions": {},
})
print(result["valuation"]["per_share_value"],
      result["investment_research_report"]["recommendation"])
```

## Sample output (abridged)

From `data/sample_input.json` (full output in `outputs/sample_output.json`):

```json
{
  "valuation": {
    "enterprise_value": 3012.67,
    "equity_value": 2772.67,
    "per_share_value": 32.62,
    "net_debt": 240.0,
    "current_share_price": 24.0,
    "implied_upside": 0.3592,
    "terminal_value_share_of_enterprise_value": 0.7685
  },
  "comparable_valuation": {
    "football_field": {
      "per_share_low": 23.85,
      "per_share_high": 32.62,
      "per_share_midpoint": 28.24
    },
    "dcf_vs_comps_gap": 0.3074
  },
  "scenario_analysis": {
    "bear": {"per_share_value": 21.0},
    "base": {"per_share_value": 32.62},
    "bull": {"per_share_value": 50.32}
  },
  "investment_research_report": {
    "recommendation": "BUY",
    "recommendation_basis": "implied_upside"
  }
}
```

Note the report flags that terminal value is ~77% of EV and that the DCF
sits ~31% above the comps-implied average — the kind of tension a reviewer
should see rather than have hidden.

## Tech stack

- Python ≥ 3.9, standard library only (`json`, `math`, `argparse`, `typing`)
- `unittest` for verification; GitHub Actions CI on Python 3.10–3.12
- No external APIs, no network calls, deterministic outputs

## Limitations / next steps

- Single-stage DCF with end-year discounting (no mid-year convention) and
  terminal FCF taken from the final forecast year rather than a normalised
  steady state.
- D&A, capex, and working capital are revenue percentages, not schedules
  tied to PP&E, capacity, or receivable/payable days.
- No WACC build-up (CAPM, capital structure), precedent transactions, LBO,
  or sum-of-the-parts; comps use latest-year figures, not forward multiples.
- Recommendation thresholds (±15%) are a convention, not investment advice.

## Disclaimer

Built for education and portfolio purposes. Not investment advice.

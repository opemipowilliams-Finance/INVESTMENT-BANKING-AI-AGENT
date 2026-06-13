# Investment Banking Research & Valuation AI Agent

## Problem Statement

Investment banking teams repeatedly convert historical financial statements into forecasts, valuation outputs, comparable-company metrics, and research-style conclusions. This repository packages that junior analyst workflow into a deterministic Python AI agent suitable for an enterprise workflow or hackathon submission.

## Solution Description

The system receives structured company financials in JSON, parses historical revenue, EBITDA, net income, and cash flow, builds a five-year forecast, performs DCF valuation, computes EV/EBITDA and P/E multiples, and generates a structured equity research report. The agent layer orchestrates each module and returns a single formatted JSON result.

## Architecture

```text
Input JSON
   |
   v
FinancialModel -> ForecastingEngine -> ValuationEngine -> ResearchReportGenerator
   |                    |                    |                    |
   +--------------------+--------------------+--------------------+
                                |
                                v
                    InvestmentBankingAgent
                                |
                                v
                       Structured JSON Output
```

## Repository Structure

```text
investment_banking_agent/
  __init__.py
  __main__.py
  core.py
  agent.py
  forecasting.py
  valuation.py
  report.py
tests/
  test_core.py
  test_valuation.py
data/
  sample_input.json
outputs/
  sample_output.json
AGENTS.md
README.md
requirements.txt
```

## How To Run

```bash
python -m investment_banking_agent data/sample_input.json
```

Run tests:

```bash
python -m unittest discover
```

## Sample Output

```json
{
  "agent_metadata": {
    "workflow_status": "complete",
    "modules_executed": [
      "financial_statement_parsing",
      "forecasting",
      "dcf_valuation",
      "comparable_company_analysis",
      "equity_research_report_generation"
    ]
  },
  "valuation": {
    "dcf_value": 2818.51,
    "enterprise_value": 2818.51,
    "equity_value": 2398.51,
    "per_share_value": 28.22,
    "terminal_value": 3629.03
  },
  "investment_research_report": {
    "recommendation": "BUY"
  }
}
```

The exact full output is included in `outputs/sample_output.json`.

## Tech Stack

- Python
- Standard library only: `json`, `math`, `sys`, and `typing`
- `unittest` for automated verification
- No external APIs
- No third-party packages

## Finance Logic

- Revenue forecast: explicit `revenue_growth_rate` if provided, otherwise historical CAGR, otherwise 5.0%.
- EBITDA forecast: stable historical margin unless a meaningful historical trend exists; trends are moderated to avoid over-extrapolation.
- Free cash flow: EBITDA less 25.0% cash taxes on positive EBITDA and capex equal to 10.0% of revenue.
- DCF valuation: projected FCFs are discounted at the discount rate. Terminal value uses the Gordon Growth Model.
- Equity value: enterprise value less debt.
- Per-share value: equity value divided by shares outstanding.
- Multiples: peer median EV/EBITDA and P/E when comparables are supplied; otherwise DCF-implied multiples.

## Library Usage

```python
from investment_banking_agent import InvestmentBankingAgent

agent = InvestmentBankingAgent()
result = agent.run({
    "company_name": "ExampleCo",
    "revenue": [100, 110, 121],
    "ebitda": [20, 22, 24],
    "net_income": [8, 10, 12],
    "cash_flow": [10, 12, 14],
    "debt": 50,
    "shares_outstanding": 10,
    "assumptions": {}
})
```

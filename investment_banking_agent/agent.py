"""End-to-end orchestration of the valuation workflow."""

import json
from typing import Any, Dict

from .forecasting import FinancialModel, ForecastingEngine
from .report import ResearchReportGenerator
from .valuation import ValuationEngine


class InvestmentBankingAgent:
    """Deterministic research-and-valuation workflow orchestrator.

    The pipeline is intentionally rule-based and auditable rather than
    LLM-driven: parse financials, forecast, run DCF, apply comparable
    multiples, stress the result with sensitivity and bear/base/bull
    scenarios, then generate a structured research report.
    """

    agent_name = "Investment Banking Research & Valuation AI Agent"

    def run(self, input_data: Any) -> Dict[str, Any]:
        financial_model = FinancialModel(input_data)
        forecasting = ForecastingEngine(financial_model)
        forecast = forecasting.build_forecast()

        valuation_engine = ValuationEngine.from_financial_model(
            financial_model, forecast
        )
        valuation = valuation_engine.calculate_dcf()
        multiples = valuation_engine.calculate_multiples()
        comparable_valuation = valuation_engine.calculate_comparable_valuation()
        sensitivity = valuation_engine.calculate_sensitivity()

        scenario_forecasts = {}
        for name, deltas in financial_model.scenario_deltas.items():
            if name == "base":
                scenario_forecasts[name] = forecast
            else:
                scenario_forecasts[name] = forecasting.build_forecast(
                    revenue_growth_delta=deltas["revenue_growth_delta"],
                    ebitda_margin_delta=deltas["ebitda_margin_delta"],
                )
        scenarios = valuation_engine.calculate_scenarios(
            scenario_forecasts, financial_model.scenario_deltas
        )

        report = ResearchReportGenerator.from_financial_model(
            financial_model,
            forecast,
            valuation,
            multiples,
            comparable_valuation=comparable_valuation,
            sensitivity=sensitivity,
            scenarios=scenarios,
        ).generate()

        return {
            "agent_metadata": {
                "agent_name": self.agent_name,
                "workflow_status": "complete",
                "company_name": financial_model.company_name,
                "currency": financial_model.currency,
                "units": financial_model.units,
                "modules_executed": [
                    "financial_statement_parsing",
                    "forecasting",
                    "dcf_valuation",
                    "comparable_company_analysis",
                    "sensitivity_analysis",
                    "scenario_analysis",
                    "equity_research_report_generation",
                ],
            },
            "assumptions": {
                key: round(value, 6)
                for key, value in financial_model.assumptions.items()
            },
            "forecast": forecast,
            "valuation": valuation,
            "multiples": multiples,
            "comparable_valuation": comparable_valuation,
            "sensitivity_analysis": sensitivity,
            "scenario_analysis": scenarios,
            "investment_research_report": report,
        }

    def run_json(self, input_data: Any, indent: int = 2) -> str:
        return json.dumps(self.run(input_data), indent=indent)

import json
from typing import Any, Dict

from .forecasting import FinancialModel, ForecastingEngine
from .report import ResearchReportGenerator
from .valuation import ValuationEngine


class InvestmentBankingAgent:
    """Enterprise workflow orchestrator for research and valuation analysis."""

    agent_name = "Investment Banking Research & Valuation AI Agent"

    def run(self, input_data: Any) -> Dict[str, Any]:
        financial_model = FinancialModel(input_data)
        forecast = ForecastingEngine(financial_model).build_forecast()

        valuation_engine = ValuationEngine.from_financial_model(
            financial_model, forecast
        )
        valuation = valuation_engine.calculate_dcf()
        multiples = valuation_engine.calculate_multiples()

        report = ResearchReportGenerator.from_financial_model(
            financial_model, forecast, valuation, multiples
        ).generate()

        return {
            "agent_metadata": {
                "agent_name": self.agent_name,
                "workflow_status": "complete",
                "currency": financial_model.currency,
                "units": financial_model.units,
                "modules_executed": [
                    "financial_statement_parsing",
                    "forecasting",
                    "dcf_valuation",
                    "comparable_company_analysis",
                    "equity_research_report_generation",
                ],
            },
            "forecast": forecast,
            "valuation": valuation,
            "multiples": multiples,
            "investment_research_report": report,
        }

    def run_json(self, input_data: Any, indent: int = 2) -> str:
        return json.dumps(self.run(input_data), indent=indent)

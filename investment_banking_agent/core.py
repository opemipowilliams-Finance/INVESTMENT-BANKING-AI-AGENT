import json
from typing import Any, Dict

from .agent import InvestmentBankingAgent
from .forecasting import FinancialModel, ForecastingEngine
from .report import ResearchReportGenerator
from .valuation import ValuationEngine


def generate_research_and_valuation(financial_data: Any) -> Dict[str, Any]:
    return InvestmentBankingAgent().run(financial_data)


def generate_json_output(financial_data: Any, indent: int = 2) -> str:
    return json.dumps(generate_research_and_valuation(financial_data), indent=indent)

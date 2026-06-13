import math
from typing import Any, Dict, List

from .forecasting import (
    DEFAULT_REVENUE_GROWTH_RATE,
    format_money,
    format_multiple,
    format_percent,
)


class ResearchReportGenerator:
    """Create a structured equity research report from model outputs."""

    def __init__(
        self,
        company_name: str,
        historical_financials: Dict[str, Any],
        forecast: Dict[str, Any],
        valuation: Dict[str, float],
        multiples: Dict[str, float],
        assumptions: Dict[str, float],
    ) -> None:
        self.company_name = company_name.strip() if company_name else "The company"
        self.historical_financials = historical_financials
        self.forecast = forecast
        self.valuation = valuation
        self.multiples = multiples
        self.assumptions = assumptions

    @classmethod
    def from_financial_model(
        cls,
        financial_model: Any,
        forecast: Dict[str, Any],
        valuation: Dict[str, float],
        multiples: Dict[str, float],
    ) -> "ResearchReportGenerator":
        return cls(
            company_name=financial_model.company_name,
            historical_financials=financial_model.historical_financials(),
            forecast=forecast,
            valuation=valuation,
            multiples=multiples,
            assumptions=financial_model.assumptions,
        )

    def generate(self) -> Dict[str, Any]:
        recommendation = self._recommendation()
        valuation_summary = self._valuation_summary()
        return {
            "summary": self._summary(),
            "company_overview": self._company_overview(),
            "investment_thesis": self._investment_thesis(recommendation),
            "key_drivers": self._key_drivers(),
            "risks": self._risks(),
            "valuation_summary": valuation_summary,
            "valuation_conclusion": valuation_summary,
            "recommendation": recommendation,
        }

    def _forecast_bucket(self) -> Dict[str, List[float]]:
        return self.forecast["year_1_to_5"]

    def _summary(self) -> str:
        bucket = self._forecast_bucket()
        return (
            f"{self.company_name} is forecast to reach revenue of "
            f"{format_money(bucket['revenue'][-1])} and free cash flow of "
            f"{format_money(bucket['free_cash_flow'][-1])} in year five. "
            f"The DCF indicates enterprise value of "
            f"{format_money(self.valuation['enterprise_value'])} and per-share value "
            f"of {format_money(self.valuation['per_share_value'])}."
        )

    def _company_overview(self) -> str:
        sector = self.historical_financials.get("sector", "Technology")
        currency = self.historical_financials.get("currency", "USD")
        units = self.historical_financials.get("units", "millions")
        latest_revenue = self.historical_financials["revenue"][-1]
        latest_ebitda = self.historical_financials["ebitda"][-1]
        return (
            f"{self.company_name} operates in the {sector} sector and is modeled "
            f"in {currency} {units}. Latest historical revenue is "
            f"{format_money(latest_revenue)} with EBITDA of "
            f"{format_money(latest_ebitda)}."
        )

    def _investment_thesis(self, recommendation: str) -> str:
        if recommendation == "BUY":
            return (
                "The thesis is supported by above-default revenue growth, positive "
                "projected free cash flow, and leverage that remains manageable "
                "relative to EBITDA."
            )
        if recommendation == "SELL":
            return (
                "The thesis is negative because the base case does not support "
                "constructive equity value, cash generation, or leverage capacity."
            )
        return (
            "The thesis is balanced: the company has defensible cash generation, "
            "but growth, margin, leverage, or valuation sensitivity warrants a "
            "neutral stance."
        )

    def _key_drivers(self) -> List[str]:
        bucket = self._forecast_bucket()
        latest_revenue = self.historical_financials["revenue"][-1]
        return [
            (
                f"Revenue grows from {format_money(latest_revenue)} to "
                f"{format_money(bucket['revenue'][-1])} using a "
                f"{format_percent(self.assumptions['revenue_growth_rate'])} "
                "forecast growth rate."
            ),
            (
                f"Year-five EBITDA of {format_money(bucket['ebitda'][-1])} "
                "reflects stable historical margins or a moderated margin trend."
            ),
            (
                "Free cash flow applies a 25.0% tax proxy to positive EBITDA and "
                "capex equal to 10.0% of revenue."
            ),
            (
                f"DCF valuation uses a {format_percent(self.assumptions['discount_rate'])} "
                f"discount rate and {format_percent(self.assumptions['terminal_growth_rate'])} "
                "terminal growth rate."
            ),
        ]

    def _risks(self) -> List[str]:
        bucket = self._forecast_bucket()
        risks = [
            (
                "DCF output is sensitive to discount-rate, terminal-growth, and "
                "terminal-value assumptions."
            )
        ]

        latest_ebitda = self.historical_financials["ebitda"][-1]
        leverage = (
            self.historical_financials["debt"] / latest_ebitda
            if latest_ebitda > 0
            else math.inf
        )
        if leverage > 3.5:
            risks.append("Debt burden is elevated relative to latest EBITDA.")

        if bucket["free_cash_flow"][-1] <= 0:
            risks.append("Projected free cash flow remains negative in year five.")
        else:
            risks.append(
                "Execution risk remains around sustaining EBITDA margins and cash conversion."
            )

        if self.assumptions["revenue_growth_rate"] < 0:
            risks.append("Revenue contraction reduces operating leverage in the base case.")

        return risks

    def _valuation_summary(self) -> str:
        return (
            f"The DCF produces enterprise value of "
            f"{format_money(self.valuation['enterprise_value'])}, equity value of "
            f"{format_money(self.valuation['equity_value'])}, terminal value of "
            f"{format_money(self.valuation['terminal_value'])}, and per-share value "
            f"of {format_money(self.valuation['per_share_value'])}. Comparable or "
            f"implied multiples are EV/EBITDA of "
            f"{format_multiple(self.multiples['ev_ebitda'])} and P/E of "
            f"{format_multiple(self.multiples['pe_ratio'])}."
        )

    def _recommendation(self) -> str:
        bucket = self._forecast_bucket()
        first_fcf = bucket["free_cash_flow"][0]
        final_fcf = bucket["free_cash_flow"][-1]
        growth_rate = self.assumptions["revenue_growth_rate"]
        latest_ebitda = self.historical_financials["ebitda"][-1]
        leverage = (
            self.historical_financials["debt"] / latest_ebitda
            if latest_ebitda > 0
            else math.inf
        )

        if (
            self.valuation["per_share_value"] <= 0
            or final_fcf <= 0
            or leverage >= 5.0
        ):
            return "SELL"

        if (
            growth_rate >= DEFAULT_REVENUE_GROWTH_RATE
            and final_fcf > first_fcf
            and leverage <= 3.5
        ):
            return "BUY"

        return "HOLD"

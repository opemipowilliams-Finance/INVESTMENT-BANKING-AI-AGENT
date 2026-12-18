"""Structured equity-research report generation from model outputs."""

import math
from typing import Any, Dict, List, Optional, Tuple

from .forecasting import (
    DEFAULT_REVENUE_GROWTH_RATE,
    format_money,
    format_multiple,
    format_percent,
)

BUY_UPSIDE_THRESHOLD = 0.15
SELL_UPSIDE_THRESHOLD = -0.15


class ResearchReportGenerator:
    """Create a structured equity research report from model outputs.

    When a current share price is supplied, the recommendation is driven by
    implied upside/downside versus that price (>15% BUY, <-15% SELL, else
    HOLD).  Without a price it falls back to a growth/cash-flow/leverage
    heuristic, and the report states which basis was used either way.
    """

    def __init__(
        self,
        company_name: str,
        historical_financials: Dict[str, Any],
        forecast: Dict[str, Any],
        valuation: Dict[str, Any],
        multiples: Dict[str, Any],
        assumptions: Dict[str, float],
        comparable_valuation: Optional[Dict[str, Any]] = None,
        sensitivity: Optional[Dict[str, Any]] = None,
        scenarios: Optional[Dict[str, Any]] = None,
    ) -> None:
        self.company_name = company_name.strip() if company_name else "The company"
        self.historical_financials = historical_financials
        self.forecast = forecast
        self.valuation = valuation
        self.multiples = multiples
        self.assumptions = assumptions
        self.comparable_valuation = comparable_valuation or {}
        self.sensitivity = sensitivity or {}
        self.scenarios = scenarios or {}

    @classmethod
    def from_financial_model(
        cls,
        financial_model: Any,
        forecast: Dict[str, Any],
        valuation: Dict[str, Any],
        multiples: Dict[str, Any],
        comparable_valuation: Optional[Dict[str, Any]] = None,
        sensitivity: Optional[Dict[str, Any]] = None,
        scenarios: Optional[Dict[str, Any]] = None,
    ) -> "ResearchReportGenerator":
        return cls(
            company_name=financial_model.company_name,
            historical_financials=financial_model.historical_financials(),
            forecast=forecast,
            valuation=valuation,
            multiples=multiples,
            assumptions=financial_model.assumptions,
            comparable_valuation=comparable_valuation,
            sensitivity=sensitivity,
            scenarios=scenarios,
        )

    def generate(self) -> Dict[str, Any]:
        recommendation, basis = self._recommendation()
        return {
            "summary": self._summary(),
            "company_overview": self._company_overview(),
            "investment_thesis": self._investment_thesis(recommendation, basis),
            "key_drivers": self._key_drivers(),
            "risks": self._risks(),
            "valuation_summary": self._valuation_summary(),
            "valuation_conclusion": self._valuation_conclusion(recommendation),
            "recommendation": recommendation,
            "recommendation_basis": basis,
            "implied_upside": self.valuation.get("implied_upside"),
        }

    def _forecast_bucket(self) -> Dict[str, List[float]]:
        for value in self.forecast.values():
            if isinstance(value, dict) and "free_cash_flow" in value:
                return value
        return self.forecast  # type: ignore[return-value]

    def _forecast_years(self) -> int:
        return len(self._forecast_bucket()["revenue"])

    def _leverage(self) -> float:
        latest_ebitda = self.historical_financials["ebitda"][-1]
        net_debt = self.historical_financials.get(
            "net_debt", self.historical_financials["debt"]
        )
        return net_debt / latest_ebitda if latest_ebitda > 0 else math.inf

    def _summary(self) -> str:
        bucket = self._forecast_bucket()
        text = (
            f"{self.company_name} is forecast to reach revenue of "
            f"{format_money(bucket['revenue'][-1])} and free cash flow of "
            f"{format_money(bucket['free_cash_flow'][-1])} in year "
            f"{self._forecast_years()}. The DCF indicates enterprise value of "
            f"{format_money(self.valuation['enterprise_value'])} and per-share "
            f"value of {format_money(self.valuation['per_share_value'])}."
        )
        upside = self.valuation.get("implied_upside")
        price = self.valuation.get("current_share_price")
        if upside is not None and price:
            text += (
                f" Against the current share price of {format_money(price)}, "
                f"that implies {format_percent(upside)} upside/(downside)."
            )
        return text

    def _company_overview(self) -> str:
        sector = self.historical_financials.get("sector", "Unspecified")
        currency = self.historical_financials.get("currency", "USD")
        units = self.historical_financials.get("units", "millions")
        latest_revenue = self.historical_financials["revenue"][-1]
        latest_ebitda = self.historical_financials["ebitda"][-1]
        return (
            f"{self.company_name} operates in the {sector} sector and is modeled "
            f"in {currency} {units}. Latest historical revenue is "
            f"{format_money(latest_revenue)} with EBITDA of "
            f"{format_money(latest_ebitda)} and net debt of "
            f"{format_money(self.historical_financials.get('net_debt', self.historical_financials['debt']))}."
        )

    def _investment_thesis(self, recommendation: str, basis: str) -> str:
        upside = self.valuation.get("implied_upside")
        if basis == "implied_upside" and upside is not None:
            if recommendation == "BUY":
                return (
                    f"The DCF value sits {format_percent(upside)} above the "
                    "current share price, a margin of safety that supports a "
                    "constructive stance if the forecast drivers hold."
                )
            if recommendation == "SELL":
                return (
                    f"The DCF value sits {format_percent(abs(upside))} below "
                    "the current share price; the market price already "
                    "discounts more than the base-case forecast delivers."
                )
            return (
                "The DCF value is broadly in line with the current share "
                "price, so the risk/reward is balanced at this level."
            )
        if recommendation == "BUY":
            return (
                "The thesis is supported by above-default revenue growth, "
                "positive projected free cash flow, and leverage that remains "
                "manageable relative to EBITDA. No current share price was "
                "supplied, so this is a fundamentals heuristic, not an "
                "upside-based call."
            )
        if recommendation == "SELL":
            return (
                "The thesis is negative because the base case does not "
                "support constructive equity value, cash generation, or "
                "leverage capacity. No current share price was supplied, so "
                "this is a fundamentals heuristic, not an upside-based call."
            )
        return (
            "The thesis is balanced: the company has defensible cash "
            "generation, but growth, margin, leverage, or valuation "
            "sensitivity warrants a neutral stance. No current share price "
            "was supplied, so this is a fundamentals heuristic, not an "
            "upside-based call."
        )

    def _key_drivers(self) -> List[str]:
        bucket = self._forecast_bucket()
        latest_revenue = self.historical_financials["revenue"][-1]
        fade = self.assumptions.get("revenue_growth_fade_rate", 0.0)
        growth_text = (
            f"Revenue grows from {format_money(latest_revenue)} to "
            f"{format_money(bucket['revenue'][-1])} from a "
            f"{format_percent(self.assumptions['revenue_growth_rate'])} "
            "starting growth rate"
        )
        growth_text += (
            f", fading {format_percent(fade)} per year toward the terminal rate."
            if fade
            else " held flat across the forecast."
        )
        drivers = [
            growth_text,
            (
                f"Final-year EBITDA of {format_money(bucket['ebitda'][-1])} "
                "reflects stable historical margins or a moderated margin trend."
            ),
            (
                "Free cash flow is EBIT after "
                f"{format_percent(self.assumptions.get('tax_rate', 0.25))} tax, "
                "plus depreciation and amortisation of "
                f"{format_percent(self.assumptions.get('depreciation_percent_of_revenue', 0.0))} "
                "of revenue, less capex of "
                f"{format_percent(self.assumptions.get('capex_percent_of_revenue', 0.10))} "
                "of revenue and working-capital investment of "
                f"{format_percent(self.assumptions.get('working_capital_percent_of_revenue', 0.0))} "
                "of incremental revenue."
            ),
            (
                f"DCF valuation uses a {format_percent(self.assumptions['discount_rate'])} "
                f"discount rate and {format_percent(self.assumptions['terminal_growth_rate'])} "
                "terminal growth rate."
            ),
        ]
        field = self.comparable_valuation.get("football_field")
        if field:
            drivers.append(
                "Football-field per-share range across DCF and comps is "
                f"{format_money(field['per_share_low'])} to "
                f"{format_money(field['per_share_high'])}."
            )
        if self.scenarios:
            points = ", ".join(
                f"{name} {format_money(data['per_share_value'])}"
                for name, data in self.scenarios.items()
            )
            drivers.append(f"Scenario per-share values: {points}.")
        return drivers

    def _risks(self) -> List[str]:
        bucket = self._forecast_bucket()
        risks = [
            (
                "DCF output is sensitive to discount-rate, terminal-growth, "
                "and terminal-value assumptions."
            )
        ]
        tv_share = self.valuation.get("terminal_value_share_of_enterprise_value")
        if tv_share is not None and tv_share > 0.6:
            risks.append(
                f"Terminal value is {format_percent(tv_share)} of enterprise "
                "value, so the valuation rests heavily on long-run assumptions."
            )
        leverage = self._leverage()
        if leverage > 3.5:
            risks.append(
                f"Net leverage of {leverage:.1f}x latest EBITDA is elevated."
            )
        if bucket["free_cash_flow"][-1] <= 0:
            risks.append("Projected free cash flow remains negative in the final year.")
        else:
            risks.append(
                "Execution risk remains around sustaining EBITDA margins and "
                "cash conversion."
            )
        if self.assumptions["revenue_growth_rate"] < 0:
            risks.append(
                "Revenue contraction reduces operating leverage in the base case."
            )
        gap = self.comparable_valuation.get("dcf_vs_comps_gap")
        if gap is not None and abs(gap) > 0.25:
            risks.append(
                f"The DCF per-share value differs from the comps-implied "
                f"average by {format_percent(gap)}; the two methods should be "
                "reconciled before relying on either."
            )
        if self.valuation.get("implied_upside") is None:
            risks.append(
                "No current share price was supplied, so the recommendation "
                "is not anchored to market pricing."
            )
        return risks

    def _valuation_summary(self) -> str:
        text = (
            f"The DCF produces enterprise value of "
            f"{format_money(self.valuation['enterprise_value'])}, equity value "
            f"of {format_money(self.valuation['equity_value'])} after net debt "
            f"of {format_money(self.valuation.get('net_debt', 0.0))}, terminal "
            f"value of {format_money(self.valuation['terminal_value'])}, and "
            f"per-share value of {format_money(self.valuation['per_share_value'])}. "
            f"Multiples ({self.multiples.get('ev_ebitda_source', 'peer_median')}) "
            f"are EV/EBITDA of {format_multiple(self.multiples['ev_ebitda'])} "
            f"and P/E of {format_multiple(self.multiples['pe_ratio'])}."
        )
        ev_implied = self.comparable_valuation.get("ev_ebitda_implied")
        pe_implied = self.comparable_valuation.get("pe_implied")
        if ev_implied:
            text += (
                f" Peer EV/EBITDA implies {format_money(ev_implied['per_share_value'])} "
                "per share."
            )
        if pe_implied:
            text += (
                f" Peer P/E implies {format_money(pe_implied['per_share_value'])} "
                "per share."
            )
        return text

    def _valuation_conclusion(self, recommendation: str) -> str:
        field = self.comparable_valuation.get("football_field")
        upside = self.valuation.get("implied_upside")
        if field and upside is not None:
            return (
                f"Triangulating the DCF with comps gives a per-share range of "
                f"{format_money(field['per_share_low'])} to "
                f"{format_money(field['per_share_high'])} (midpoint "
                f"{format_money(field['per_share_midpoint'])}). With "
                f"{format_percent(upside)} implied upside/(downside) on the "
                f"DCF, the recommendation is {recommendation}."
            )
        if field:
            return (
                f"Triangulating the DCF with comps gives a per-share range of "
                f"{format_money(field['per_share_low'])} to "
                f"{format_money(field['per_share_high'])}. Supply a current "
                f"share price to convert this into an upside-based call; on "
                f"fundamentals alone the recommendation is {recommendation}."
            )
        return (
            f"On a DCF-only basis the per-share value is "
            f"{format_money(self.valuation['per_share_value'])} and the "
            f"recommendation is {recommendation}. Adding comparable "
            "companies and a current share price would strengthen the call."
        )

    def _recommendation(self) -> Tuple[str, str]:
        upside = self.valuation.get("implied_upside")
        if upside is not None:
            if upside > BUY_UPSIDE_THRESHOLD:
                return "BUY", "implied_upside"
            if upside < SELL_UPSIDE_THRESHOLD:
                return "SELL", "implied_upside"
            return "HOLD", "implied_upside"

        bucket = self._forecast_bucket()
        first_fcf = bucket["free_cash_flow"][0]
        final_fcf = bucket["free_cash_flow"][-1]
        growth_rate = self.assumptions["revenue_growth_rate"]
        leverage = self._leverage()

        if (
            self.valuation["per_share_value"] <= 0
            or final_fcf <= 0
            or leverage >= 5.0
        ):
            return "SELL", "fundamentals_heuristic"
        if (
            growth_rate >= DEFAULT_REVENUE_GROWTH_RATE
            and final_fcf > first_fcf
            and leverage <= 3.5
        ):
            return "BUY", "fundamentals_heuristic"
        return "HOLD", "fundamentals_heuristic"

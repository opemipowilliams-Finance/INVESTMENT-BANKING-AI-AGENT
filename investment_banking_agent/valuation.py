import math
from typing import Any, Dict, List, Optional

from .forecasting import round_number


class ValuationEngine:
    """Run DCF valuation and basic comparable-company analysis."""

    def __init__(
        self,
        forecast: Dict[str, Any],
        assumptions: Dict[str, float],
        debt: float,
        shares_outstanding: float,
        historical_ebitda: Optional[List[float]] = None,
        historical_net_income: Optional[List[float]] = None,
        comparables: Optional[List[Dict[str, Any]]] = None,
    ) -> None:
        self.forecast = forecast
        self.assumptions = assumptions
        self.debt = float(debt)
        self.shares_outstanding = float(shares_outstanding)
        self.historical_ebitda = list(historical_ebitda or [])
        self.historical_net_income = list(historical_net_income or [])
        self.comparables = list(comparables or [])
        self._enterprise_value: Optional[float] = None
        self._equity_value: Optional[float] = None

    @classmethod
    def from_financial_model(
        cls, financial_model: Any, forecast: Dict[str, Any]
    ) -> "ValuationEngine":
        return cls(
            forecast=forecast,
            assumptions=financial_model.assumptions,
            debt=financial_model.debt,
            shares_outstanding=financial_model.shares_outstanding,
            historical_ebitda=financial_model.ebitda,
            historical_net_income=financial_model.net_income,
            comparables=financial_model.comparables,
        )

    def calculate_dcf(self) -> Dict[str, float]:
        free_cash_flows = self._forecast_bucket()["free_cash_flow"]
        discount_rate = self.assumptions["discount_rate"]
        terminal_growth_rate = self.assumptions["terminal_growth_rate"]

        if discount_rate <= terminal_growth_rate:
            raise ValueError("discount_rate must be greater than terminal_growth_rate")

        present_value_fcf = 0.0
        for year, free_cash_flow in enumerate(free_cash_flows, start=1):
            # Discount each projected FCF back to present value at the WACC proxy.
            present_value_fcf += free_cash_flow / ((1 + discount_rate) ** year)

        # Gordon Growth terminal value uses normalized year-five free cash flow.
        terminal_value = (
            free_cash_flows[-1]
            * (1 + terminal_growth_rate)
            / (discount_rate - terminal_growth_rate)
        )
        present_value_terminal = terminal_value / (
            (1 + discount_rate) ** len(free_cash_flows)
        )

        enterprise_value = present_value_fcf + present_value_terminal
        equity_value = enterprise_value - self.debt
        per_share_value = equity_value / self.shares_outstanding

        self._enterprise_value = enterprise_value
        self._equity_value = equity_value

        return {
            "dcf_value": round_number(enterprise_value),
            "enterprise_value": round_number(enterprise_value),
            "equity_value": round_number(equity_value),
            "per_share_value": round_number(per_share_value),
            "terminal_value": round_number(terminal_value),
        }

    def calculate_multiples(self) -> Dict[str, float]:
        if self._enterprise_value is None or self._equity_value is None:
            self.calculate_dcf()

        peer_ev_ebitda = self._peer_multiple("ev_ebitda")
        peer_pe = self._peer_multiple("pe_ratio")

        latest_ebitda = self.historical_ebitda[-1] if self.historical_ebitda else 0.0
        latest_net_income = (
            self.historical_net_income[-1] if self.historical_net_income else 0.0
        )

        # Without peer data, report DCF-implied multiples as a fallback.
        ev_ebitda = (
            peer_ev_ebitda
            if peer_ev_ebitda is not None
            else self._safe_divide(self._enterprise_value or 0.0, latest_ebitda)
        )
        pe_ratio = (
            peer_pe
            if peer_pe is not None
            else self._safe_divide(self._equity_value or 0.0, latest_net_income)
        )

        return {
            "ev_ebitda": round_number(ev_ebitda),
            "pe_ratio": round_number(pe_ratio),
        }

    def _forecast_bucket(self) -> Dict[str, List[float]]:
        bucket = self.forecast.get("year_1_to_5", self.forecast)
        for key in ("revenue", "ebitda", "free_cash_flow"):
            if key not in bucket or not bucket[key]:
                raise ValueError(f"forecast must include non-empty {key}")
        return bucket

    def _peer_multiple(self, key: str) -> Optional[float]:
        values = []
        for peer in self.comparables:
            if not isinstance(peer, dict):
                continue

            direct_value = self._optional_number(peer.get(key))
            if direct_value is not None:
                values.append(direct_value)
                continue

            if key == "ev_ebitda":
                enterprise_value = self._optional_number(peer.get("enterprise_value"))
                ebitda = self._optional_number(peer.get("ebitda"))
                if enterprise_value is not None and ebitda not in (None, 0.0):
                    values.append(enterprise_value / ebitda)

            if key == "pe_ratio":
                market_cap = self._optional_number(peer.get("market_cap"))
                net_income = self._optional_number(peer.get("net_income"))
                if market_cap is not None and net_income not in (None, 0.0):
                    values.append(market_cap / net_income)

        if not values:
            return None
        return self._median(values)

    def _optional_number(self, value: Any) -> Optional[float]:
        if value is None or isinstance(value, bool):
            return None
        if isinstance(value, str):
            value = value.replace(",", "").strip()
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(number):
            return None
        return number

    def _median(self, values: List[float]) -> float:
        ordered = sorted(values)
        midpoint = len(ordered) // 2
        if len(ordered) % 2:
            return ordered[midpoint]
        return (ordered[midpoint - 1] + ordered[midpoint]) / 2

    def _safe_divide(self, numerator: float, denominator: float) -> float:
        if denominator == 0:
            return 0.0
        return numerator / denominator

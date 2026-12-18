"""DCF, comparable-company, sensitivity, and scenario valuation math."""

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .forecasting import round_number


class ValuationEngine:
    """Run DCF valuation and comparable-company analysis.

    Equity value bridges from enterprise value via net debt
    (``EV - debt + cash``).  Peer multiples use medians of *positive*
    multiples only; peers with non-positive denominators or multiples are
    excluded and counted in the output so the filtering is auditable.
    """

    def __init__(
        self,
        forecast: Dict[str, Any],
        assumptions: Dict[str, float],
        debt: float,
        shares_outstanding: float,
        historical_ebitda: Optional[List[float]] = None,
        historical_net_income: Optional[List[float]] = None,
        comparables: Optional[List[Dict[str, Any]]] = None,
        cash: float = 0.0,
        current_share_price: Optional[float] = None,
    ) -> None:
        self.forecast = forecast
        self.assumptions = assumptions
        self.debt = float(debt)
        self.cash = float(cash)
        self.shares_outstanding = float(shares_outstanding)
        self.current_share_price = current_share_price
        self.historical_ebitda = list(historical_ebitda or [])
        self.historical_net_income = list(historical_net_income or [])
        self.comparables = list(comparables or [])
        self._enterprise_value: Optional[float] = None
        self._equity_value: Optional[float] = None

    @property
    def net_debt(self) -> float:
        return self.debt - self.cash

    @classmethod
    def from_financial_model(
        cls, financial_model: Any, forecast: Dict[str, Any]
    ) -> "ValuationEngine":
        return cls(
            forecast=forecast,
            assumptions=financial_model.assumptions,
            debt=financial_model.debt,
            cash=financial_model.cash,
            shares_outstanding=financial_model.shares_outstanding,
            historical_ebitda=financial_model.ebitda,
            historical_net_income=financial_model.net_income,
            comparables=financial_model.comparables,
            current_share_price=financial_model.current_share_price,
        )

    # -- DCF ---------------------------------------------------------------

    def calculate_dcf(
        self,
        forecast: Optional[Dict[str, Any]] = None,
        discount_rate: Optional[float] = None,
        terminal_growth_rate: Optional[float] = None,
    ) -> Dict[str, Any]:
        bucket = self._forecast_bucket(forecast)
        free_cash_flows = bucket["free_cash_flow"]
        discount = (
            self.assumptions["discount_rate"]
            if discount_rate is None
            else discount_rate
        )
        terminal_growth = (
            self.assumptions["terminal_growth_rate"]
            if terminal_growth_rate is None
            else terminal_growth_rate
        )
        if discount <= terminal_growth:
            raise ValueError("discount_rate must be greater than terminal_growth_rate")

        present_value_fcf = sum(
            fcf / ((1 + discount) ** year)
            for year, fcf in enumerate(free_cash_flows, start=1)
        )
        # Gordon Growth terminal value on final-year free cash flow.
        terminal_value = (
            free_cash_flows[-1]
            * (1 + terminal_growth)
            / (discount - terminal_growth)
        )
        present_value_terminal = terminal_value / (
            (1 + discount) ** len(free_cash_flows)
        )
        enterprise_value = present_value_fcf + present_value_terminal
        equity_value = enterprise_value - self.net_debt
        per_share_value = equity_value / self.shares_outstanding

        if forecast is None and discount_rate is None and terminal_growth_rate is None:
            self._enterprise_value = enterprise_value
            self._equity_value = equity_value

        upside = None
        if self.current_share_price:
            upside = per_share_value / self.current_share_price - 1

        return {
            "dcf_value": round_number(enterprise_value),
            "enterprise_value": round_number(enterprise_value),
            "equity_value": round_number(equity_value),
            "per_share_value": round_number(per_share_value),
            "terminal_value": round_number(terminal_value),
            "present_value_of_forecast_fcf": round_number(present_value_fcf),
            "present_value_of_terminal_value": round_number(present_value_terminal),
            "terminal_value_share_of_enterprise_value": (
                round_number(present_value_terminal / enterprise_value, 4)
                if enterprise_value
                else None
            ),
            "net_debt": round_number(self.net_debt),
            "current_share_price": self.current_share_price,
            "implied_upside": round_number(upside, 4) if upside is not None else None,
        }

    # -- Multiples and comparable-company valuation -------------------------

    def calculate_multiples(self) -> Dict[str, Any]:
        self._ensure_dcf()
        ev_values, ev_skipped = self._peer_multiple_values("ev_ebitda")
        pe_values, pe_skipped = self._peer_multiple_values("pe_ratio")

        latest_ebitda = self.historical_ebitda[-1] if self.historical_ebitda else 0.0
        latest_net_income = (
            self.historical_net_income[-1] if self.historical_net_income else 0.0
        )
        ev_ebitda = (
            self._median(ev_values)
            if ev_values
            else self._safe_divide(self._enterprise_value or 0.0, latest_ebitda)
        )
        pe_ratio = (
            self._median(pe_values)
            if pe_values
            else self._safe_divide(self._equity_value or 0.0, latest_net_income)
        )
        return {
            "ev_ebitda": round_number(ev_ebitda),
            "pe_ratio": round_number(pe_ratio),
            "ev_ebitda_source": "peer_median" if ev_values else "dcf_implied",
            "pe_ratio_source": "peer_median" if pe_values else "dcf_implied",
            "peer_count": len(self.comparables),
            "peers_used_ev_ebitda": len(ev_values),
            "peers_used_pe_ratio": len(pe_values),
            "peers_skipped": max(ev_skipped, pe_skipped),
        }

    def calculate_comparable_valuation(self) -> Dict[str, Any]:
        """Apply peer medians to the target and build a football-field range."""
        dcf = self.calculate_dcf()
        latest_ebitda = self.historical_ebitda[-1] if self.historical_ebitda else 0.0
        latest_net_income = (
            self.historical_net_income[-1] if self.historical_net_income else 0.0
        )
        ev_values, _ = self._peer_multiple_values("ev_ebitda")
        pe_values, _ = self._peer_multiple_values("pe_ratio")

        ev_ebitda_implied = None
        if ev_values and latest_ebitda > 0:
            multiple = self._median(ev_values)
            enterprise_value = multiple * latest_ebitda
            equity_value = enterprise_value - self.net_debt
            ev_ebitda_implied = {
                "multiple": round_number(multiple),
                "enterprise_value": round_number(enterprise_value),
                "equity_value": round_number(equity_value),
                "per_share_value": round_number(
                    equity_value / self.shares_outstanding
                ),
            }

        pe_implied = None
        if pe_values and latest_net_income > 0:
            multiple = self._median(pe_values)
            equity_value = multiple * latest_net_income
            pe_implied = {
                "multiple": round_number(multiple),
                "enterprise_value": round_number(equity_value + self.net_debt),
                "equity_value": round_number(equity_value),
                "per_share_value": round_number(
                    equity_value / self.shares_outstanding
                ),
            }

        per_share_points = {"dcf": dcf["per_share_value"]}
        if ev_ebitda_implied:
            per_share_points["ev_ebitda_comps"] = ev_ebitda_implied["per_share_value"]
        if pe_implied:
            per_share_points["pe_comps"] = pe_implied["per_share_value"]
        values = list(per_share_points.values())
        football_field = {
            "per_share_low": round_number(min(values)),
            "per_share_high": round_number(max(values)),
            "per_share_midpoint": round_number((min(values) + max(values)) / 2),
            "methods": per_share_points,
        }

        comps_values = [
            point["per_share_value"]
            for point in (ev_ebitda_implied, pe_implied)
            if point
        ]
        gap = None
        if comps_values and dcf["per_share_value"]:
            comps_average = sum(comps_values) / len(comps_values)
            gap = round_number(dcf["per_share_value"] / comps_average - 1, 4)

        return {
            "ev_ebitda_implied": ev_ebitda_implied,
            "pe_implied": pe_implied,
            "football_field": football_field,
            "dcf_vs_comps_gap": gap,
        }

    # -- Sensitivity and scenarios ------------------------------------------

    def calculate_sensitivity(
        self,
        discount_deltas: Sequence[float] = (-0.02, -0.01, 0.0, 0.01, 0.02),
        terminal_growth_deltas: Sequence[float] = (-0.01, -0.005, 0.0, 0.005, 0.01),
    ) -> Dict[str, Any]:
        """Implied per-share value for WACC x terminal-growth combinations."""
        base_discount = self.assumptions["discount_rate"]
        base_growth = self.assumptions["terminal_growth_rate"]
        rows = []
        for discount_delta in discount_deltas:
            discount = base_discount + discount_delta
            row_values = []
            for growth_delta in terminal_growth_deltas:
                growth = base_growth + growth_delta
                if discount <= growth:
                    row_values.append(None)
                else:
                    row_values.append(
                        self.calculate_dcf(
                            discount_rate=discount,
                            terminal_growth_rate=growth,
                        )["per_share_value"]
                    )
            rows.append(
                {
                    "discount_rate": round_number(discount, 4),
                    "per_share_values": row_values,
                }
            )
        return {
            "metric": "implied_per_share_value",
            "terminal_growth_rates": [
                round_number(base_growth + delta, 4)
                for delta in terminal_growth_deltas
            ],
            "rows": rows,
        }

    def calculate_scenarios(
        self,
        scenario_forecasts: Dict[str, Dict[str, Any]],
        scenario_deltas: Dict[str, Dict[str, float]],
    ) -> Dict[str, Any]:
        """Value pre-built bear/base/bull forecasts at scenario discount rates."""
        scenarios: Dict[str, Any] = {}
        for name in ("bear", "base", "bull"):
            if name not in scenario_forecasts:
                continue
            deltas = scenario_deltas.get(name, {})
            discount = self.assumptions["discount_rate"] + deltas.get(
                "discount_rate_delta", 0.0
            )
            valuation = self.calculate_dcf(
                forecast=scenario_forecasts[name], discount_rate=discount
            )
            scenarios[name] = {
                "deltas": deltas,
                "discount_rate": round_number(discount, 4),
                "enterprise_value": valuation["enterprise_value"],
                "equity_value": valuation["equity_value"],
                "per_share_value": valuation["per_share_value"],
                "implied_upside": valuation["implied_upside"],
            }
        return scenarios

    # -- Helpers -------------------------------------------------------------

    def _ensure_dcf(self) -> None:
        if self._enterprise_value is None or self._equity_value is None:
            self.calculate_dcf()

    def _forecast_bucket(
        self, forecast: Optional[Dict[str, Any]] = None
    ) -> Dict[str, List[float]]:
        source = self.forecast if forecast is None else forecast
        bucket = source
        if not any(key in source for key in ("revenue", "free_cash_flow")):
            # {"year_1_to_N": {...}} wrapper from ForecastingEngine.
            for value in source.values():
                if isinstance(value, dict) and "free_cash_flow" in value:
                    bucket = value
                    break
        for key in ("revenue", "ebitda", "free_cash_flow"):
            if key not in bucket or not bucket[key]:
                raise ValueError(f"forecast must include non-empty {key}")
        return bucket

    def _peer_multiple_values(self, key: str) -> Tuple[List[float], int]:
        """Positive peer multiples for ``key`` plus a skipped-peer count."""
        values: List[float] = []
        skipped = 0
        for peer in self.comparables:
            if not isinstance(peer, dict):
                skipped += 1
                continue
            multiple = self._peer_multiple(peer, key)
            if multiple is None or multiple <= 0:
                skipped += 1
            else:
                values.append(multiple)
        return values, skipped

    def _peer_multiple(self, peer: Dict[str, Any], key: str) -> Optional[float]:
        direct = self._optional_number(peer.get(key))
        if direct is not None:
            return direct
        if key == "ev_ebitda":
            enterprise_value = self._optional_number(peer.get("enterprise_value"))
            ebitda = self._optional_number(peer.get("ebitda"))
            if enterprise_value is not None and ebitda:
                return enterprise_value / ebitda
        if key == "pe_ratio":
            market_cap = self._optional_number(peer.get("market_cap"))
            net_income = self._optional_number(peer.get("net_income"))
            if market_cap is not None and net_income:
                return market_cap / net_income
        return None

    def _optional_number(self, value: Any) -> Optional[float]:
        if value is None or isinstance(value, bool):
            return None
        if isinstance(value, str):
            value = value.replace(",", "").strip()
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        return number if math.isfinite(number) else None

    def _median(self, values: List[float]) -> float:
        ordered = sorted(values)
        midpoint = len(ordered) // 2
        if len(ordered) % 2:
            return ordered[midpoint]
        return (ordered[midpoint - 1] + ordered[midpoint]) / 2

    def _safe_divide(self, numerator: float, denominator: float) -> float:
        return numerator / denominator if denominator else 0.0

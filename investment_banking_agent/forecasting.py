"""Input parsing, assumption derivation, and operating forecasts.

Free cash flow is built transparently as::

    EBIT = EBITDA - depreciation & amortisation (D&A)
    FCF  = EBIT * (1 - tax_rate) + D&A - capex - change in working capital

where capex, D&A and working capital are each modelled as a percentage of
revenue (working capital on the *change* in revenue).  All rates are
configurable assumptions; the defaults (25% tax, capex 10% of revenue,
D&A 0%, working capital 0%) reproduce the original EBITDA-less-tax-and-capex
proxy for positive-EBITDA companies, so existing inputs keep working.
"""

import json
import math
from typing import Any, Dict, List, Optional


DEFAULT_REVENUE_GROWTH_RATE = 0.05
DEFAULT_DISCOUNT_RATE = 0.10
DEFAULT_TERMINAL_GROWTH_RATE = 0.025
DEFAULT_TAX_RATE = 0.25
DEFAULT_CAPEX_PERCENT_OF_REVENUE = 0.10
DEFAULT_DEPRECIATION_PERCENT_OF_REVENUE = 0.0
DEFAULT_WORKING_CAPITAL_PERCENT_OF_REVENUE = 0.0
DEFAULT_REVENUE_GROWTH_FADE_RATE = 0.0
# Historical CAGR is a fallback, not a promise: cap it so a company that
# just doubled revenue is not forecast to do so forever.
MAX_HISTORICAL_GROWTH_RATE = 0.30
MIN_EBITDA_MARGIN = -0.20
MAX_EBITDA_MARGIN = 0.50
FORECAST_YEARS = 5

# Backwards-compatible aliases for the original module constants.
TAX_RATE = DEFAULT_TAX_RATE
CAPEX_PERCENT_OF_REVENUE = DEFAULT_CAPEX_PERCENT_OF_REVENUE


def round_number(value: float, decimals: int = 2) -> float:
    factor = 10**decimals
    numeric_value = float(value)
    epsilon = 1e-12
    if numeric_value >= 0:
        rounded = math.floor(numeric_value * factor + 0.5 + epsilon) / factor
    else:
        rounded = math.ceil(numeric_value * factor - 0.5 - epsilon) / factor
    return 0.0 if rounded == -0.0 else rounded


def format_money(value: float) -> str:
    return f"{round_number(value):,.2f}"


def format_percent(value: float) -> str:
    return f"{round_number(value * 100, 1)}%"


def format_multiple(value: float) -> str:
    return f"{round_number(value, 2)}x"


class FinancialModel:
    """Normalize input financials and derive core model assumptions."""

    REQUIRED_SERIES = ("revenue", "ebitda", "net_income", "cash_flow")

    def __init__(self, financial_data: Any) -> None:
        self.raw_data = self._coerce_input(financial_data)
        self.company_name = str(self.raw_data.get("company_name", "")).strip()
        if not self.company_name:
            raise ValueError("company_name must be a non-empty string")
        self.sector = str(self.raw_data.get("sector", "Unspecified")).strip()
        self.currency = str(self.raw_data.get("currency", "USD")).strip()
        self.units = str(self.raw_data.get("units", "millions")).strip()

        self.revenue = self._coerce_series("revenue")
        self.ebitda = self._coerce_series("ebitda")
        self.net_income = self._coerce_series("net_income")
        self.cash_flow = self._coerce_series("cash_flow")
        self._validate_series_lengths()
        self._validate_revenue()

        self.debt = self._coerce_number(self.raw_data.get("debt"), "debt")
        if self.debt < 0:
            raise ValueError("debt must be greater than or equal to zero")

        cash = self.raw_data.get("cash", 0.0)
        self.cash = 0.0 if cash is None else self._coerce_number(cash, "cash")
        if self.cash < 0:
            raise ValueError("cash must be greater than or equal to zero")

        self.shares_outstanding = self._coerce_number(
            self.raw_data.get("shares_outstanding"), "shares_outstanding"
        )
        if self.shares_outstanding <= 0:
            raise ValueError("shares_outstanding must be greater than zero")

        price = self.raw_data.get("current_share_price")
        self.current_share_price: Optional[float] = (
            None if price is None else self._coerce_number(price, "current_share_price")
        )
        if self.current_share_price is not None and self.current_share_price <= 0:
            raise ValueError("current_share_price must be greater than zero")

        self.comparables = self._validate_comparables(
            self.raw_data.get("comparables", [])
        )
        self.assumptions = self._derive_assumptions(
            self.raw_data.get("assumptions", {})
        )
        self.scenario_deltas = self._derive_scenario_deltas(
            self.raw_data.get("scenarios")
        )

    @property
    def net_debt(self) -> float:
        return self.debt - self.cash

    def forecast(self, years: int = FORECAST_YEARS) -> Dict[str, Dict[str, List[float]]]:
        return ForecastingEngine(self).build_forecast(years)

    def historical_financials(self) -> Dict[str, Any]:
        return {
            "company_name": self.company_name,
            "sector": self.sector,
            "currency": self.currency,
            "units": self.units,
            "revenue": list(self.revenue),
            "ebitda": list(self.ebitda),
            "net_income": list(self.net_income),
            "cash_flow": list(self.cash_flow),
            "debt": self.debt,
            "cash": self.cash,
            "net_debt": self.net_debt,
            "shares_outstanding": self.shares_outstanding,
            "current_share_price": self.current_share_price,
        }

    def latest_ebitda_margin(self) -> float:
        if self.revenue[-1] == 0:
            return 0.0
        return self.ebitda[-1] / self.revenue[-1]

    def _coerce_input(self, financial_data: Any) -> Dict[str, Any]:
        if isinstance(financial_data, str):
            financial_data = json.loads(financial_data)
        if not isinstance(financial_data, dict):
            raise TypeError("financial_data must be a dict or JSON string")
        return dict(financial_data)

    def _coerce_series(self, key: str) -> List[float]:
        values = self.raw_data.get(key)
        if not isinstance(values, list) or len(values) < 2:
            raise ValueError(f"{key} must be a list with at least two periods")
        return [self._coerce_number(value, key) for value in values]

    def _coerce_number(self, value: Any, key: str) -> float:
        if isinstance(value, bool) or value is None:
            raise ValueError(f"{key} must be a finite number")
        if isinstance(value, str):
            value = value.replace(",", "").strip()
        try:
            number = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{key} must be a finite number") from exc
        if not math.isfinite(number):
            raise ValueError(f"{key} must be a finite number")
        return number

    def _validate_series_lengths(self) -> None:
        lengths = {len(getattr(self, key)) for key in self.REQUIRED_SERIES}
        if len(lengths) != 1:
            raise ValueError("financial statement series must have the same length")

    def _validate_revenue(self) -> None:
        if any(value < 0 for value in self.revenue):
            raise ValueError("revenue values must be greater than or equal to zero")

    def _validate_comparables(self, comparables: Any) -> List[Dict[str, Any]]:
        if comparables is None:
            return []
        if not isinstance(comparables, list):
            raise ValueError("comparables must be a list of objects")
        numeric_fields = (
            "enterprise_value",
            "ebitda",
            "market_cap",
            "net_income",
            "ev_ebitda",
            "pe_ratio",
        )
        validated = []
        for index, peer in enumerate(comparables):
            if not isinstance(peer, dict):
                raise ValueError(f"comparables[{index}] must be an object")
            entry = dict(peer)
            for field in numeric_fields:
                if entry.get(field) is not None:
                    entry[field] = self._coerce_number(
                        entry[field], f"comparables[{index}].{field}"
                    )
            validated.append(entry)
        return validated

    def _derive_assumptions(self, assumptions: Any) -> Dict[str, float]:
        if assumptions is None:
            assumptions = {}
        if not isinstance(assumptions, dict):
            raise ValueError("assumptions must be an object")

        historical_growth = self._historical_revenue_growth()
        revenue_growth_rate = self._optional_rate(
            assumptions,
            "revenue_growth_rate",
            historical_growth
            if historical_growth is not None
            else DEFAULT_REVENUE_GROWTH_RATE,
        )
        derived = {
            "revenue_growth_rate": revenue_growth_rate,
            "discount_rate": self._optional_rate(
                assumptions, "discount_rate", DEFAULT_DISCOUNT_RATE
            ),
            "terminal_growth_rate": self._optional_rate(
                assumptions,
                "terminal_growth_rate",
                DEFAULT_TERMINAL_GROWTH_RATE,
            ),
            "tax_rate": self._optional_rate(
                assumptions, "tax_rate", DEFAULT_TAX_RATE
            ),
            "capex_percent_of_revenue": self._optional_rate(
                assumptions,
                "capex_percent_of_revenue",
                DEFAULT_CAPEX_PERCENT_OF_REVENUE,
            ),
            "depreciation_percent_of_revenue": self._optional_rate(
                assumptions,
                "depreciation_percent_of_revenue",
                DEFAULT_DEPRECIATION_PERCENT_OF_REVENUE,
            ),
            "working_capital_percent_of_revenue": self._optional_rate(
                assumptions,
                "working_capital_percent_of_revenue",
                DEFAULT_WORKING_CAPITAL_PERCENT_OF_REVENUE,
            ),
            "revenue_growth_fade_rate": self._optional_rate(
                assumptions,
                "revenue_growth_fade_rate",
                DEFAULT_REVENUE_GROWTH_FADE_RATE,
            ),
        }

        if derived["revenue_growth_rate"] <= -1:
            raise ValueError("revenue_growth_rate must be greater than -100%")
        if derived["discount_rate"] <= 0:
            raise ValueError("discount_rate must be greater than zero")
        if derived["terminal_growth_rate"] <= -1:
            raise ValueError("terminal_growth_rate must be greater than -100%")
        if derived["discount_rate"] <= derived["terminal_growth_rate"]:
            raise ValueError("discount_rate must be greater than terminal_growth_rate")
        if not 0 <= derived["tax_rate"] < 1:
            raise ValueError("tax_rate must be between 0% and 100%")
        for key in (
            "capex_percent_of_revenue",
            "depreciation_percent_of_revenue",
        ):
            if not 0 <= derived[key] <= 1:
                raise ValueError(f"{key} must be between 0% and 100% of revenue")
        if not -1 <= derived["working_capital_percent_of_revenue"] <= 1:
            raise ValueError(
                "working_capital_percent_of_revenue must be between "
                "-100% and 100% of revenue"
            )
        if not 0 <= derived["revenue_growth_fade_rate"] <= 1:
            raise ValueError("revenue_growth_fade_rate must be between 0% and 100%")
        return derived

    def _derive_scenario_deltas(
        self, scenarios: Any
    ) -> Dict[str, Dict[str, float]]:
        defaults = {
            "bear": {
                "revenue_growth_delta": -0.05,
                "ebitda_margin_delta": -0.02,
                "discount_rate_delta": 0.01,
            },
            "base": {
                "revenue_growth_delta": 0.0,
                "ebitda_margin_delta": 0.0,
                "discount_rate_delta": 0.0,
            },
            "bull": {
                "revenue_growth_delta": 0.05,
                "ebitda_margin_delta": 0.02,
                "discount_rate_delta": -0.01,
            },
        }
        if scenarios is None:
            return defaults
        if not isinstance(scenarios, dict):
            raise ValueError("scenarios must be an object")
        for name, overrides in scenarios.items():
            if name not in defaults:
                raise ValueError(
                    "scenarios keys must be 'bear', 'base' and/or 'bull'"
                )
            if not isinstance(overrides, dict):
                raise ValueError(f"scenarios.{name} must be an object")
            for key, value in overrides.items():
                if key not in defaults[name]:
                    raise ValueError(f"scenarios.{name}.{key} is not supported")
                defaults[name][key] = self._coerce_number(
                    value, f"scenarios.{name}.{key}"
                )
        return defaults

    def _optional_rate(
        self, assumptions: Dict[str, Any], key: str, fallback: float
    ) -> float:
        value = assumptions.get(key)
        if value is None:
            return fallback
        return self._coerce_number(value, key)

    def _historical_revenue_growth(self) -> Optional[float]:
        cagr = self._cagr(self.revenue)
        if cagr is not None:
            return min(cagr, MAX_HISTORICAL_GROWTH_RATE)

        growth_rates = []
        for prior, current in zip(self.revenue, self.revenue[1:]):
            if prior > 0:
                growth = current / prior - 1
                if math.isfinite(growth) and growth > -1:
                    growth_rates.append(growth)
        if not growth_rates:
            return None
        return min(
            sum(growth_rates) / len(growth_rates), MAX_HISTORICAL_GROWTH_RATE
        )

    def _cagr(self, values: List[float]) -> Optional[float]:
        if len(values) < 2 or values[0] <= 0 or values[-1] <= 0:
            return None
        periods = len(values) - 1
        growth = (values[-1] / values[0]) ** (1 / periods) - 1
        if not math.isfinite(growth) or growth <= -1:
            return None
        return growth


class ForecastingEngine:
    """Build an operating forecast from historical financials."""

    def __init__(self, financial_model: FinancialModel) -> None:
        self.financial_model = financial_model

    def build_forecast(
        self,
        years: int = FORECAST_YEARS,
        revenue_growth_delta: float = 0.0,
        ebitda_margin_delta: float = 0.0,
    ) -> Dict[str, Dict[str, List[float]]]:
        if years <= 0:
            raise ValueError("years must be greater than zero")

        assumptions = self.financial_model.assumptions
        forecast_revenue = self._forecast_revenue(
            assumptions["revenue_growth_rate"] + revenue_growth_delta,
            assumptions["terminal_growth_rate"],
            assumptions["revenue_growth_fade_rate"],
            years,
        )
        forecast_margins = self._forecast_ebitda_margins(
            years, ebitda_margin_delta
        )
        forecast_ebitda = [
            revenue * margin
            for revenue, margin in zip(forecast_revenue, forecast_margins)
        ]

        depreciation = [
            revenue * assumptions["depreciation_percent_of_revenue"]
            for revenue in forecast_revenue
        ]
        ebit = [
            ebitda - da for ebitda, da in zip(forecast_ebitda, depreciation)
        ]
        capex = [
            revenue * assumptions["capex_percent_of_revenue"]
            for revenue in forecast_revenue
        ]
        prior_revenue = [self.financial_model.revenue[-1]] + forecast_revenue[:-1]
        change_in_working_capital = [
            assumptions["working_capital_percent_of_revenue"]
            * (revenue - prior)
            for revenue, prior in zip(forecast_revenue, prior_revenue)
        ]
        free_cash_flow = [
            ebit_value * (1 - assumptions["tax_rate"]) + da - capex_value - wc
            for ebit_value, da, capex_value, wc in zip(
                ebit, depreciation, capex, change_in_working_capital
            )
        ]

        bucket = {
            "revenue": forecast_revenue,
            "ebitda": forecast_ebitda,
            "ebitda_margin": forecast_margins,
            "depreciation_and_amortisation": depreciation,
            "ebit": ebit,
            "capex": capex,
            "change_in_working_capital": change_in_working_capital,
            "free_cash_flow": free_cash_flow,
        }
        return {
            f"year_1_to_{years}": {
                key: [
                    round_number(value, 4 if key == "ebitda_margin" else 2)
                    for value in values
                ]
                for key, values in bucket.items()
            }
        }

    def _forecast_revenue(
        self,
        growth_rate: float,
        terminal_growth_rate: float,
        fade_rate: float,
        years: int,
    ) -> List[float]:
        """Grow revenue, optionally fading growth toward the terminal rate.

        With ``fade_rate`` = f, year-t growth is
        ``terminal + (initial - terminal) * (1 - f) ** (t - 1)``, so a high
        starting growth rate decays geometrically instead of running flat
        for the whole explicit forecast period.
        """
        if growth_rate <= -1:
            raise ValueError("revenue growth rate must be greater than -100%")
        forecast_revenue = []
        revenue = self.financial_model.revenue[-1]
        for year in range(1, years + 1):
            year_growth = terminal_growth_rate + (
                growth_rate - terminal_growth_rate
            ) * ((1 - fade_rate) ** (year - 1))
            revenue *= 1 + year_growth
            forecast_revenue.append(revenue)
        return forecast_revenue

    def _forecast_ebitda_margins(
        self, years: int, margin_delta: float = 0.0
    ) -> List[float]:
        margins = [
            ebitda / revenue
            for revenue, ebitda in zip(
                self.financial_model.revenue, self.financial_model.ebitda
            )
            if revenue != 0
        ]
        if not margins:
            projected = [0.0 for _ in range(years)]
        else:
            average_margin = sum(margins) / len(margins)
            last_margin = margins[-1]
            margin_change = last_margin - margins[0]
            if len(margins) > 1 and abs(margin_change) >= 0.01:
                annual_change = margin_change / (len(margins) - 1)
                # Half the observed trend, capped, to avoid over-extrapolating.
                projected = [
                    last_margin + (annual_change * 0.5 * year)
                    for year in range(1, years + 1)
                ]
            else:
                projected = [average_margin for _ in range(years)]
        return [
            min(max(margin + margin_delta, MIN_EBITDA_MARGIN), MAX_EBITDA_MARGIN)
            for margin in projected
        ]

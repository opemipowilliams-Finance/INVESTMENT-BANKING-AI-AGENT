import json
import math
from typing import Any, Dict, List, Optional


DEFAULT_REVENUE_GROWTH_RATE = 0.05
DEFAULT_DISCOUNT_RATE = 0.10
DEFAULT_TERMINAL_GROWTH_RATE = 0.025
TAX_RATE = 0.25
CAPEX_PERCENT_OF_REVENUE = 0.10
FORECAST_YEARS = 5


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
        self.sector = str(self.raw_data.get("sector", "Technology")).strip()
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

        self.shares_outstanding = self._coerce_number(
            self.raw_data.get("shares_outstanding"), "shares_outstanding"
        )
        if self.shares_outstanding <= 0:
            raise ValueError("shares_outstanding must be greater than zero")

        comparables = self.raw_data.get("comparables", [])
        self.comparables = comparables if isinstance(comparables, list) else []
        self.assumptions = self._derive_assumptions(
            self.raw_data.get("assumptions", {})
        )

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
            "shares_outstanding": self.shares_outstanding,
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
        discount_rate = self._optional_rate(
            assumptions, "discount_rate", DEFAULT_DISCOUNT_RATE
        )
        terminal_growth_rate = self._optional_rate(
            assumptions,
            "terminal_growth_rate",
            DEFAULT_TERMINAL_GROWTH_RATE,
        )

        if revenue_growth_rate <= -1:
            raise ValueError("revenue_growth_rate must be greater than -100%")
        if discount_rate <= 0:
            raise ValueError("discount_rate must be greater than zero")
        if terminal_growth_rate <= -1:
            raise ValueError("terminal_growth_rate must be greater than -100%")
        if discount_rate <= terminal_growth_rate:
            raise ValueError("discount_rate must be greater than terminal_growth_rate")

        return {
            "revenue_growth_rate": revenue_growth_rate,
            "discount_rate": discount_rate,
            "terminal_growth_rate": terminal_growth_rate,
        }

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
            return cagr

        growth_rates = []
        for prior, current in zip(self.revenue, self.revenue[1:]):
            if prior > 0:
                growth = current / prior - 1
                if math.isfinite(growth) and growth > -1:
                    growth_rates.append(growth)
        if not growth_rates:
            return None
        return sum(growth_rates) / len(growth_rates)

    def _cagr(self, values: List[float]) -> Optional[float]:
        if len(values) < 2 or values[0] <= 0 or values[-1] <= 0:
            return None
        periods = len(values) - 1
        growth = (values[-1] / values[0]) ** (1 / periods) - 1
        if not math.isfinite(growth) or growth <= -1:
            return None
        return growth


class ForecastingEngine:
    """Build a five-year operating forecast from historical financials."""

    def __init__(self, financial_model: FinancialModel) -> None:
        self.financial_model = financial_model

    def build_forecast(
        self, years: int = FORECAST_YEARS
    ) -> Dict[str, Dict[str, List[float]]]:
        if years <= 0:
            raise ValueError("years must be greater than zero")

        growth_rate = self.financial_model.assumptions["revenue_growth_rate"]
        forecast_revenue = self._forecast_revenue(growth_rate, years)
        forecast_margins = self._forecast_ebitda_margins(years)

        forecast_ebitda = [
            revenue * margin
            for revenue, margin in zip(forecast_revenue, forecast_margins)
        ]
        free_cash_flow = [
            self._calculate_free_cash_flow(revenue, ebitda)
            for revenue, ebitda in zip(forecast_revenue, forecast_ebitda)
        ]

        return {
            "year_1_to_5": {
                "revenue": [round_number(value) for value in forecast_revenue],
                "ebitda": [round_number(value) for value in forecast_ebitda],
                "free_cash_flow": [round_number(value) for value in free_cash_flow],
            }
        }

    def _forecast_revenue(self, growth_rate: float, years: int) -> List[float]:
        forecast_revenue = []
        revenue = self.financial_model.revenue[-1]
        for _ in range(years):
            # Revenue grows at the explicit assumption or historical CAGR fallback.
            revenue *= 1 + growth_rate
            forecast_revenue.append(revenue)
        return forecast_revenue

    def _forecast_ebitda_margins(self, years: int) -> List[float]:
        margins = [
            ebitda / revenue
            for revenue, ebitda in zip(
                self.financial_model.revenue, self.financial_model.ebitda
            )
            if revenue != 0
        ]
        if not margins:
            return [0.0 for _ in range(years)]

        average_margin = sum(margins) / len(margins)
        last_margin = margins[-1]
        first_margin = margins[0]
        margin_change = last_margin - first_margin

        if len(margins) > 1 and abs(margin_change) >= 0.01:
            annual_change = margin_change / (len(margins) - 1)
            # Use half of the observed annual trend to avoid over-extrapolating.
            projected = [
                last_margin + (annual_change * 0.5 * year)
                for year in range(1, years + 1)
            ]
        else:
            projected = [average_margin for _ in range(years)]

        return [min(max(margin, -0.20), 0.50) for margin in projected]

    def _calculate_free_cash_flow(self, revenue: float, ebitda: float) -> float:
        # FCF is modeled as EBITDA less cash taxes and capex.
        taxes = max(ebitda * TAX_RATE, 0.0)
        capex = revenue * CAPEX_PERCENT_OF_REVENUE
        return ebitda - taxes - capex

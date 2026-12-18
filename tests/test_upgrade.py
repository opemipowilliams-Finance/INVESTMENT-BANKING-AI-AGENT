import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest

from investment_banking_agent import (
    FinancialModel,
    ForecastingEngine,
    InvestmentBankingAgent,
    ValuationEngine,
)


def base_input():
    return {
        "company_name": "ExampleCo",
        "sector": "Vertical SaaS",
        "currency": "USD",
        "units": "millions",
        "revenue": [100.0, 110.0, 121.0],
        "ebitda": [20.0, 22.0, 24.2],
        "net_income": [8.0, 10.0, 12.0],
        "cash_flow": [10.0, 12.0, 14.0],
        "debt": 50.0,
        "shares_outstanding": 10.0,
        "assumptions": {
            "revenue_growth_rate": 0.10,
            "discount_rate": 0.10,
            "terminal_growth_rate": 0.025,
        },
    }


class ConfigurableFcfTests(unittest.TestCase):
    def test_fcf_build_with_da_capex_and_working_capital(self):
        data = base_input()
        data["assumptions"].update(
            {
                "tax_rate": 0.25,
                "capex_percent_of_revenue": 0.08,
                "depreciation_percent_of_revenue": 0.03,
                "working_capital_percent_of_revenue": 0.05,
            }
        )
        bucket = ForecastingEngine(FinancialModel(data)).build_forecast()[
            "year_1_to_5"
        ]
        # Year 1: revenue 133.10, EBITDA 26.62, D&A 3.993, EBIT 22.627,
        # FCF = 22.627*0.75 + 3.993 - 10.648 - 0.05*(133.10-121.00)
        self.assertAlmostEqual(bucket["ebit"][0], 22.63, places=2)
        self.assertAlmostEqual(bucket["capex"][0], 10.65, places=2)
        self.assertAlmostEqual(
            bucket["change_in_working_capital"][0], 0.61, places=2
        )
        self.assertAlmostEqual(bucket["free_cash_flow"][0], 9.71, places=2)

    def test_defaults_reproduce_original_fcf_proxy(self):
        bucket = ForecastingEngine(FinancialModel(base_input())).build_forecast()[
            "year_1_to_5"
        ]
        self.assertEqual(
            bucket["free_cash_flow"], [6.66, 7.32, 8.05, 8.86, 9.74]
        )

    def test_invalid_assumption_ranges_rejected(self):
        for key, value in [
            ("tax_rate", 1.0),
            ("tax_rate", -0.1),
            ("capex_percent_of_revenue", 1.5),
            ("depreciation_percent_of_revenue", -0.01),
            ("working_capital_percent_of_revenue", 2.0),
            ("revenue_growth_fade_rate", 1.5),
        ]:
            data = base_input()
            data["assumptions"][key] = value
            with self.assertRaises(ValueError, msg=key):
                FinancialModel(data)


class GrowthFadeTests(unittest.TestCase):
    def test_growth_fades_toward_terminal_rate(self):
        data = base_input()
        data["assumptions"]["revenue_growth_rate"] = 0.20
        data["assumptions"]["revenue_growth_fade_rate"] = 0.5
        revenue = ForecastingEngine(FinancialModel(data)).build_forecast()[
            "year_1_to_5"
        ]["revenue"]
        # Year 1 growth 20%, year 2 growth 2.5% + (20%-2.5%)*0.5 = 11.25%
        self.assertAlmostEqual(revenue[0], 145.2, places=2)
        self.assertAlmostEqual(revenue[1], 161.54, places=2)

    def test_historical_cagr_fallback_is_capped(self):
        data = base_input()
        data["revenue"] = [100.0, 200.0, 400.0]  # 100% CAGR
        del data["assumptions"]["revenue_growth_rate"]
        model = FinancialModel(data)
        self.assertEqual(model.assumptions["revenue_growth_rate"], 0.30)

    def test_forecast_bucket_label_reflects_years(self):
        forecast = ForecastingEngine(FinancialModel(base_input())).build_forecast(
            years=3
        )
        self.assertIn("year_1_to_3", forecast)
        self.assertEqual(len(forecast["year_1_to_3"]["revenue"]), 3)


class CashAndUpsideTests(unittest.TestCase):
    def test_cash_in_equity_bridge(self):
        data = base_input()
        with_cash = copy.deepcopy(data)
        with_cash["cash"] = 30.0
        plain = InvestmentBankingAgent().run(data)["valuation"]
        cash = InvestmentBankingAgent().run(with_cash)["valuation"]
        self.assertEqual(cash["net_debt"], 20.0)
        self.assertAlmostEqual(
            cash["equity_value"] - plain["equity_value"], 30.0, places=2
        )
        self.assertAlmostEqual(
            cash["per_share_value"] - plain["per_share_value"], 3.0, places=2
        )

    def test_recommendation_from_implied_upside(self):
        data = base_input()
        per_share = InvestmentBankingAgent().run(data)["valuation"][
            "per_share_value"
        ]
        for price, expected in [
            (per_share / 1.5, "BUY"),
            (per_share, "HOLD"),
            (per_share * 1.5, "SELL"),
        ]:
            priced = copy.deepcopy(data)
            priced["current_share_price"] = price
            report = InvestmentBankingAgent().run(priced)[
                "investment_research_report"
            ]
            self.assertEqual(report["recommendation"], expected)
            self.assertEqual(report["recommendation_basis"], "implied_upside")
            self.assertIsNotNone(report["implied_upside"])

    def test_recommendation_fallback_without_price(self):
        report = InvestmentBankingAgent().run(base_input())[
            "investment_research_report"
        ]
        self.assertEqual(report["recommendation_basis"], "fundamentals_heuristic")
        self.assertIsNone(report["implied_upside"])

    def test_invalid_cash_and_price_rejected(self):
        for key, value in [("cash", -1.0), ("current_share_price", 0.0)]:
            data = base_input()
            data[key] = value
            with self.assertRaises(ValueError, msg=key):
                FinancialModel(data)


class ComparableValuationTests(unittest.TestCase):
    def _engine(self, comparables):
        forecast = {
            "year_1_to_5": {
                "revenue": [500.0] * 5,
                "ebitda": [100.0] * 5,
                "free_cash_flow": [100.0] * 5,
            }
        }
        return ValuationEngine(
            forecast=forecast,
            assumptions={"discount_rate": 0.10, "terminal_growth_rate": 0.025},
            debt=200.0,
            cash=50.0,
            shares_outstanding=50.0,
            historical_ebitda=[100.0],
            historical_net_income=[50.0],
            comparables=comparables,
        )

    def test_comps_implied_valuation_and_football_field(self):
        engine = self._engine(
            [
                {"ev_ebitda": 10.0, "pe_ratio": 20.0},
                {"ev_ebitda": 12.0, "pe_ratio": 22.0},
            ]
        )
        comps = engine.calculate_comparable_valuation()
        # Median EV/EBITDA 11x * 100 = 1100 EV; equity 1100-150=950; /50=19
        self.assertEqual(comps["ev_ebitda_implied"]["per_share_value"], 19.0)
        # Median P/E 21x * 50 = 1050 equity; /50 = 21
        self.assertEqual(comps["pe_implied"]["per_share_value"], 21.0)
        field = comps["football_field"]
        self.assertLessEqual(field["per_share_low"], 19.0)
        self.assertGreaterEqual(field["per_share_high"], 21.0)
        self.assertIsNotNone(comps["dcf_vs_comps_gap"])

    def test_non_positive_peers_filtered_and_counted(self):
        engine = self._engine(
            [
                {"enterprise_value": 1000.0, "ebitda": -50.0,
                 "market_cap": 800.0, "net_income": -10.0},
                {"ev_ebitda": -3.0, "pe_ratio": 0.0},
                {"ev_ebitda": 10.0, "pe_ratio": 20.0},
            ]
        )
        multiples = engine.calculate_multiples()
        self.assertEqual(multiples["ev_ebitda"], 10.0)
        self.assertEqual(multiples["pe_ratio"], 20.0)
        self.assertEqual(multiples["peers_used_ev_ebitda"], 1)
        self.assertEqual(multiples["peers_skipped"], 2)

    def test_no_comps_falls_back_to_dcf_implied(self):
        engine = self._engine([])
        multiples = engine.calculate_multiples()
        self.assertEqual(multiples["ev_ebitda_source"], "dcf_implied")
        comps = engine.calculate_comparable_valuation()
        self.assertIsNone(comps["ev_ebitda_implied"])
        self.assertIsNone(comps["dcf_vs_comps_gap"])
        self.assertEqual(
            comps["football_field"]["per_share_low"],
            comps["football_field"]["per_share_high"],
        )


class SensitivityScenarioTests(unittest.TestCase):
    def test_sensitivity_centre_matches_base_dcf(self):
        output = InvestmentBankingAgent().run(base_input())
        sensitivity = output["sensitivity_analysis"]
        centre_row = sensitivity["rows"][2]
        self.assertEqual(centre_row["discount_rate"], 0.10)
        self.assertEqual(
            centre_row["per_share_values"][2],
            output["valuation"]["per_share_value"],
        )
        # Lower discount rate -> higher value; higher terminal growth -> higher.
        self.assertGreater(
            sensitivity["rows"][0]["per_share_values"][2],
            sensitivity["rows"][-1]["per_share_values"][2],
        )
        self.assertGreater(
            centre_row["per_share_values"][-1], centre_row["per_share_values"][0]
        )

    def test_scenarios_ordered_and_base_matches_dcf(self):
        output = InvestmentBankingAgent().run(base_input())
        scenarios = output["scenario_analysis"]
        self.assertLess(
            scenarios["bear"]["per_share_value"],
            scenarios["base"]["per_share_value"],
        )
        self.assertLess(
            scenarios["base"]["per_share_value"],
            scenarios["bull"]["per_share_value"],
        )
        self.assertEqual(
            scenarios["base"]["per_share_value"],
            output["valuation"]["per_share_value"],
        )

    def test_custom_scenario_deltas(self):
        data = base_input()
        data["scenarios"] = {"bear": {"revenue_growth_delta": -0.10}}
        output = InvestmentBankingAgent().run(data)
        self.assertEqual(
            output["scenario_analysis"]["bear"]["deltas"][
                "revenue_growth_delta"
            ],
            -0.10,
        )
        with self.assertRaises(ValueError):
            bad = base_input()
            bad["scenarios"] = {"moon": {}}
            FinancialModel(bad)


class ValidationTests(unittest.TestCase):
    def test_empty_company_name_rejected(self):
        data = base_input()
        data["company_name"] = "  "
        with self.assertRaises(ValueError):
            FinancialModel(data)

    def test_invalid_comparables_rejected(self):
        for comparables in ["not-a-list", ["not-a-dict"], [{"ebitda": "abc"}]]:
            data = base_input()
            data["comparables"] = comparables
            with self.assertRaises(ValueError, msg=str(comparables)):
                FinancialModel(data)

    def test_report_conclusion_distinct_from_summary(self):
        report = InvestmentBankingAgent().run(base_input())[
            "investment_research_report"
        ]
        self.assertNotEqual(
            report["valuation_summary"], report["valuation_conclusion"]
        )


class CliTests(unittest.TestCase):
    def _run_cli(self, args, stdin=""):
        return subprocess.run(
            [sys.executable, "-m", "investment_banking_agent"] + args,
            input=stdin,
            capture_output=True,
            text=True,
        )

    def test_cli_output_option_and_newline(self):
        with tempfile.TemporaryDirectory() as tmp:
            input_path = os.path.join(tmp, "in.json")
            output_path = os.path.join(tmp, "out.json")
            with open(input_path, "w", encoding="utf-8") as file:
                json.dump(base_input(), file)
            result = self._run_cli([input_path, "--output", output_path])
            self.assertEqual(result.returncode, 0, result.stderr)
            with open(output_path, encoding="utf-8") as file:
                rendered = file.read()
            self.assertTrue(rendered.endswith("\n"))
            self.assertIn("valuation", json.loads(rendered))

    def test_cli_rejects_extra_args(self):
        result = self._run_cli(["a.json", "b.json"])
        self.assertNotEqual(result.returncode, 0)

    def test_cli_stdin(self):
        result = self._run_cli([], stdin=json.dumps(base_input()))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.endswith("\n"))


if __name__ == "__main__":
    unittest.main()

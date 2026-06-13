import json
import unittest

from investment_banking_agent import (
    FinancialModel,
    ForecastingEngine,
    InvestmentBankingAgent,
    generate_json_output,
    generate_research_and_valuation,
)


class CoreWorkflowTests(unittest.TestCase):
    def sample_input(self):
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

    def test_forecasting_correctness(self):
        model = FinancialModel(self.sample_input())
        forecast = ForecastingEngine(model).build_forecast()
        bucket = forecast["year_1_to_5"]

        self.assertEqual(bucket["revenue"], [133.1, 146.41, 161.05, 177.16, 194.87])
        self.assertEqual(bucket["ebitda"], [26.62, 29.28, 32.21, 35.43, 38.97])
        self.assertEqual(bucket["free_cash_flow"], [6.66, 7.32, 8.05, 8.86, 9.74])

    def test_agent_workflow_integrity(self):
        output = InvestmentBankingAgent().run(self.sample_input())

        self.assertEqual(output["agent_metadata"]["workflow_status"], "complete")
        self.assertIn("forecast", output)
        self.assertIn("valuation", output)
        self.assertIn("multiples", output)
        self.assertIn("investment_research_report", output)
        self.assertIn(
            output["investment_research_report"]["recommendation"],
            {"BUY", "HOLD", "SELL"},
        )

    def test_core_facade_and_json_output(self):
        output = generate_research_and_valuation(self.sample_input())
        decoded = json.loads(generate_json_output(self.sample_input()))

        self.assertEqual(
            decoded["forecast"]["year_1_to_5"]["revenue"],
            output["forecast"]["year_1_to_5"]["revenue"],
        )


if __name__ == "__main__":
    unittest.main()

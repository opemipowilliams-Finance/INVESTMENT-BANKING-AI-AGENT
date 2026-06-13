import unittest

from investment_banking_agent import ValuationEngine


class ValuationEngineTests(unittest.TestCase):
    def test_dcf_outputs(self):
        forecast = {
            "year_1_to_5": {
                "revenue": [500.0, 525.0, 551.25, 578.81, 607.75],
                "ebitda": [100.0, 105.0, 110.25, 115.76, 121.55],
                "free_cash_flow": [100.0, 100.0, 100.0, 100.0, 100.0],
            }
        }
        assumptions = {"discount_rate": 0.10, "terminal_growth_rate": 0.025}
        engine = ValuationEngine(
            forecast=forecast,
            assumptions=assumptions,
            debt=200.0,
            shares_outstanding=50.0,
            historical_ebitda=[100.0],
            historical_net_income=[50.0],
        )

        valuation = engine.calculate_dcf()

        self.assertEqual(valuation["terminal_value"], 1366.67)
        self.assertEqual(valuation["enterprise_value"], 1227.67)
        self.assertEqual(valuation["equity_value"], 1027.67)
        self.assertEqual(valuation["per_share_value"], 20.55)

    def test_peer_multiples_use_median(self):
        forecast = {
            "year_1_to_5": {
                "revenue": [100.0, 105.0, 110.25, 115.76, 121.55],
                "ebitda": [20.0, 21.0, 22.05, 23.15, 24.31],
                "free_cash_flow": [5.0, 5.25, 5.51, 5.79, 6.08],
            }
        }
        assumptions = {"discount_rate": 0.10, "terminal_growth_rate": 0.025}
        engine = ValuationEngine(
            forecast=forecast,
            assumptions=assumptions,
            debt=10.0,
            shares_outstanding=5.0,
            historical_ebitda=[24.0],
            historical_net_income=[8.0],
            comparables=[
                {"ev_ebitda": 8.0, "pe_ratio": 14.0},
                {
                    "enterprise_value": 270.0,
                    "ebitda": 30.0,
                    "market_cap": 180.0,
                    "net_income": 12.0,
                },
                {"ev_ebitda": 10.0, "pe_ratio": 18.0},
            ],
        )

        engine.calculate_dcf()
        multiples = engine.calculate_multiples()

        self.assertEqual(multiples["ev_ebitda"], 9.0)
        self.assertEqual(multiples["pe_ratio"], 15.0)


if __name__ == "__main__":
    unittest.main()

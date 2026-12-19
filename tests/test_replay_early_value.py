"""V5.5.24-r11 历史截点、压力、边界和反例。"""

import unittest
from copy import deepcopy

from scripts.replay_early_value import evaluate, read_yaml


class EarlyValueTests(unittest.TestCase):
    def setUp(self):
        self.rules = read_yaml("../archive/templates/V5.5.24-r11-policy-snapshot/config/template-version.yaml")["rules"]
        self.china, self.poly, self.now_china, self.now_poly = read_yaml("early-value-cases.yaml")["cases"]

    def run_case(self, case, idx=-1):
        return evaluate(case, case["quotes"][idx], self.rules)

    def test_profit_warning_turns_a_previously_qualifying_quote_into_a_wait(self):
        earlier, later = [self.run_case(self.china, i) for i in (1, 2)]
        self.assertEqual(earlier["market"], later["market"])
        self.assertAlmostEqual(earlier["cash"], 11.38886)
        self.assertAlmostEqual(later["cash"], 10.03374, places=5)
        self.assertFalse(earlier["blockers"])
        self.assertEqual(later["blockers"], ["经营现金回报"])
        self.assertFalse(self.run_case(self.china, 3)["blockers"])

    def test_forecast_loss_stops_automatic_valuation_only_after_release(self):
        self.china["warning_floor"] = -1
        self.assertFalse(self.run_case(self.china, 1)["blockers"])
        with self.assertRaisesRegex(ValueError, "预告低端"):
            self.run_case(self.china, 2)

    def test_legacy_financial_filters_still_report_their_own_decisions(self):
        self.assertIn("审慎即时现金压力", self.run_case(self.china, 3)["regular_blockers"])
        self.assertIn("TTM盈利收益率", self.run_case(self.poly, 2)["regular_blockers"])
        self.assertEqual([], self.run_case(self.now_poly)["regular_blockers"])

    def test_cannot_use_later_financials(self):
        with self.assertRaisesRegex(ValueError, "晚于"):
            evaluate(self.now_poly, self.poly["quotes"][2], self.rules)

    def test_ex_dividend_and_renewal_cost_are_separate(self):
        row = self.run_case(self.poly)
        self.assertAlmostEqual(row["capital"], 53.24933)
        self.assertAlmostEqual(row["liquid"], 33.48933)
        self.assertAlmostEqual(row["retention"], 5.27804)
        self.assertAlmostEqual(row["stress_cash"], 8.46191, places=5)
        self.assertGreater(row["income_gap"], 0)
        self.assertFalse(row["blockers"])
        self.assertFalse(self.run_case(self.poly, 0)["blockers"])

    def test_current_margin_is_sensitive_to_further_unusable_cash(self):
        self.assertFalse(self.run_case(self.now_china)["blockers"])
        stressed = deepcopy(self.now_china)
        stressed["reserves"]["blocked"] = 1.2
        self.assertIn("经营现金回报", self.run_case(stressed)["blockers"])

    def test_term_deposits_cannot_meet_immediate_obligations(self):
        self.now_poly["timed"] = 40
        self.assertIn("三年压力", self.run_case(self.now_poly)["blockers"])

    def test_net_cash_above_market_cannot_give_negative_valuation(self):
        self.now_poly["broad_net_cash"] = 250
        result = self.run_case(self.now_poly)
        self.assertIsNone(result["cash_return"])
        self.assertIn("资产专项", result["blockers"])

    def test_personal_tax_does_not_increase_company_retention(self):
        before = evaluate(self.poly, self.poly["quotes"][-1], self.rules, tax=0)
        after = self.run_case(self.poly)
        self.assertGreater(before["yield_net"], after["yield_net"])
        self.assertEqual(before["balances"], after["balances"])

import csv
import unittest

from scripts.replay_holdings_2026 import CONFIG, after, metrics, read_yaml, rolling


class CrossCompanyReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = read_yaml("holdings-replay-2026.yaml")
        cls.rules = read_yaml("../archive/templates/V5.5.24-r11-policy-snapshot/config/template-version.yaml")["rules"]

    def test_release_precedes_quote_and_annual_is_not_annualised_twice(self):
        pou, _, dpc = self.cases["special"]
        self.assertAlmostEqual(rolling(dpc["profit"]), 1.41932)
        self.assertLess(metrics(pou, pou["quotes"][1], self.rules, special=True)["A"], 0)
        with self.assertRaisesRegex(ValueError, "晚于"):
            metrics(dpc, pou["quotes"][1], self.rules, special=True)

    def test_hong_kong_connect_dividend_currency(self):
        beer = self.cases["cases"][1]
        quote = beer["quotes"][1]
        row = metrics(beer, quote, self.rules)
        self.assertAlmostEqual(row["net_yield"], 1.88 / (39.6 * .85634))
        self.assertLess(row["L"], 0)

    def test_market_filter_and_cash_sensitivity_are_independent(self):
        food = self.cases["cases"][0]
        prior, now = [metrics(food, q, self.rules) for q in food["quotes"]]
        self.assertEqual(prior["early"], [])
        self.assertEqual(now["early"], ["波幅复核"])
        self.assertGreater(now["R"], now["ex_wc"])
        self.assertGreater(now["ex_wc"], .10)

    def test_ex_date_buy_has_no_dividend_and_missed_trade_is_not_backfilled(self):
        rows = [{"date": "2026-06-15", "00506": "4"}, {"date": "2026-12-18", "00506": "3.9"}]
        from unittest.mock import patch
        with patch.dict("scripts.replay_holdings_2026.OPEN", {("00506", "2026-06-15"): 4}):
            _, _, gain, drawdown = after(rows, "00506", "2026-06-12")
            self.assertAlmostEqual(gain, -.025)
            self.assertAlmostEqual(drawdown, -.025)
        with self.assertRaises(KeyError):
            after(rows, "00506", "2026-03-09")

    def test_realised_path_is_separate_for_later_addition(self):
        with (CONFIG / "holdings-outcomes-2026.csv").open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        early = after(rows, "00506", "2026-03-09")
        later = after(rows, "00506", "2026-10-30")
        self.assertAlmostEqual(early[2], (3.9 + .177 * .8) / 4 - 1)
        self.assertAlmostEqual(later[2], 3.9 / 3.81 - 1)
        self.assertAlmostEqual(early[3], -.206, places=4)

"""历史截点、现金不重复入账、跨户和反事实回归。"""
import unittest
from datetime import timedelta

from scripts.replay_decisions import account_action, assess, durability, exit_days, read_yaml, replay


class ReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = read_yaml("../archive/templates/V5.5.24-r12-policy-snapshot/config/template-version.yaml")["rules"]
        cls.rows = {(c["symbol"], q[0].strftime("%m%d-%H%M")): (c, p, q, r)
                    for c, p, q, r in replay()}

    def test_coverage_and_time(self):
        self.assertEqual(len({s for s, _ in self.rows}), 8)
        self.assertEqual(sum(s == "00696" and day.startswith("09") and day.endswith("0930")
                             for s, day in self.rows), 7)
        c, p, q, _ = self.rows["02669", "0128-0930"]
        with self.assertRaises(ValueError):
            assess(dict(c, latest_input=q[0]+timedelta(seconds=1)), p, q, self.rules)
        self.assertGreater(self.rows["02669", "0127-1600"][3]["R"], .1)
        self.assertLess(self.rows["02669", "0127-1726"][3]["R"], .1)

    def test_debt_not_a_function_of_quote(self):
        c, p, q, r = self.rows["00696", "1026-0930"]
        cheaper = assess(c, p, [q[0], q[1]/2, *q[2:]], self.rules)
        self.assertGreater(r["old_min"], r["old_max"])
        self.assertGreater(cheaper["debt"], r["debt"])
        self.assertAlmostEqual(cheaper["cover"], 4.37, 2)
        self.assertEqual(cheaper["residual"], r["residual"])
        deficit = assess(c, dict(p, financing_due=[50]), q, self.rules)
        self.assertFalse(deficit["regular_numeric"])
        self.assertIn("偿付", deficit["blockers"])
        self.assertEqual(deficit["K"], r["K"])

    def test_coverage_boundary_includes_fixed_renewal(self):
        policy = read_yaml("template-version.yaml")["rules"]
        for key in [("06049", "0302-0930"), ("00506", "1030-0930")]:
            c, p, _, r = self.rows[key]
            facts = durability(c, p, r, policy)
            b = c["renewal_per_year"]
            n = policy["early_value"]["stress_years"]
            last = facts["after_capex"] * (1 - facts["annual_decline"]) ** n - b
            self.assertAlmostEqual(last, c["company_dividend"])
            self.assertAlmostEqual(facts["stress_cover"], r["year3"])
            with self.assertRaises(ValueError):
                durability(dict(c, company_dividend=0), p, r, policy)

    def test_payment_and_release_stress(self):
        c, p, q, r = self.rows["00506", "0309-0930"]
        self.assertAlmostEqual(r["A"]-r["normal"], c["working_release"])
        self.assertAlmostEqual(r["K"]-r["peak_L"], p["peak_reserve"])
        self.assertTrue(r["new_pause"])
        self.assertLess(r["peak_K_M"], .2)
        self.assertLess(self.rows["06049", "0302-0930"][3]["peak_K_M"], .2)
        self.assertIn("经营回报", self.rows["00168", "1026-0930"][3]["blockers"])

    def test_expansion_requires_cash_and_can_fail_even_if_cheaper(self):
        c, p, q, r = self.rows["01405", "0514-0930"]
        self.assertTrue(r["add_freeze"])
        self.assertLess(r["A"], 0)
        self.assertGreater(r["residual"], 0)
        self.assertLess(r["lower_after_due"], 0)
        stress = assess(c, dict(p, negative_years=2, due=[10]), [q[0], 20, *q[2:]], self.rules)
        self.assertEqual(set(stress["blockers"]), {"资金", "同店"})

    def test_transfer_and_missing_accounts(self):
        self.assertEqual(account_action([150, 0], [0, 150], complete=True), "无净变化")
        self.assertEqual(account_action([10], [20], complete=True, split=2), "无净变化")
        self.assertEqual(account_action([0], [20], complete=False), "待核")
        self.assertEqual(account_action([20], [None], complete=True), "待核")
        self.assertEqual(account_action([2, 3], [0, 7], complete=True), "追加")
        self.assertEqual(exit_days(2, 35.78), 3)
        with self.assertRaises(ValueError):
            exit_days(2, 0)

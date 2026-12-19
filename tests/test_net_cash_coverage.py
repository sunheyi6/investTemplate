import unittest
from decimal import Decimal

from scripts.net_cash_coverage import project


class NetCashCoverageTests(unittest.TestCase):
    def test_dividends_reduce_accumulation_and_touch_counts(self):
        series, first = project(100, 50, 15, 5, 0)
        self.assertEqual((series[3], series[5], first), (80, 100, 5))
        self.assertEqual(project(100, 100, 1, 5, 0)[1], 0)
        self.assertIsNone(project(100, 50, 5, 5, 0)[1])

    def test_first_year_pressure_and_finite_decline(self):
        series, first = project(157.32365, 95.46527, 15.18504, 0, 0.1, 12, 3)
        self.assertEqual(series[1], Decimal("109.131806"))
        self.assertEqual(first, 6)
        self.assertEqual(project(157.32365, 95.46527, 7.59252, 0, 0.1, 12, 3)[1], 11)
        self.assertLess(project(157.32365, 95.46527, 15.18504, 0, 0.1)[0][5], series[5])

    def test_first_crossing_survives_a_later_drop(self):
        series, first = project(100, 99, 10, 4, 0.5)
        self.assertLess(series[-1], 100)
        self.assertEqual(first, 1)

    def test_invalid_inputs(self):
        for args in [(0, 5, 1, 1, 0), (10, 5, -1, 1, 0), (10, 5, 1, 1, 1.5)]:
            with self.assertRaises(ValueError):
                project(*args)

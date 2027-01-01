"""Run with: python -m unittest discover tests"""
import math
import os
import sys
import unittest

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from marketlib import analytics as an  # noqa: E402


def fut(rows, date="2026-12-10"):
    return pd.DataFrame([{"date": date, "type": "STF", "symbol": "ABC", "expiry": e, "strike": np.nan, "side": None,
                          "close": c, "prev": p, "spot": c, "oi": oi, "doi": d, "vol": 1, "lot": 50}
                         for e, c, p, oi, d in rows])


class Buildup(unittest.TestCase):
    def test_four_quadrants(self):
        self.assertEqual(an.classify(1, 1), "Long build-up")
        self.assertEqual(an.classify(-1, 1), "Short build-up")
        self.assertEqual(an.classify(1, -1), "Short covering")
        self.assertEqual(an.classify(-1, -1), "Long unwinding")

    def test_missing_flat_and_extreme_are_not_signals(self):
        self.assertEqual(an.classify(math.nan, 1), "No data")
        self.assertEqual(an.classify(None, 1), "No data")
        self.assertEqual(an.classify(0, 5), "Unchanged")
        self.assertEqual(an.classify(-94.7, 1604), "Verify")

    def test_near_month_is_not_distorted_by_far_months(self):
        r = an.futures_screen(fut([("2026-12-29", 102, 100, 900, -100), ("2027-01-25", 103, 101, 500, 300)])).iloc[0]
        self.assertEqual((r.signal, r.signal_all, r.signal_use), ("Short covering", "Long build-up", "Short covering"))
        self.assertAlmostEqual(r.oi_chg, -10)

    def test_rollover_week_uses_all_expiries(self):
        r = an.futures_screen(fut([("2026-12-29", 102, 100, 400, -500), ("2027-01-25", 103, 101, 900, 600)],
                                  date="2026-12-24")).iloc[0]
        self.assertEqual((r.signal, r.signal_use, r.roll), ("Short covering", "Long build-up", 1))

    def test_contract_expiring_today_is_not_the_near_month(self):
        r = an.futures_screen(fut([("2026-12-29", 102, 100, 1, -500), ("2027-01-25", 103, 101, 900, 100)],
                                  date="2026-12-29")).iloc[0]
        self.assertEqual(r.expiry, "2027-01-25")


class Options(unittest.TestCase):
    def test_implied_vol_recovers_input(self):
        k, call = np.array([24000., 25000, 26000, 24000, 25000, 26000]), np.array([True] * 3 + [False] * 3)
        px = an.black76(25100, k, 20 / 365, 0.14, call)
        np.testing.assert_allclose(an.implied_vol(px, 25100, k, 20 / 365, call), 14, atol=0.01)

    def test_black76_known_value(self):
        # at the money, zero rate: F * (2N(sd/2) - 1); 100 at 20% for one year = 7.9656
        self.assertAlmostEqual(float(an.black76(100, np.array([100.]), 1, 0.2, np.array([True]), 0)[0]), 7.9656, 3)

    def test_no_vol_on_expiry_or_below_intrinsic(self):
        self.assertTrue(np.isnan(an.implied_vol([10], 100, [100], 0, [True])).all())
        self.assertTrue(np.isnan(an.implied_vol([1], 110, [100], 0.1, [True])).all())

    def test_max_pain(self):
        self.assertEqual(an.max_pain([90, 100, 110], [0, 10, 50], [50, 10, 0]), 100)
        self.assertTrue(math.isnan(an.max_pain([90, 100], [0, 0], [0, 0])))

    def test_summary(self):
        legs = pd.DataFrame([{"strike": k, "side": s, "oi": oi, "doi": 5, "vol": 10, "close": c, "prev": c + 1}
                             for k, s, oi, c in [(90, "CE", 1, 11), (100, "CE", 2, 3), (110, "CE", 9, 1),
                                                 (90, "PE", 8, 1), (100, "PE", 2, 3), (110, "PE", 1, 11)]])
        h, rows = an.chain_summary(legs, 101, "2026-12-01", "2026-12-29", band=0.2)
        self.assertAlmostEqual(h["pcr"], 11 / 12)
        self.assertEqual((h["support"], h["resistance"], h["atm"], len(rows)), (90, 110, 100, 3))

    def test_leg_action(self):
        self.assertEqual([an.leg_action(5, 9, 10), an.leg_action(5, 11, 10), an.leg_action(-5, 11, 10),
                          an.leg_action(-5, 9, 10), an.leg_action(0, 9, 10)],
                         ["Writing", "Buying", "Short covering", "Unwinding", ""])


class Prices(unittest.TestCase):
    def setUp(self):
        c = pd.Series(np.linspace(100, 160, 60))
        self.p = pd.DataFrame({"date": pd.bdate_range("2026-01-05", periods=60).strftime("%Y-%m-%d"),
                               "open": c, "high": c + 1, "low": c - 1, "close": c})

    def test_indicators(self):
        d = an.indicators(self.p)
        self.assertEqual(d["rsi"].iloc[-1], 100)
        self.assertTrue(d["ema200"].isna().all())  # too little history stays empty
        self.assertTrue(d["ema20"].iloc[18:20].isna().tolist() == [True, False])
        self.assertLess(abs(d["atr"].iloc[-1] - 2.017), 0.05)

    def test_weekly(self):
        w = an.weekly(self.p)
        self.assertEqual(len(w), 12)
        self.assertEqual((w.open[0], w.close[0]), (self.p.open[0], self.p.close[4]))

    def test_pivots(self):
        p = an.pivots(110, 90, 100)
        self.assertEqual((p["pivot"], p["r1"], p["s1"], p["r2"], p["s2"]), (100, 110, 90, 120, 80))
        self.assertIsNone(an.pivots(math.nan, 90, 100))


class Score(unittest.TestCase):
    def test_missing_is_never_a_signal(self):
        self.assertIsNone(an.vote(math.nan, lambda x: x > 0, lambda x: x < 0))
        s = an.score([("Price trend", "a", None, ""), ("Price trend", "b", 1, "")])
        self.assertEqual((s["bull"], s["bear"], s["missing"], s["bias"]), (15, 0, 85, "Not enough data"))

    def test_points_total_100(self):
        s = an.score([(c, "x", v, "") for c, v in zip(an.WEIGHTS, (1, 1, 0, -1, None))])
        self.assertAlmostEqual(s["bull"] + s["bear"] + s["neutral"] + s["missing"], 100)
        self.assertEqual(s["bias"], "Bullish")


if __name__ == "__main__":
    unittest.main()

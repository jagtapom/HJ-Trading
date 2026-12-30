"""Exit handling in the backtest: signals are forced so only the exit logic is under test."""
import unittest
from unittest.mock import patch
import pandas as pd
from desk.analysis import backtest
from desk.core.risk import Limits

DAY = "2026-12-30"


def day(bars, start="10:00"):
    """bars: list of (open, high, low, close); first bar is the signal candle."""
    idx = pd.date_range(f"{DAY} {start}", periods=len(bars), freq="5min")
    return pd.DataFrame(bars, columns=["open", "high", "low", "close"], index=idx).assign(volume=1000.0)


def trade(df, side=1, atr=1.0):
    sig = pd.DataFrame({"side": [side], "atr": [atr]}, index=df.index[:1])
    with patch.object(backtest, "market", return_value=None), patch.object(backtest, "signals", return_value=sig):
        c = backtest.candidates({"A": df}, None, None, {"A": "x"})
    return c, backtest.run(c)


FLAT = (100, 100.2, 99.8, 100)


class ExitTests(unittest.TestCase):
    # entry = next open 100, stop 100 - 1.5 = 98.5, target 100 + 3.75 = 103.75
    def test_stop_hit(self):
        c, t = trade(day([FLAT, FLAT, (99.8, 99.9, 98.0, 98.2), FLAT]))
        self.assertEqual((c[0][8], c[0][9]), (98.5, "stop"))
        self.assertLess(t.net_pnl.iloc[0], 0)

    def test_stop_and_target_in_same_candle_counts_as_stop(self):
        c, _ = trade(day([FLAT, FLAT, (100, 104.5, 98.0, 103)]))
        self.assertEqual((c[0][8], c[0][9]), (98.5, "stop"))

    def test_gap_through_stop_exits_at_open(self):
        c, _ = trade(day([FLAT, FLAT, (97.0, 97.5, 96.5, 97.2)]))
        self.assertEqual((c[0][8], c[0][9]), (97.0, "stop"))

    def test_target_hit(self):
        c, t = trade(day([FLAT, FLAT, (100, 104.0, 99.9, 103.9)]))
        self.assertEqual((c[0][8], c[0][9]), (103.75, "target"))
        self.assertGreater(t.net_pnl.iloc[0], 0)

    def test_three_pm_exit_at_that_candles_open(self):
        c, _ = trade(day([FLAT, FLAT, FLAT, (100.6, 101, 100.4, 100.8), FLAT], start="14:45"))
        self.assertEqual(c[0][1], pd.Timestamp(f"{DAY} 15:00"))
        self.assertEqual((c[0][8], c[0][9]), (100.6, "time"))

    def test_no_exit_trigger_uses_last_close(self):
        c, _ = trade(day([FLAT, FLAT, (100, 100.5, 99.9, 100.3)]))
        self.assertEqual((c[0][8], c[0][9]), (100.3, "day close"))

    def test_short_stop_and_target(self):
        # short: entry 100, stop 101.5, target 96.25
        c, _ = trade(day([FLAT, FLAT, (100, 100.1, 96.0, 96.5)]), side=-1)
        self.assertEqual((c[0][8], c[0][9]), (96.25, "target"))
        c, _ = trade(day([FLAT, FLAT, (100, 102.0, 99.9, 101.8)]), side=-1)
        self.assertEqual((c[0][8], c[0][9]), (101.5, "stop"))
        c, _ = trade(day([FLAT, FLAT, (103.0, 103.5, 102.5, 103)]), side=-1)          # gap up through stop
        self.assertEqual((c[0][8], c[0][9]), (103.0, "stop"))

    def test_no_later_candle_means_no_trade(self):
        c, t = trade(day([FLAT]))
        self.assertEqual((c, len(t)), ([], 0))

    def test_signal_does_not_carry_to_next_day(self):
        df = pd.concat([day([FLAT], start="15:25"), day([FLAT, FLAT]).set_axis(
            pd.date_range("2026-12-31 09:15", periods=2, freq="5min"))])
        c, _ = trade(df)
        self.assertEqual(c, [])

    def test_costs_deducted_exactly(self):
        lim = Limits()
        _, t = trade(day([FLAT, FLAT, (100, 104.0, 99.9, 103.9)]))
        r = t.iloc[0]
        self.assertAlmostEqual(r.net_pnl, round(r.qty*(103.75 - 100 - 100*(lim.cost_pct + lim.slippage_pct)), 2))


if __name__ == "__main__":
    unittest.main()

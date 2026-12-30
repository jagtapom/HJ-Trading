import unittest
from unittest.mock import patch
import pandas as pd
from desk.analysis import backtest

class TradePathTest(unittest.TestCase):
    def test_forced_signal_becomes_a_costed_trade(self):
        idx = pd.date_range("2026-12-30 10:00", periods=4, freq="5min")
        df = pd.DataFrame({"open": [100, 100, 100, 100], "high": [101, 101, 110, 101],
                           "low": [99, 99, 99.5, 99], "close": [100, 100, 108, 100]}, index=idx)
        sig = pd.DataFrame({"side": [1], "atr": [1.0]}, index=idx[:1])
        with patch.object(backtest, "market", return_value=None), \
             patch.object(backtest, "signals", return_value=sig):
            t = backtest.run(backtest.candidates({"A": df}, None, None, {"A": "x"}))
        self.assertEqual(len(t), 1)
        self.assertEqual(t.exit.iloc[0], 103.75)          # target = 2.5 x 1.5 ATR
        self.assertLess(t.net_pnl.iloc[0], t.qty.iloc[0]*3.75)   # costs deducted

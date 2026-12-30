import unittest
from math import exp
import numpy as np, pandas as pd
from desk.analysis import backtest, strategy
from desk.options import pricing as options

def candles(seed, base):
    rng = np.random.default_rng(seed)
    idx = pd.DatetimeIndex([t for d in pd.bdate_range("2026-01-05", periods=60)
                            for t in pd.date_range(d + pd.Timedelta("09:15:00"), periods=75, freq="5min")])
    c = base*np.exp(np.cumsum(rng.normal(0, .0012, len(idx))))
    o = np.r_[base, c[:-1]]
    return pd.DataFrame({"open": o, "high": np.maximum(o, c)*1.0005, "low": np.minimum(o, c)*0.9995,
                         "close": c, "volume": rng.lognormal(8, .7, len(idx))}, index=idx)

class SystemTests(unittest.TestCase):
    def test_no_lookahead(self):
        df = candles(1, 800)
        full, part = strategy.features(df), strategy.features(df.iloc[:2000])
        pd.testing.assert_frame_equal(full.iloc[:2000][["trend","rsi","vwap","atr","pdh","orh"]].iloc[100:],
                                      part[["trend","rsi","vwap","atr","pdh","orh"]].iloc[100:])
    def test_backtest_smoke(self):
        """Random data: the pipeline runs end to end. Limits are checked in test_limits.py."""
        frames = {f"S{i}": candles(i, 500) for i in range(5)}
        vix = candles(9, 12); vix["close"] = 12.0
        t = backtest.run(backtest.candidates(frames, candles(7, 25000), vix, {s: s for s in frames}))
        self.assertIsNotNone(t)
    def test_put_call_parity(self):
        diff = options.price(25000, 25100, 7, .12, "CE") - options.price(25000, 25100, 7, .12, "PE")
        self.assertAlmostEqual(diff, 25000 - 25100*exp(-.065*7/365), places=6)

if __name__ == "__main__":
    unittest.main()

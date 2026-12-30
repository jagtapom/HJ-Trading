import tempfile, unittest
import numpy as np, pandas as pd
from desk.analysis import swing
from desk.options import chain
from desk.services import audit

class OptionAndSwingTests(unittest.TestCase):
    df = pd.DataFrame({"strike": [100, 110, 100, 110], "type": ["CE", "CE", "PE", "PE"],
                       "oi": [10, 50, 40, 10], "bid": [10, 5, 4, 9], "ask": [10.05, 6, 4.02, 9.05],
                       "delta": [.55, .45, -.45, -.55], "volume": [1, 1, 1, 0]})
    def test_chain_summary(self):
        s = chain.summary(self.df)
        self.assertEqual((s["pcr"], s["call_wall"], s["put_wall"]), (0.83, 110, 100))
        self.assertIn(s["max_pain"], (100, 110))
    def test_liquidity_filter(self):
        self.assertEqual(len(chain.liquid_strikes(self.df)), 2)
    def test_range_widens_with_time(self):
        self.assertGreater(chain.expected_range(25000, 12, 5)[1], chain.expected_range(25000, 12, 1)[1])
    def test_swing_and_audit(self):
        c = 100 + np.arange(200.0)
        f = pd.DataFrame({"open": c, "high": c+1, "low": c-1, "close": c, "volume": 1000.0},
                         index=pd.date_range("2026-01-01", periods=200))
        self.assertIsInstance(swing.backtest(f), list)
        with tempfile.TemporaryDirectory() as d:
            audit.log("x", path=d + "/a.jsonl")

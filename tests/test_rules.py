"""Entry rules and market filter on hand-made indicator values.

features() is replaced by the frame given, so each test controls every input the rules read.
A valid long and short must pass; breaking any one condition must reject.
"""
import unittest
from unittest.mock import patch
import pandas as pd
from desk.analysis import strategy

IDX = pd.DatetimeIndex(["2026-12-30 10:00", "2026-12-30 10:05"])
LONG = dict(close=[99.5, 101.0], orh=100.0, pdh=105.0, orl=95.0, pdl=94.0, vwap=100.0, trend=1.0,
            rsi=60.0, hist=0.5, vr=2.0, dopen=100.0, pdc=100.0, atr=1.0)
SHORT = dict(close=[95.5, 94.5], orh=100.0, pdh=105.0, orl=95.0, pdl=90.0, vwap=96.0, trend=-1.0,
             rsi=40.0, hist=-0.5, vr=2.0, dopen=100.0, pdc=100.0, atr=1.0)


def frame(base, idx=IDX, **change):
    return pd.DataFrame({**base, **change}, index=idx)


def run(f, state):
    with patch.object(strategy, "features", side_effect=lambda df: df.copy()):
        return strategy.signals(f, pd.Series(state, index=f.index))


class EntryRuleTests(unittest.TestCase):
    def test_valid_long(self):
        s = run(frame(LONG), 1)
        self.assertEqual(len(s), 1)
        r = s.iloc[0]
        self.assertEqual((s.index[0], r.side), (IDX[1], 1))
        self.assertAlmostEqual(r.stop, 101 - 1.5)
        self.assertAlmostEqual(r.target, 101 + 2.5*1.5)

    def test_valid_short(self):
        s = run(frame(SHORT), -1)
        self.assertEqual(len(s), 1)
        self.assertEqual(s.iloc[0].side, -1)
        self.assertAlmostEqual(s.iloc[0].stop, 94.5 + 1.5)
        self.assertAlmostEqual(s.iloc[0].target, 94.5 - 3.75)

    def test_breakout_of_previous_day_high_also_counts(self):
        self.assertEqual(len(run(frame(LONG, close=[104.5, 105.5], orh=90.0, vwap=104.0), 1)), 1)

    def test_long_rejected_when_one_condition_breaks(self):
        broken = {
            "RSI too high": dict(rsi=75.0), "RSI too low": dict(rsi=50.0),
            "volume below 1.5x": dict(vr=1.4), "15m trend down": dict(trend=-1.0),
            "flat 15m trend": dict(trend=0.0), "below VWAP": dict(vwap=102.0),
            "gap up over 1%": dict(dopen=101.5), "gap down over 1%": dict(dopen=98.5),
            "MACD histogram falling": dict(hist=-0.1), "no breakout (already above)": dict(close=[100.5, 101.0]),
            "missing volume average": dict(vr=float("nan")), "missing RSI": dict(rsi=float("nan")),
        }
        for name, change in broken.items():
            with self.subTest(name):
                self.assertTrue(run(frame(LONG, **change), 1).empty)

    def test_short_rejected_when_one_condition_breaks(self):
        broken = {"RSI too low": dict(rsi=25.0), "RSI too high": dict(rsi=50.0), "volume": dict(vr=1.0),
                  "trend up": dict(trend=1.0), "above VWAP": dict(vwap=94.0), "histogram rising": dict(hist=0.2),
                  "gap": dict(dopen=102.0)}
        for name, change in broken.items():
            with self.subTest(name):
                self.assertTrue(run(frame(SHORT, **change), -1).empty)

    def test_market_filter_must_agree(self):
        self.assertTrue(run(frame(LONG), 0).empty)
        self.assertTrue(run(frame(LONG), -1).empty)
        self.assertTrue(run(frame(SHORT), 1).empty)

    def test_near_misses_explain_failed_checks(self):
        with patch.object(strategy, "features", side_effect=lambda df: df.copy()):
            misses = strategy.near_misses(frame(LONG, vr=1.0), pd.Series(1.0, index=IDX))
        buy = next(r for r in misses if r["side"] == "BUY")
        self.assertIn("volume below threshold", buy["failed_checks"])
        self.assertLess(buy["passed"], buy["total"])

    def test_time_window(self):
        early = pd.DatetimeIndex(["2026-12-30 09:05", "2026-12-30 09:10"])     # closes 09:10 and 09:15: rejected
        late = pd.DatetimeIndex(["2026-12-30 15:15", "2026-12-30 15:20"])      # closes 15:20: rejected
        first = pd.DatetimeIndex(["2026-12-30 09:11", "2026-12-30 09:16"])     # closes 09:16: allowed
        last = pd.DatetimeIndex(["2026-12-30 15:05", "2026-12-30 15:10"])      # closes 15:15: allowed
        self.assertTrue(run(frame(LONG, idx=early), 1).empty)
        self.assertTrue(run(frame(LONG, idx=late), 1).empty)
        self.assertEqual(len(run(frame(LONG, idx=first), 1)), 1)
        self.assertEqual(len(run(frame(LONG, idx=last), 1)), 1)


def index_frames(n_close=101.0, vwap=100.0, trend=1.0, vix=13.0, vix_pdc=13.0, dopen=100.0,
                 day="2026-12-30"):
    idx = pd.DatetimeIndex([f"{day} 10:00"])
    n = pd.DataFrame({"close": n_close, "vwap": vwap, "trend": trend, "dopen": dopen, "pdc": 100.0}, index=idx)
    v = pd.DataFrame({"close": vix, "pdc": vix_pdc, "vwap": vix, "trend": 0.0, "dopen": vix, "pdc_": 0}, index=idx)
    return n, v


def market(n, v, events=()):
    with patch.object(strategy, "features", side_effect=lambda df: df.copy()), \
         patch.object(strategy.C, "EVENT_DAYS", set(events)):
        return int(strategy.market(n, v).iloc[-1])


class MarketFilterTests(unittest.TestCase):
    def test_long_and_short_allowed_when_calm(self):
        self.assertEqual(market(*index_frames()), 1)
        self.assertEqual(market(*index_frames(n_close=99.0, trend=-1.0)), -1)

    def test_price_and_trend_disagree(self):
        self.assertEqual(market(*index_frames(n_close=99.0, trend=1.0)), 0)
        self.assertEqual(market(*index_frames(trend=0.0)), 0)

    def test_vix_blocks(self):
        self.assertEqual(market(*index_frames(vix=20.5, vix_pdc=20.0)), 0)       # above 20
        self.assertEqual(market(*index_frames(vix=20.0, vix_pdc=20.0)), 1)       # exactly 20 allowed
        self.assertEqual(market(*index_frames(vix=14.5, vix_pdc=13.0)), 0)       # +11.5% jump
        self.assertEqual(market(*index_frames(vix=14.2, vix_pdc=13.0)), 1)       # +9.2% allowed

    def test_missing_vix_blocks(self):
        n, v = index_frames()
        v.index = v.index + pd.Timedelta(minutes=5)                              # no VIX at Nifty's time
        self.assertEqual(market(n, v), 0)

    def test_nifty_gap_blocks(self):
        self.assertEqual(market(*index_frames(dopen=101.5)), 0)
        self.assertEqual(market(*index_frames(dopen=98.9)), 0)

    def test_event_day_blocks(self):
        self.assertEqual(market(*index_frames(), events={"2026-12-30"}), 0)
        self.assertEqual(market(*index_frames(), events={"2026-12-31"}), 1)


if __name__ == "__main__":
    unittest.main()

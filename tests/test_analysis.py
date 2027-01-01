import os, tempfile, unittest
from unittest.mock import patch
import numpy as np, pandas as pd, requests
from desk.analysis import backtest, feedback, patterns, performance, regime, sentiment, swing
from desk.core.risk import Limits
from desk.data import news


def index(days=3, vix=13.0, vix_pdc=None, last_range=None):
    vix_pdc = vix if vix_pdc is None else vix_pdc
    idx = pd.DatetimeIndex([f"2026-12-{28+d} {t}" for d in range(days) for t in ("10:00", "11:00")])
    n = pd.DataFrame({"close": 100.0, "high": 101.0, "low": 99.0}, index=idx)
    if last_range: n.loc[n.index[-1], "high"] = 100 + last_range
    v = pd.DataFrame({"close": vix, "pdc": vix_pdc}, index=idx)
    return n, v


def label(n, v, state=0):
    with patch.object(regime, "features", side_effect=lambda df: df.copy()), \
         patch.object(regime, "market", return_value=pd.Series([state])):
        return regime.label(n, v)[0]


class RegimeTests(unittest.TestCase):
    def test_labels(self):
        self.assertEqual(label(*index(vix=21)), "Shock")
        self.assertEqual(label(*index(vix=14.5, vix_pdc=13)), "Shock")
        self.assertEqual(label(*index(vix=17)), "Volatile")
        self.assertEqual(label(*index(last_range=6)), "Volatile")
        self.assertEqual(label(*index(), state=1), "Trending")
        self.assertEqual(label(*index(), state=-1), "Trending")
        self.assertEqual(label(*index()), "Range")

    def test_only_shock_blocks(self):
        self.assertEqual([regime.blocks_trading(x) for x in regime.LABELS], [False, False, False, True])


class SwingTests(unittest.TestCase):
    def test_gap_rule(self):
        self.assertTrue(swing.gap_ok(100, 100.4, 1.0))
        self.assertFalse(swing.gap_ok(100, 100.6, 1.0))       # chasing a gap up
        self.assertFalse(swing.gap_ok(100, 98.5, 1.0))        # opens at the stop
        self.assertTrue(swing.gap_ok(100, 99.0, 1.0))

    def test_validate_split(self):
        res = [(pd.Timestamp("2026-01-01") + pd.Timedelta(days=i), 1.0 if i < 7 else -1.0) for i in range(10)]
        v = swing.validate(res)
        self.assertEqual((v["earlier"]["trades"], v["later"]["trades"]), (7, 3))
        self.assertEqual((v["earlier"]["avg_R"], v["later"]["avg_R"]), (1.0, -1.0))
        self.assertEqual(swing.validate([]), {"trades": 0})

    def test_idea_and_half_risk(self):
        last = pd.Series({"close": 100.0, "atr": 2.0})
        i = swing.idea("SBIN", "bank", last)
        self.assertEqual((i.entry, i.stop, i.target, i.group), (100.0, 97.0, 107.5, "bank"))
        self.assertEqual(swing.limits(Limits()).risk_per_trade, 0.005)

    def test_backtest_and_gap_skip(self):
        c = 100 + np.arange(200.0)
        f = pd.DataFrame({"open": c - 1, "high": c+1, "low": c-1, "close": c, "volume": 1000.0},
                         index=pd.date_range("2026-01-01", periods=200))
        f.loc[f.index[120], "volume"] = 5000.0
        with patch.object(swing, "features", side_effect=lambda df: df.assign(
                atr=1.0, setup=df.index == df.index[120])):
            self.assertEqual(len(swing.trades(f)), 1)
            gap = f.copy(); gap.loc[gap.index[121], "open"] = 225.0     # +4 vs close 220 with atr 1
            self.assertEqual(swing.trades(gap), [])


class SentimentTests(unittest.TestCase):
    def test_score(self):
        self.assertEqual(sentiment.score(["Sensex rally on strong inflows"]), 1.0)
        self.assertEqual(sentiment.score(["Markets crash as war fears rise"]), -1.0)
        self.assertEqual(sentiment.score(["Nifty ends flat"]), 0.0)

    def test_flows(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "f.csv")
            sentiment.add_flow("2026-12-29", -1000, 1500, p)
            sentiment.add_flow("2026-12-30", -2000, 500, p)
            sentiment.add_flow("2026-12-30", -3000, 500, p)        # same date replaces
            f = sentiment.load_flows(p)
        self.assertEqual(len(f), 2)
        self.assertEqual(f.fii_net.tolist(), [-1000, -3000])
        self.assertLess(sentiment.flow_score(f), 0)
        self.assertEqual(sentiment.flow_score(f.head(1)), 0.0)


class NewsTests(unittest.TestCase):
    RSS = "<rss><channel><title>Feed</title><item><title>A</title></item><item><title>B</title></item></channel></rss>"
    ATOM = '<feed xmlns="http://www.w3.org/2005/Atom"><title>F</title><entry><title>C</title></entry></feed>'

    def test_parse(self):
        self.assertEqual(news.parse(self.RSS), ["A", "B"])
        self.assertEqual(news.parse(self.ATOM), ["C"])

    def test_failures_are_reported(self):
        ok = requests.Response(); ok.status_code = 200; ok._content = self.RSS.encode()
        bad = requests.Response(); bad.status_code = 200; bad._content = b"<not xml"
        with patch.object(news.requests, "get", side_effect=[ok, requests.Timeout(), bad]):
            heads, errs = news.headlines(["u1", "u2", "u3"])
        self.assertEqual(heads, ["A", "B"])
        self.assertEqual(len(errs), 2)


class PatternTests(unittest.TestCase):
    def test_nearest_same_side_and_past_only(self):
        h = pd.DataFrame({"time": pd.date_range("2026-01-01", periods=6), "side": [1, 1, 1, -1, 1, 1],
                          "rsi": [60, 61, 69, 60, 60, 60], "vr": [2, 2, 3, 2, 2, 2], "atr_pct": .01,
                          "vwap_gap": [.5, .5, 2, .5, .5, .5], "hist": .1, "r": [1, -1, 2, 3, 4, 5]})
        cur = {"time": pd.Timestamp("2026-01-04 12:00"), "side": 1, "rsi": 60, "vr": 2, "atr_pct": .01,
               "vwap_gap": .5, "hist": .1}
        near = patterns.similar(h, cur, k=2)
        self.assertEqual(sorted(near.r.tolist()), [-1, 1])          # excludes side -1 and future rows
        self.assertEqual(patterns.describe(near)["win_%"], 50.0)
        self.assertEqual(patterns.describe(pd.DataFrame())["matches"], 0)


class PerformanceTests(unittest.TestCase):
    def test_stats(self):
        j = pd.DataFrame({"symbol": ["A", "B", "C", "D"], "side": "BUY", "risk": 100.0,
                          "pnl": [200.0, -100.0, -100.0, None], "closed": ["2026-12-28", "2026-12-29", "2026-12-30", None],
                          "horizon": "intraday", "kind": "STOCK"})
        s = performance.stats(j)
        self.assertEqual((s["trades"], s["net_pnl"], s["avg_R"], s["profit_factor"], s["worst_losing_streak"],
                          s["max_drawdown"]), (3, 0.0, 0.0, 1.0, 2, 200.0))
        self.assertEqual(performance.breakdown(j, "symbol").loc["A", "net_pnl"], 200.0)
        self.assertEqual(performance.equity_curve(j, 1000).tolist(), [1200.0, 1100.0, 1000.0])
        self.assertEqual(performance.stats(j.iloc[3:]), {"trades": 0})

    def test_feedback_waits_for_minimum_sample(self):
        j = pd.DataFrame({"symbol": ["A"], "side": ["BUY"], "risk": [100.0],
                          "pnl": [50.0], "closed": ["2026-12-30"], "horizon": ["intraday"],
                          "kind": ["STOCK"]})
        report = feedback.closed_report(j, minimum=2)
        self.assertFalse(report["ready"])
        self.assertEqual(report["remaining"], 1)

    def test_feedback_filters_unseen_candidates(self):
        tuning = pd.DataFrame({"late_trades": [5, 2], "late_pnl": [100, 200], "late_pf": [1.4, 2.0]})
        self.assertEqual(len(feedback.viable_tuning_candidates(tuning)), 1)


class TuningTests(unittest.TestCase):
    def test_tune_splits_and_marks_default(self):
        days = pd.bdate_range("2026-12-01", periods=10)
        nifty = pd.DataFrame({"close": 1.0}, index=days + pd.Timedelta(hours=10))
        def fake(frames, n, v, groups, p):
            return [(d + pd.Timedelta(hours=10), d + pd.Timedelta(hours=11), "A", "g", 1, 100.0, 99.0,
                     100 + p.reward_r, 100 + p.reward_r, "target") for d in days]
        with patch.object(backtest, "candidates", side_effect=fake):
            t = backtest.tune({}, nifty, None, {}, grid={"reward_r": (2.5, 3.0)})
        self.assertEqual(len(t), 2)
        self.assertEqual(t[t.default].reward_r.tolist(), [2.5])
        self.assertTrue(((t.early_trades == 7) & (t.late_trades == 3)).all())

    def test_setups_have_features_and_r(self):
        idx = pd.date_range("2026-12-30 10:00", periods=3, freq="5min")
        df = pd.DataFrame({"open": 100.0, "high": [100.2, 100.2, 104.0], "low": 99.8, "close": 100.0}, index=idx)
        sig = pd.DataFrame({"side": [1], "atr": [1.0], "close": [100.0], "rsi": [60.0], "vr": [2.0],
                            "vwap": [99.5], "hist": [0.1]}, index=idx[:1])
        with patch.object(backtest, "market", return_value=None), patch.object(backtest, "signals", return_value=sig):
            s = backtest.setups({"A": df}, None, None, {"A": "x"})
        self.assertAlmostEqual(s.r.iloc[0], (3.75 - 0.15)/1.5)
        self.assertAlmostEqual(s.vwap_gap.iloc[0], 0.5)


if __name__ == "__main__":
    unittest.main()

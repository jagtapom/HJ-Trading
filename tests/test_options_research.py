import tempfile, unittest
from datetime import date
from unittest.mock import patch
import pandas as pd
from desk.core import charges
from desk.core.risk import Account, Limits, check
from desk.options import chain, ideas, pricing, replay

GOOD = {"strike": 25000, "type": "CE", "spot": 25010, "ltp": 40.0, "bid": 39.9, "ask": 40.0, "volume": 1000,
        "oi": 5000, "prev_oi": 0, "iv": 12.0, "delta": 0.5, "theta": -1.5}


def chain_df(**pe):
    return pd.DataFrame([GOOD, {**GOOD, "type": "PE", "delta": -0.5, **pe},
                         {**GOOD, "strike": 25500, "delta": 0.1, "bid": 1.0, "ask": 1.2}])


class PricingTests(unittest.TestCase):
    def test_implied_vol_round_trip(self):
        for kind in ("CE", "PE"):
            p = pricing.price(25000, 25100, 7, 0.14, kind)
            self.assertAlmostEqual(pricing.implied_vol(p, 25000, 25100, 7, kind), 0.14, places=3)

    def test_implied_vol_out_of_range(self):
        self.assertIsNone(pricing.implied_vol(50, 25200, 25000, 7, "CE"))       # below intrinsic
        self.assertIsNone(pricing.implied_vol(100, 25000, 25000, 0, "CE"))

    def test_time_decay_positive(self):
        self.assertGreater(pricing.theta_per_day(25000, 25000, 5, 0.12, "CE"), 0)
        self.assertGreater(pricing.theta_per_day(25000, 25000, 1, 0.12, "PE"), 0)


class StrikeCheckTests(unittest.TestCase):
    def test_good_strike_passes(self):
        self.assertEqual(chain.strike_checks(GOOD, 5), [])

    def test_each_failure(self):
        cases = {"No two-sided quote": dict(bid=0), "Spread above 1%": dict(bid=39.0),
                 "Delta outside 0.4-0.6": dict(delta=0.3), "No volume today": dict(volume=0),
                 "Time decay above 5%": dict(theta=-2.5)}
        for msg, change in cases.items():
            with self.subTest(msg):
                self.assertTrue(any(r.startswith(msg) for r in chain.strike_checks({**GOOD, **change}, 5)))
        self.assertIn("Less than 2 days to expiry", chain.strike_checks(GOOD, 1))
        self.assertTrue(chain.strike_checks(GOOD, 5, iv_rank=90))
        self.assertEqual(chain.strike_checks(GOOD, 5, iv_rank=50), [])

    def test_lot_size_from_contracts(self):
        with patch.object(chain, "_get", return_value=[{"expiry": "2027-01-05", "lot_size": 65},
                                                       {"expiry": "2027-01-05", "lot_size": 65},
                                                       {"expiry": "2027-01-12", "lot_size": 75}]):
            self.assertEqual(chain.lot_size("k", "2027-01-05"), 65)
            with self.assertRaises(ValueError): chain.lot_size("k", "2027-02-01")


class IdeaTests(unittest.TestCase):
    TODAY = date(2026, 12, 30)

    def test_direction_picks_ce_or_pe(self):
        ce, _ = ideas.idea("NIFTY", 1, chain_df(), "2027-01-05", 65, self.TODAY)
        pe, _ = ideas.idea("NIFTY", -1, chain_df(), "2027-01-05", 65, self.TODAY)
        self.assertEqual((ce.symbol, pe.symbol), ("NIFTY 25000 CE 2027-01-05", "NIFTY 25000 PE 2027-01-05"))
        self.assertEqual((ce.entry, ce.stop, ce.target, ce.lot, ce.paper), (40.0, 28.0, 66.0, 65, True))

    def test_no_idea(self):
        self.assertIsNone(ideas.idea("NIFTY", 0, chain_df(), "2027-01-05", 65, self.TODAY)[0])
        idea, why = ideas.idea("NIFTY", -1, chain_df(volume=0), "2027-01-05", 65, self.TODAY)
        self.assertIsNone(idea); self.assertIn("No volume today", why)

    def test_risk_engine_accepts_paper_and_blocks_live(self):
        idea, _ = ideas.idea("NIFTY", 1, chain_df(), "2027-01-05", 65, self.TODAY)
        acct = Account(100_000, 100_000, data_ok=True)
        d = check(idea, acct, self.TODAY, Limits())
        self.assertTrue(d.allowed, d.reasons); self.assertEqual(d.qty % 65, 0)
        from dataclasses import replace
        self.assertFalse(check(replace(idea, paper=False), acct, self.TODAY, Limits()).allowed)


def snaps():
    rows = []
    def add(t, bid, ask, strike=25000, kind="CE", iv=12.0):
        rows.append({**GOOD, "strike": strike, "type": kind, "bid": bid, "ask": ask, "ltp": ask, "iv": iv,
                     "delta": 0.5 if kind == "CE" else -0.5, "time": pd.Timestamp(t), "expiry": "2027-01-05"})
    add("2026-12-28 09:30", 90, 91)                        # before entry time: ignored
    add("2026-12-28 09:45", 99, 100); add("2026-12-28 10:00", 120, 121); add("2026-12-28 10:15", 170, 171)
    add("2026-12-29 09:45", 99, 100); add("2026-12-29 10:00", 65, 66)
    add("2026-12-30 09:45", 99, 100); add("2026-12-30 14:45", 110, 111); add("2026-12-30 15:00", 105, 106)
    for r in list(rows): rows.append({**r, "type": "PE", "delta": -0.5})
    return pd.DataFrame(rows)


class ReplayTests(unittest.TestCase):
    def test_premium_backtest(self):
        t = replay.backtest(snaps(), "CE", lot=65)
        self.assertEqual(list(t.exit_reason), ["target", "stop", "time"])
        self.assertEqual(list(t.exit), [170.0, 65.0, 105.0])
        cost = charges.round_trip(100*65, 170*65, "OPTION")
        self.assertAlmostEqual(t.pnl_per_lot.iloc[0], round(70*65 - cost, 2))

    def test_files_and_latest_bid(self):
        with tempfile.TemporaryDirectory() as d:
            s = snaps()
            for day, g in s.groupby(s.time.dt.date):
                g.to_csv(f"{d}/NIFTY_{day}.csv", index=False)
            loaded = replay.load("NIFTY", d)
            self.assertEqual(len(loaded), len(s))
            self.assertEqual(replay.latest_bid("NIFTY 25000 CE 2027-01-05", d), 105.0)
            self.assertIsNone(replay.latest_bid("NIFTY 25000 CE 2027-01-05", d, now="2026-12-31 10:00"))
            self.assertIsNone(replay.latest_bid("bad symbol", d))
            self.assertTrue(replay.load("BANKNIFTY", d).empty)

    def test_iv_rank_needs_history(self):
        s = snaps()
        self.assertIsNone(replay.iv_rank(s, 12))
        many = pd.concat([s.assign(time=s.time + pd.Timedelta(days=7*i), iv=10.0 + i) for i in range(3)])
        self.assertEqual(replay.iv_rank(many, 11.5), round(100*18/27))

    def test_empty(self):
        self.assertTrue(replay.backtest(pd.DataFrame()).empty)


if __name__ == "__main__":
    unittest.main()

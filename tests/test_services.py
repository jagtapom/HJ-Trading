import os, tempfile, unittest
from datetime import date, datetime
from unittest.mock import patch
import pandas as pd, requests
from desk import config as C
from desk.core import charges
from desk.core.risk import Idea, Limits, check
from desk.services import alerts, audit, health, journal


class TempDir(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.audit = patch.object(audit, "PATH", os.path.join(self.tmp.name, "audit.jsonl"))
        self.audit.start()
        self.j = os.path.join(self.tmp.name, "journal.csv")

    def tearDown(self):
        self.audit.stop(); self.tmp.cleanup()


def candles(end, n=5, **last):
    idx = pd.date_range(end=end, periods=n, freq="5min")
    df = pd.DataFrame({"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5, "volume": 10.0}, index=idx)
    for k, v in last.items(): df.loc[df.index[-1], k] = v
    return df


class HealthTests(unittest.TestCase):
    NOW = datetime(2026, 12, 30, 11, 0)

    def test_fresh_data_passes(self):
        self.assertEqual(health.problems(candles("2026-12-30 10:55"), self.NOW), [])

    def test_failures(self):
        cases = {"empty": pd.DataFrame(), "none": None, "stale": candles("2026-12-30 10:40"),
                 "nan": candles("2026-12-30 10:55", close=float("nan")),
                 "zero": candles("2026-12-30 10:55", low=0.0),
                 "high below close": candles("2026-12-30 10:55", high=100.0),
                 "no volume column": candles("2026-12-30 10:55").drop(columns="volume")}
        dup = candles("2026-12-30 10:55"); cases["duplicate"] = pd.concat([dup, dup.tail(1)])
        rev = candles("2026-12-30 10:55"); cases["out of order"] = rev.iloc[::-1]
        for name, df in cases.items():
            with self.subTest(name):
                self.assertTrue(health.problems(df, self.NOW))

    def test_market_hours(self):
        with patch.object(health.C, "HOLIDAYS", {"2027-01-26"}):
            self.assertTrue(health.market_open(datetime(2026, 12, 30, 9, 15)))
            self.assertTrue(health.market_open(datetime(2026, 12, 30, 15, 30)))
            self.assertFalse(health.market_open(datetime(2026, 12, 30, 9, 14)))
            self.assertFalse(health.market_open(datetime(2026, 12, 30, 15, 31)))
            self.assertFalse(health.market_open(datetime(2027, 1, 2, 11, 0)))     # Saturday
            self.assertFalse(health.market_open(datetime(2027, 1, 26, 11, 0)))    # holiday


class AlertTests(TempDir):
    def test_not_configured_is_reported(self):
        ok, err = alerts.telegram("x", token="", chat="")
        self.assertFalse(ok); self.assertIn("not configured", err)

    def test_network_failure_is_caught_and_logged(self):
        with patch.object(alerts.requests, "post", side_effect=requests.ConnectionError("down")):
            ok, err = alerts.telegram("hello", token="t", chat="c")
        self.assertFalse(ok); self.assertIn("ConnectionError", err)
        self.assertEqual(audit.read()[-1]["event"], "alert_failed")

    def test_http_error_is_caught(self):
        r = requests.Response(); r.status_code = 401
        with patch.object(alerts.requests, "post", return_value=r):
            self.assertFalse(alerts.telegram("hello", token="t", chat="c")[0])

    def test_success(self):
        r = requests.Response(); r.status_code = 200
        with patch.object(alerts.requests, "post", return_value=r) as post:
            self.assertEqual(alerts.telegram("hi", token="t", chat="c"), (True, ""))
        self.assertEqual(post.call_args.kwargs["json"], {"chat_id": "c", "text": "hi"})


class AuditTests(TempDir):
    def test_round_trip_and_bad_line(self):
        audit.log("signal", symbol="SBIN", when=date(2026, 12, 30))
        with open(audit.PATH, "a") as f: f.write("not json\n")
        rows = audit.read()
        self.assertEqual((rows[0]["event"], rows[0]["symbol"], rows[0]["when"]), ("signal", "SBIN", "2026-12-30"))
        self.assertEqual(rows[1]["event"], "unreadable_line")


class JournalTests(TempDir):
    def row(self, **kw):
        return {"symbol": "SBIN", "side": "BUY", "qty": 100, "entry": 800.0, "stop": 790.0, "target": 830.0,
                "risk": 1000.0, "opened": "2026-12-30", **kw}

    def test_old_journal_without_new_columns_loads(self):
        pd.DataFrame([["SBIN", "BUY", 10, 800, 790, 830, 100, "2026-12-29", "2026-12-29", 810, 99]],
                     columns=journal.COLS[:11]).to_csv(self.j, index=False)
        j = journal.load(self.j)
        self.assertEqual((j.horizon[0], j.kind[0], j.group[0]), ("intraday", "STOCK", "bank"))

    def test_add_and_close_with_itemised_charges(self):
        journal.add(self.row(), self.j)
        pnl = journal.close(0, 830.0, date(2026, 12, 30), self.j)
        expected = 100*30 - charges.round_trip(80_000, 83_000)
        self.assertAlmostEqual(pnl, round(expected, 2))
        j = journal.load(self.j)
        self.assertEqual((j.closed[0], j.exit[0]), ("2026-12-30", 830.0))
        self.assertEqual([r["event"] for r in audit.read()], ["journal_open", "journal_close"])

    def test_short_close(self):
        journal.add(self.row(side="SELL", stop=810.0, target=770.0), self.j)
        self.assertLess(journal.close(0, 810.0, date(2026, 12, 30), self.j), -1000)

    def test_live_open_loss_counts_against_limits(self):
        journal.add(self.row(symbol="RELIANCE", entry=1000.0, stop=900.0, target=1300.0, qty=10), self.j)
        j = journal.load(self.j)
        new = Idea("INFY", "STOCK", "BUY", 1500, 1400, 1800, group="it")       # 100 risk per share
        lim = Limits(cost_pct=0, slippage_pct=0)
        flat = journal.account(j, lim, {"RELIANCE": 1000.0}); flat.data_ok = True
        losing = journal.account(j, lim, {"RELIANCE": 750.0}); losing.data_ok = True
        self.assertEqual(losing.open[0].open_pnl, -2500.0)
        d_flat, d_losing = check(new, flat, date(2026, 12, 30), lim), check(new, losing, date(2026, 12, 30), lim)
        self.assertEqual(d_flat.qty, 10)             # 1% of 100k = 1000 -> 10 shares
        self.assertEqual(d_losing.qty, 5)            # daily 3000 - 2500 live loss = 500 -> 5 shares
        gone = journal.account(j, lim, {"RELIANCE": 600.0}); gone.data_ok = True
        self.assertFalse(check(new, gone, date(2026, 12, 30), lim).allowed)   # loss 4000 > daily budget

    def test_drawdown_and_equity(self):
        pd.DataFrame([self.row(closed="2026-12-29", exit=700.0, pnl=-11_000.0)]).to_csv(self.j, index=False)
        a = journal.account(journal.load(self.j), Limits())
        self.assertEqual(a.equity, 89_000); self.assertTrue(a.drawdown_locked)

    def test_exit_reasons(self):
        j = pd.DataFrame([self.row(horizon="intraday", kind="STOCK", expiry=None)])
        r = next(j.itertuples())
        noon, three = datetime(2026, 12, 30, 12, 0), datetime(2026, 12, 30, 15, 0)
        self.assertEqual(journal.exit_reason(r, 789.0, noon), "stop hit")
        self.assertEqual(journal.exit_reason(r, 831.0, noon), "target hit")
        self.assertEqual(journal.exit_reason(r, 800.0, noon), "")
        self.assertEqual(journal.exit_reason(r, 800.0, three), "time exit")
        self.assertEqual(journal.exit_reason(r, None, noon), "")
        swing = next(j.assign(horizon="swing").itertuples())
        self.assertEqual(journal.exit_reason(swing, 800.0, three), "")                       # entry day
        self.assertEqual(journal.exit_reason(swing, 800.0, datetime(2026, 12, 31, 15, 0)), "day 2 time exit")
        opt = next(j.assign(kind="OPTION", expiry="2026-12-30").itertuples())
        self.assertEqual(journal.exit_reason(opt, 800.0, noon), "expiry day: close option")


class ChargeTests(unittest.TestCase):
    def test_equity_round_trip(self):
        # 100 shares 100 -> 103.75
        expect = (10 + 10.375) + 20375*0.0000297 + 20375*0.000001 + 10375*0.00025 + 10000*0.00003
        expect += ((10 + 10.375) + 20375*0.0000297 + 20375*0.000001)*0.18
        self.assertAlmostEqual(charges.round_trip(10_000, 10_375), round(expect, 2))

    def test_brokerage_cap(self):
        big = charges.round_trip(1_000_000, 1_000_000)
        self.assertLess(big, 40 + 2_000_000*0.0001 + 1_000_000*0.0003 + 50)

    def test_option_round_trip(self):
        expect = 40 + 17225*0.0003503 + 17225*0.000001 + 10725*0.001 + 6500*0.00003
        expect += (40 + 17225*0.0003503 + 17225*0.000001)*0.18
        self.assertAlmostEqual(charges.round_trip(6500, 10725, "OPTION"), round(expect, 2))

    def test_assumption_check(self):
        t = pd.DataFrame({"qty": [100, 50], "entry": [800.0, 1500.0], "exit": [830.0, 1490.0], "side": [1, -1]})
        r = charges.check_assumption(t, 0.001)
        self.assertEqual(r["trades"], 2); self.assertTrue(r["assumption_ok"])
        self.assertFalse(charges.check_assumption(t, 0.00001)["assumption_ok"])
        self.assertEqual(charges.check_assumption(pd.DataFrame(), 0.001), {"trades": 0})


class EventTests(unittest.TestCase):
    def test_calendar_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "e.csv")
            with open(p, "w") as f:
                f.write("date,name,type\n2027-02-01,Budget,event\n2027-01-26,Republic Day,holiday\n,blank,event\n")
            rows = C.load_events(p)
        self.assertEqual(len(rows), 2)
        self.assertEqual(C.load_events(os.path.join("nope", "x.csv")), [])

    def test_shipped_calendar_loaded(self):
        self.assertIn("2027-02-01", C.EVENT_DAYS)
        self.assertIn("2027-01-26", C.HOLIDAYS)


if __name__ == "__main__":
    unittest.main()

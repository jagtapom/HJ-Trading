import os, tempfile, unittest
from datetime import datetime
from unittest.mock import patch
import pandas as pd
from desk.agents import coordinator, monitor, recorder
from desk.core.risk import Account, Limits
from desk.services import audit

NOW = datetime(2026, 12, 30, 11, 0)


def frame(end="2026-12-30 10:55"):
    idx = pd.date_range(end=end, periods=5, freq="5min")
    return pd.DataFrame({"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5, "volume": 10.0}, index=idx)


def sig(df, side=1):
    return pd.DataFrame({"side": [side], "close": [100.5], "stop": [99.0 if side > 0 else 102.0],
                         "target": [104.25 if side > 0 else 96.75], "rsi": [60.0], "vr": [2.0],
                         "atr": [1.0], "vwap": [100.0], "hist": [0.1]}, index=df.index[-1:])


class ScanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(audit, "PATH", os.path.join(self.tmp.name, "a.jsonl")); self.p.start()

    def tearDown(self):
        self.p.stop(); self.tmp.cleanup()

    def scan(self, reg="Trending", nifty=None, signal=sig, logged=None, frames=None):
        frames = frames or {"SBIN": frame()}
        with patch.object(coordinator, "market", return_value=pd.Series([1])), \
             patch.object(coordinator, "signals", side_effect=lambda df, state: signal(df)), \
             patch.object(coordinator.regime, "label", return_value=(reg, "why")):
            return coordinator.scan(frames, nifty if nifty is not None else frame(), frame(),
                                    Account(100_000, 100_000), Limits(), NOW, {"SBIN": "bank", "INFY": "it"}, logged)

    def test_valid_signal_is_sized_and_logged_once(self):
        logged = set()
        r = self.scan(logged=logged)
        s = r["signals"][0]
        self.assertTrue(s["allowed"], s["reasons"]); self.assertGreater(s["qty"], 0)
        self.scan(logged=logged)
        self.assertEqual([x["event"] for x in audit.read()], ["signal"])

    def test_shock_blocks(self):
        s = self.scan(reg="Shock")["signals"][0]
        self.assertFalse(s["allowed"]); self.assertEqual(s["qty"], 0)
        self.assertIn("Shock regime: no new trades", s["reasons"])
        self.assertNotIn("Within all limits", s["reasons"])

    def test_stale_data_blocks(self):
        r = self.scan(nifty=frame("2026-12-30 10:30"))
        self.assertTrue(r["data_problems"])
        s = r["signals"][0]
        self.assertFalse(s["allowed"]); self.assertIn("DATA INVALID: no new trade ideas", s["reasons"])

    def test_stale_stock_blocks_only_that_stock(self):
        r = self.scan(frames={"SBIN": frame("2026-12-30 10:30"), "INFY": frame()})
        allowed = {s["symbol"]: s["allowed"] for s in r["signals"]}
        self.assertEqual(allowed, {"SBIN": False, "INFY": True})

    def test_old_signal_ignored(self):
        r = self.scan(signal=lambda df: sig(df).set_axis(df.index[:1]))
        self.assertEqual(r["signals"], [])


class RecorderTests(unittest.TestCase):
    def test_due(self):
        self.assertTrue(recorder.due(None, NOW))
        self.assertFalse(recorder.due(datetime(2026, 12, 30, 10, 50), NOW))
        self.assertTrue(recorder.due(datetime(2026, 12, 30, 10, 45), NOW))
        self.assertFalse(recorder.due(None, datetime(2026, 12, 30, 16, 0)))      # market closed
        self.assertFalse(recorder.due(None, datetime(2027, 1, 2, 11, 0)))        # Saturday

    def test_failure_is_reported_not_raised(self):
        with tempfile.TemporaryDirectory() as d, patch.object(audit, "PATH", os.path.join(d, "a.jsonl")), \
             patch.object(recorder.chain, "expiries", side_effect=ConnectionError("down")):
            out = recorder.record(NOW)
            self.assertIn("ConnectionError", out["NIFTY"])
            self.assertEqual(audit.read()[-1]["event"], "snapshot_failed")

    def test_success_records(self):
        with patch.object(recorder.chain, "expiries", return_value=["2027-01-05"]), \
             patch.object(recorder.coordinator, "option_research") as research:
            self.assertEqual(recorder.record(NOW), {"NIFTY": ""})
        research.assert_called_once()


class MonitorTests(unittest.TestCase):
    def test_checks_run_on_empty_setup(self):
        with tempfile.TemporaryDirectory() as d:
            a = os.path.join(d, "a.jsonl")
            audit.log("alert_failed", path=a)
            rows = dict((c, (ok, det)) for c, ok, det in
                        monitor.checks(datetime.now(), os.path.join(d, "j.csv"), os.path.join(d, "rec"), a))
        self.assertTrue(rows["Journal readable"][0])
        self.assertTrue(rows["Audit log writable"][0])
        self.assertFalse(rows["Option snapshots recorded"][0])
        self.assertFalse(rows["No failures logged today"][0])

    def test_token_failure_reported(self):
        with patch("desk.data.upstox.today", side_effect=RuntimeError("401")):
            ok, detail = monitor.token_works()
        self.assertFalse(ok); self.assertIn("401", detail)


if __name__ == "__main__":
    unittest.main()

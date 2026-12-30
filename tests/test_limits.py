"""Daily limits inside the backtest, with forced signals in different stock groups.

Each trade closes at its target before the next signal, so neither the loss-streak rule nor
the open-risk budget can be what stops the fourth trade: only the 3-trades-a-day count.
"""
import unittest
from unittest.mock import patch
import pandas as pd
from desk.analysis import backtest
from desk.core.risk import Limits

FLAT = (100.0, 100.2, 99.8, 100.0)
WIN = (100.0, 104.0, 99.9, 103.9)      # hits the 103.75 target
LOSS = (99.8, 99.9, 98.0, 98.2)      # hits the 98.5 stop


def stock(day, signal_time, exit_bar=WIN):
    idx = pd.date_range(f"{day} 09:15", f"{day} 15:25", freq="5min")
    df = pd.DataFrame([FLAT]*len(idx), columns=["open", "high", "low", "close"], index=idx).assign(volume=1000.0)
    t = pd.Timestamp(f"{day} {signal_time}")
    df.loc[t + pd.Timedelta(minutes=10)] = list(exit_bar) + [1000.0]
    df.attrs["sig"] = pd.DataFrame({"side": [1], "atr": [1.0]}, index=[t])
    return df


def run(frames, groups=None, lim=Limits()):
    groups = groups or {s: f"g{i}" for i, s in enumerate(frames)}
    with patch.object(backtest, "market", return_value=None), \
         patch.object(backtest, "signals", side_effect=lambda df, *a: df.attrs["sig"]):
        return backtest.run(backtest.candidates(frames, None, None, groups), lim)


class DailyLimitTests(unittest.TestCase):
    def test_only_three_trades_a_day(self):
        times = ["10:00", "10:30", "11:00", "11:30", "12:00"]
        t = run({f"S{i}": stock("2026-12-30", x) for i, x in enumerate(times)})
        self.assertEqual(len(t), 3)
        self.assertEqual(list(t.symbol), ["S0", "S1", "S2"])
        self.assertTrue((t.exit_reason == "target").all())
        # control: same signals with a limit of 5 all go through, so the count rule is what blocked
        frames = {f"S{i}": stock("2026-12-30", x) for i, x in enumerate(times)}
        self.assertEqual(len(run(frames, lim=Limits(trades_per_day=5))), 5)

    def test_count_resets_next_day(self):
        frames = {f"S{i}": stock("2026-12-30", x) for i, x in enumerate(["10:00", "10:30", "11:00", "11:30"])}
        frames["N"] = stock("2026-12-31", "10:00")
        t = run(frames)
        self.assertEqual(t.groupby(t.entry_time.dt.date).size().tolist(), [3, 1])

    def test_two_losses_stop_the_day(self):
        frames = {"S0": stock("2026-12-30", "10:00", LOSS), "S1": stock("2026-12-30", "10:30", LOSS),
                  "S2": stock("2026-12-30", "11:00")}
        t = run(frames)
        self.assertEqual(list(t.symbol), ["S0", "S1"])

    def test_same_group_overlap_is_blocked(self):
        # two banks signal together: the second has no group risk budget left while the first is open
        frames = {"HDFC": stock("2026-12-30", "10:00"), "ICICI": stock("2026-12-30", "10:00")}
        t = run(frames, {"HDFC": "bank", "ICICI": "bank"})
        self.assertEqual(len(t), 1)


if __name__ == "__main__":
    unittest.main()

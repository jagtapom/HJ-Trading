import unittest
from datetime import date
from desk.core.risk import Account, Closed, Idea, Limits, Position, check

D = date(2026, 12, 30)
FREE = Limits(cost_pct=0, slippage_pct=0)

def acct(**kw):
    return Account(**{"equity": 100_000, "peak_equity": 100_000, "data_ok": True, **kw})

def stock(**kw):
    return Idea(**{"symbol": "SBIN", "kind": "STOCK", "side": "BUY",
                   "entry": 800, "stop": 790, "target": 830, **kw})

def option(**kw):
    return Idea(**{"symbol": "NIFTYCE", "kind": "OPTION", "side": "BUY", "entry": 100,
                   "stop": 85, "target": 140, "lot": 65, "expiry": date(2027, 1, 5), **kw})

class RiskTests(unittest.TestCase):
    def test_sizes_to_one_percent(self):
        d = check(stock(), acct(), D, FREE)
        self.assertEqual((d.allowed, d.qty, d.planned_risk), (True, 100, 1000))

    def test_costs_reduce_size(self):
        d = check(stock(), acct(), D)
        self.assertLess(d.qty, 100); self.assertLessEqual(d.planned_risk, 1000)

    def test_short_stock(self):
        self.assertTrue(check(stock(side="SELL", stop=810, target=770), acct(), D, FREE).allowed)

    def test_option_lot_fit(self):
        self.assertEqual(check(option(), acct(), D, FREE).qty, 65)
        self.assertFalse(check(option(stop=84, target=140), acct(), D, FREE).allowed)

    def test_option_blocks(self):
        for bad in (option(paper=False), option(expiry=D), option(side="SELL", stop=115, target=60)):
            self.assertFalse(check(bad, acct(), D, FREE).allowed)

    def test_bad_data_kill_switch_and_prices(self):
        self.assertFalse(check(stock(), acct(data_ok=False), D).allowed)
        self.assertFalse(check(stock(), acct(kill_switch=True), D).allowed)
        self.assertFalse(check(stock(stop=float("nan")), acct(), D).allowed)
        self.assertFalse(check(stock(stop=810), acct(), D).allowed)
        self.assertFalse(check(stock(target=815), acct(), D).allowed)

    def test_two_losses_stop_the_day(self):
        a = acct(closed=[Closed(D, D, -500), Closed(D, D, -500)])
        self.assertFalse(check(stock(), a, D, FREE).allowed)

    def test_weekly_limit(self):
        a = acct(closed=[Closed(date(2026, 12, 28), date(2026, 12, 28), -6000)])
        self.assertFalse(check(stock(), a, D, FREE).allowed)

    def test_open_positions_count(self):
        p = Position("RELIANCE", "energy", D, 1000, 40_000)
        self.assertFalse(check(stock(symbol="RELIANCE"), acct(open=[p]), D, FREE).allowed)
        self.assertFalse(check(stock(group="energy"), acct(open=[p]), D, FREE).allowed)
        self.assertFalse(check(stock(), acct(open=[p] * 3), D, FREE).allowed)

    def test_drawdown_lock_stays(self):
        a = acct(equity=90_000)
        self.assertFalse(check(stock(paper=False), a, D, FREE).allowed)
        a.equity = 99_000
        self.assertFalse(check(stock(paper=False), a, D, FREE).allowed)

if __name__ == "__main__":
    unittest.main()

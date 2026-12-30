"""Estimated Indian broker and statutory charges per round trip.

Rates are assumptions based on published NSE/SEBI schedules; check them against your
Upstox contract note and change them here. They are used to check Limits.cost_pct,
not to replace your broker's figures.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Rates:
    brokerage_cap: float = 20.0         # per executed order
    brokerage_pct: float = 0.001        # intraday equity: lower of cap and this share of value
    stt_equity_sell: float = 0.00025    # intraday equity, sell side
    stt_option_sell: float = 0.001      # options, sell side premium
    exch_equity: float = 0.0000297      # NSE transaction charge, equity
    exch_option: float = 0.0003503      # NSE transaction charge, options premium
    sebi: float = 0.000001              # ₹10 per crore
    stamp_equity_buy: float = 0.00003   # intraday equity, buy side
    stamp_option_buy: float = 0.00003
    gst: float = 0.18                   # on brokerage + exchange + SEBI


R = Rates()


def round_trip(buy_value, sell_value, kind="STOCK", r=R):
    """Total charges in ₹ for one buy and one sell order."""
    opt = kind == "OPTION"
    brokerage = sum(r.brokerage_cap if opt else min(r.brokerage_cap, v * r.brokerage_pct)
                    for v in (buy_value, sell_value))
    turnover = buy_value + sell_value
    exch = turnover * (r.exch_option if opt else r.exch_equity)
    sebi = turnover * r.sebi
    stt = sell_value * (r.stt_option_sell if opt else r.stt_equity_sell)
    stamp = buy_value * (r.stamp_option_buy if opt else r.stamp_equity_buy)
    gst = (brokerage + exch + sebi) * r.gst
    return round(brokerage + exch + sebi + stt + stamp + gst, 2)


def check_assumption(trades, cost_pct, r=R):
    """Compare the flat cost_pct with itemised charges on backtest trades.

    trades needs qty, entry, exit, side. Returns totals and the effective rate.
    """
    if trades is None or len(trades) == 0:
        return {"trades": 0}
    real = assumed = value = 0.0
    for t in trades.itertuples():
        buy, sell = (t.entry, t.exit) if t.side > 0 else (t.exit, t.entry)
        real += round_trip(t.qty * buy, t.qty * sell, "STOCK", r)
        assumed += t.qty * t.entry * cost_pct
        value += t.qty * t.entry
    return {"trades": len(trades), "assumed_charges": round(assumed), "itemised_charges": round(real),
            "effective_cost_pct": round(real / value, 5) if value else None,
            "assumption_ok": real <= assumed}

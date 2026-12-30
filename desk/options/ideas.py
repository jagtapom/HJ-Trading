"""Paper CE/PE ideas from the market filter and a live chain. Paper only: live options stay
disabled in Limits until the recorded premium backtest has enough history to judge."""
from datetime import date
from ..core.risk import Idea
from . import chain
from .replay import STOP, TARGET


def idea(name, state, df, expiry, lot, today: date, iv_rank=None):
    """Returns (Idea or None, reasons). state: +1 longs (CE), -1 shorts (PE), 0 no trade."""
    if state == 0: return None, ["Market filter says no trade"]
    kind = "CE" if state > 0 else "PE"
    days = (date.fromisoformat(expiry) - today).days
    rows = df[df.type == kind].to_dict("records")
    ok = [r for r in rows if not chain.strike_checks(r, days, iv_rank)]
    if not ok:
        best = min(rows, key=lambda r: abs(abs(r.get("delta") or 0) - 0.5), default=None)
        return None, chain.strike_checks(best, days, iv_rank) if best else ["Empty chain"]
    r = min(ok, key=lambda r: abs(abs(r["delta"]) - 0.5))
    entry = float(r["ask"])
    return Idea(f"{name} {r['strike']:.0f} {kind} {expiry}", "OPTION", "BUY", entry,
                round(entry*(1 - STOP), 2), round(entry*(1 + TARGET), 2), lot=lot, group="index",
                expiry=date.fromisoformat(expiry), paper=True), []

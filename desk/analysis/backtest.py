from dataclasses import replace
from itertools import product
import numpy as np, pandas as pd
from ..core.risk import Account, Closed, Idea, Limits, Position, check
from .strategy import P, market, signals

FEATURES = ["rsi", "vr", "atr_pct", "vwap_gap", "hist"]


def _walk(frames, nifty, vix, groups, p):
    """Yields (trade tuple, signal row) for every signal that has a later candle that day."""
    state = market(nifty, vix, p)
    for sym, df in frames.items():
        for t, s in signals(df, state, p).iterrows():
            later = df[(df.index > t) & (df.index.normalize() == t.normalize())]
            if later.empty: continue
            side, entry = int(s.side), float(later.open.iloc[0])
            risk = p.stop_atr*float(s.atr)
            stop, target = entry - side*risk, entry + side*p.reward_r*risk
            px, end, why = float(later.close.iloc[-1]), later.index[-1], "day close"
            for u, b in later.iterrows():
                if u.time() >= p.exit_time: px, end, why = b.open, u, "time"; break
                if side*((b.low if side > 0 else b.high) - stop) <= 0:        # stop checked first
                    px, end, why = (min if side > 0 else max)(stop, b.open), u, "stop"; break
                if side*((b.high if side > 0 else b.low) - target) >= 0:
                    px, end, why = target, u, "target"; break
            yield (later.index[0], end, sym, groups[sym], side, entry, stop, target, float(px), why), s


def candidates(frames, nifty, vix, groups, p=P):
    return sorted(c for c, _ in _walk(frames, nifty, vix, groups, p))


def setups(frames, nifty, vix, groups, p=P, lim=Limits()):
    """Every past signal with its features and result in R after assumed costs."""
    rows = []
    for (start, end, sym, _, side, entry, stop, _, px, why), s in _walk(frames, nifty, vix, groups, p):
        risk = abs(entry - stop)
        get = lambda k: float(s[k]) if k in s and pd.notna(s[k]) else np.nan
        close = get("close")
        rows.append({"time": start, "symbol": sym, "side": side, "exit_reason": why,
                     "rsi": get("rsi"), "vr": get("vr"), "hist": side*get("hist"),
                     "atr_pct": get("atr")/close if close else np.nan,
                     "vwap_gap": side*(close - get("vwap"))/get("atr") if get("atr") else np.nan,
                     "r": (side*(px - entry) - entry*(lim.cost_pct + lim.slippage_pct))/risk})
    return pd.DataFrame(rows)


def run(cands, lim=Limits()):
    equity = peak = lim.capital
    open_, closed, trades = [], [], []
    def settle(now):
        nonlocal equity, peak
        for item in sorted([o for o in open_ if o[0] <= now], key=lambda o: o[0]):
            end, pos, pnl = item
            open_.remove(item)
            closed.append(Closed(pos.opened, end.date(), pnl))
            equity += pnl; peak = max(peak, equity)
    for start, end, sym, group, side, entry, stop, target, px, *why in cands:
        settle(start)
        acct = Account(equity, peak, [o[1] for o in open_], closed, data_ok=True)
        d = check(Idea(sym, "STOCK", "BUY" if side > 0 else "SELL", entry, stop, target, group=group),
                  acct, start.date(), lim)
        if not d.allowed: continue
        pnl = d.qty*(side*(px - entry) - entry*(lim.cost_pct + lim.slippage_pct))
        open_.append((end, Position(sym, group, start.date(), d.planned_risk, d.qty*entry), pnl))
        trades.append({"entry_time": start, "exit_time": end, "symbol": sym, "group": group, "side": side,
                       "qty": d.qty, "entry": entry, "stop": stop, "target": target, "exit": px,
                       "exit_reason": why[0] if why else "", "planned_risk": d.planned_risk,
                       "net_pnl": round(pnl, 2)})
    return pd.DataFrame(trades)


def summary(t):
    if t.empty: return {"trades": 0}
    p = t.sort_values("exit_time").net_pnl
    curve = p.cumsum()
    loss = -p[p < 0].sum()
    return {"trades": len(p), "win_%": round(100*(p > 0).mean(), 1), "net_pnl": round(p.sum()),
            "per_trade": round(p.mean()), "profit_factor": round(p[p > 0].sum()/loss, 2) if loss else None,
            "max_drawdown": round((curve.cummax().clip(lower=0) - curve).max())}


GRID = {"vol_ratio": (1.2, 1.5, 2.0), "stop_atr": (1.0, 1.5, 2.0), "reward_r": (2.5, 3.0)}


def tune(frames, nifty, vix, groups, lim=Limits(), grid=GRID, split=0.7):
    """Tries each combination; ranks on the earlier part and reports the later part unseen.

    A combination is only worth considering if it also holds up in the later part.
    """
    days = sorted(set(nifty.index.normalize()))
    cut = days[min(int(len(days)*split), len(days) - 1)]
    rows = []
    for values in product(*grid.values()):
        p = replace(P, **dict(zip(grid, values)))
        c = candidates(frames, nifty, vix, groups, p)
        early, late = run([x for x in c if x[0] < cut], lim), run([x for x in c if x[0] >= cut], lim)
        e, l = summary(early), summary(late)
        rows.append({**dict(zip(grid, values)), "default": p == P,
                     "early_trades": e["trades"], "early_pnl": e.get("net_pnl", 0), "early_pf": e.get("profit_factor"),
                     "late_trades": l["trades"], "late_pnl": l.get("net_pnl", 0), "late_pf": l.get("profit_factor")})
    return pd.DataFrame(rows).sort_values("early_pnl", ascending=False, ignore_index=True)

"""Performance of closed journal trades."""
import pandas as pd


def closed(j):
    c = j[j.closed.notna()].copy()
    if c.empty: return c
    c["pnl"] = c.pnl.astype(float)
    c["r"] = c.pnl / c.risk.astype(float).where(c.risk.astype(float) > 0)
    c["closed_day"] = pd.to_datetime(c.closed)
    return c.sort_values("closed_day", kind="stable")


def stats(j):
    c = closed(j)
    if c.empty: return {"trades": 0}
    p = c.pnl
    curve = p.cumsum()
    losses = -p[p < 0].sum()
    streak = worst = 0
    for x in p:
        streak = streak + 1 if x < 0 else 0
        worst = max(worst, streak)
    return {"trades": len(p), "win_%": round(100*(p > 0).mean(), 1), "net_pnl": round(p.sum(), 2),
            "avg_R": round(c.r.mean(), 2) if c.r.notna().any() else None,
            "expectancy_per_trade": round(p.mean(), 2),
            "profit_factor": round(p[p > 0].sum()/losses, 2) if losses else None,
            "max_drawdown": round((curve.cummax().clip(lower=0) - curve).max(), 2),
            "worst_losing_streak": worst}


def breakdown(j, by):
    c = closed(j)
    if c.empty: return pd.DataFrame()
    g = c.groupby(by)
    return pd.DataFrame({"trades": g.size(), "net_pnl": g.pnl.sum().round(2),
                         "win_%": (g.pnl.apply(lambda s: (s > 0).mean())*100).round(1),
                         "avg_R": g.r.mean().round(2)})


def equity_curve(j, capital):
    c = closed(j)
    if c.empty: return pd.Series(dtype=float)
    return (capital + c.pnl.cumsum()).set_axis(c.closed_day)

"""Orchestration. Intraday scan: data checks -> regime -> signals -> risk engine -> audit log.
Option research: chain -> range -> snapshot -> audit. Agents inform; the risk engine decides."""
from datetime import date
from .. import config as C
from ..analysis import regime
from ..analysis.strategy import market, near_misses, signals
from ..core.risk import Idea, check
from ..data import upstox
from ..options import chain
from ..services import audit, health


def option_research(name, key, expiry):
    df = chain.chain(key, expiry)
    vix = float(upstox.today(C.VIX).close.iloc[-1])
    days = (date.fromisoformat(expiry) - date.today()).days
    report = chain.summary(df) | {"spot": float(df.spot.iloc[0]), "vix": vix}
    report["expected_range"] = chain.expected_range(report["spot"], vix, days)
    chain.snapshot(df, name, expiry)
    audit.log("option_research", index=name, expiry=expiry, **report)
    return report, df


def scan(frames, nifty, vix, acct, lim, now, groups=None, logged=None):
    """Checks every stock's last closed candle. Returns market view and one row per signal.

    `logged` is a set of (symbol, candle time) already written to the audit log, so the
    60-second refresh does not log the same signal twice.
    """
    groups = groups or {s: v[1] for s, v in C.STOCKS.items()}
    logged = logged if logged is not None else set()
    index_problems = health.problems(nifty, now, name="Nifty") + health.problems(vix, now, name="VIX")
    state = market(nifty, vix)
    reg, reg_why = regime.label(nifty, vix)
    rows, misses = [], []
    for sym, df in frames.items():
        sig = signals(df, state)
        if sig.empty or sig.index[-1] != df.index[-1]:
            try:
                for miss in near_misses(df, state):
                    misses.append({"symbol": sym, **miss})
            except Exception:
                pass
            continue
        s = sig.iloc[-1]
        problems = index_problems + health.problems(df, now, name=sym)
        acct.data_ok = not problems
        side = "BUY" if s.side > 0 else "SELL"
        d = check(Idea(sym, "STOCK", side, float(s.close), float(s.stop), float(s.target),
                       group=groups[sym]), acct, now.date(), lim)
        reasons, allowed = list(d.reasons), d.allowed
        if regime.blocks_trading(reg):
            allowed, reasons = False, [r for r in reasons if r != "Within all limits"] + ["Shock regime: no new trades"]
        reasons += problems
        row = {"symbol": sym, "side": side, "candle": sig.index[-1], "entry": round(float(s.close), 2),
               "stop": round(float(s.stop), 2), "target": round(float(s.target), 2),
               "qty": d.qty if allowed else 0, "planned_risk": d.planned_risk if allowed else 0.0,
               "allowed": allowed, "reasons": reasons, "group": groups[sym],
               "features": {k: float(s[k]) for k in ("rsi", "vr", "atr", "vwap", "hist", "close") if k in s}}
        if (sym, sig.index[-1]) not in logged:
            logged.add((sym, sig.index[-1]))
            audit.log("signal", regime=reg, **{k: v for k, v in row.items() if k != "features"})
        rows.append(row)
    return {"state": int(state.iloc[-1]), "regime": reg, "regime_reason": reg_why,
            "data_problems": index_problems, "signals": rows,
            "near_misses": sorted(misses, key=lambda r: (-r["passed"], r["symbol"], r["side"]))}

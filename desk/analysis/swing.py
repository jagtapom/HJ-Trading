"""1-2 day stock setups on daily candles (paper only, unproven)."""
from dataclasses import replace
from datetime import date, timedelta
from urllib.parse import quote
import pandas as pd
from ..core.risk import Idea, Limits
from ..data import upstox

STOP_ATR, REWARD_R = 1.5, 2.5
GAP_ATR = 0.5       # skip entry if the next open is this many ATR beyond the signal close
HALF = 0.5          # 1-2 day trades use half the normal risk per trade (gap risk)


def daily(key, days=700):
    end = date.today() - timedelta(days=1)
    return upstox._frame(upstox._get(f"{quote(key)}/days/1/{end}/{end - timedelta(days=days)}"))


def features(df):
    f = df.copy()
    f["e20"], f["e50"] = f.close.ewm(span=20).mean(), f.close.ewm(span=50).mean()
    d = f.close.diff()
    up, dn = d.clip(lower=0).ewm(alpha=1/14).mean(), (-d.clip(upper=0)).ewm(alpha=1/14).mean()
    f["rsi"] = 100 * up / (up + dn)
    pc = f.close.shift()
    f["atr"] = pd.concat([f.high-f.low, (f.high-pc).abs(), (f.low-pc).abs()], axis=1).max(axis=1).ewm(alpha=1/14).mean()
    f["setup"] = ((f.close > f.e20) & (f.e20 > f.e50) & f.rsi.between(55, 70)
                  & (f.close > f.high.rolling(5).max().shift())
                  & (f.volume > 1.5 * f.volume.rolling(20).mean().shift()))
    return f


def gap_ok(signal_close, next_open, atr, gap_atr=GAP_ATR):
    """No chasing a gap up, and no entry if the open is already at or below the stop."""
    return signal_close - STOP_ATR*atr < next_open <= signal_close + gap_atr*atr


def trades(df, cost=0.0025, gap_atr=GAP_ATR):
    """(signal date, R) per trade: next-open entry, 1.5 ATR stop, 2.5R target, exit at day-2 close."""
    f, out = features(df), []
    for i in range(50, len(f) - 2):
        if not f.setup.iloc[i]: continue
        entry, atr = f.open.iloc[i+1], f.atr.iloc[i]
        if not gap_ok(f.close.iloc[i], entry, atr, gap_atr): continue
        risk = STOP_ATR * atr
        px = f.close.iloc[i+2]
        for _, b in f.iloc[i+1:i+3].iterrows():
            if b.low <= entry - risk: px = min(entry - risk, b.open); break       # gap through stop: open
            if b.high >= entry + REWARD_R*risk: px = max(entry + REWARD_R*risk, b.open); break
        out.append((f.index[i], (px - entry - entry*cost) / risk))
    return out


def backtest(df, cost=0.0025, gap_atr=GAP_ATR):
    return [r for _, r in trades(df, cost, gap_atr)]


def validate(results, split=0.7):
    """Splits (date, R) results by date: rules count only if the later part also holds up."""
    if not results: return {"trades": 0}
    s = pd.Series([r for _, r in results], index=[d for d, _ in results]).sort_index()
    cut = s.index[min(int(len(s)*split), len(s) - 1)]
    part = lambda x: {"trades": len(x), "avg_R": round(float(x.mean()), 2) if len(x) else None,
                      "win_%": round(float(100*(x > 0).mean()), 1) if len(x) else None}
    return {"all": part(s), "earlier": part(s[s.index < cut]), "later": part(s[s.index >= cut])}


def idea(symbol, group, last):
    """Paper idea from the latest daily setup row. Entry is an estimate: the real entry is next open."""
    risk = STOP_ATR*float(last.atr)
    entry = float(last.close)
    return Idea(symbol, "STOCK", "BUY", entry, entry - risk, entry + REWARD_R*risk, group=group)


def limits(lim=Limits()):
    return replace(lim, risk_per_trade=lim.risk_per_trade*HALF)

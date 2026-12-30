"""Stage 1A rules: starting values to be tested, not proven."""
from dataclasses import dataclass
from datetime import time
import numpy as np, pandas as pd
from .. import config as C


@dataclass(frozen=True)
class Params:                       # defaults are the live rules; tuning only tries other values
    vol_ratio: float = 1.5
    rsi_long: tuple = (55, 70)
    rsi_short: tuple = (30, 45)
    max_gap: float = 0.01
    vix_max: float = 20.0
    vix_jump: float = 0.10
    stop_atr: float = 1.5
    reward_r: float = 2.5
    first_close: time = time(9, 16)
    last_close: time = time(15, 15)
    exit_time: time = time(15, 0)


P = Params()


def features(df):
    df = df[~df.index.duplicated(keep="last")].sort_index().copy()
    day = df.index.normalize()
    tp = (df.high + df.low + df.close) / 3
    vol = df.volume.groupby(day).cumsum().replace(0, np.nan)
    df["vwap"] = ((tp * df.volume).groupby(day).cumsum() / vol).fillna(
        tp.groupby(day).expanding().mean().droplevel(0))
    m15 = df.close.resample("15min").last().dropna()
    trend = pd.Series(np.sign(m15.ewm(span=20).mean() - m15.ewm(span=50).mean()).values,
                      index=m15.index + pd.Timedelta(minutes=10))   # completed 15m bars only
    df["trend"] = trend.reindex(df.index, method="ffill")
    d = df.close.diff()
    up = d.clip(lower=0).ewm(alpha=1/14).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1/14).mean()
    df["rsi"] = 100 * up / (up + dn)
    macd = df.close.ewm(span=12).mean() - df.close.ewm(span=26).mean()
    df["hist"] = (macd - macd.ewm(span=9).mean()).diff()
    pc = df.close.shift()
    tr = pd.concat([df.high - df.low, (df.high - pc).abs(), (df.low - pc).abs()], axis=1).max(axis=1)
    df["atr"] = tr.ewm(alpha=1/14).mean()
    df["vr"] = df.volume / df.volume.rolling(20).mean().shift()
    daily = df.groupby(day).agg(h=("high", "max"), l=("low", "min"), c=("close", "last"), o=("open", "first"))
    prev = daily.shift()
    for name, s in (("pdh", prev.h), ("pdl", prev.l), ("pdc", prev.c), ("dopen", daily.o)):
        df[name] = s.reindex(day).values
    first = df[df.index.time < time(9, 30)]
    g = first.groupby(first.index.normalize())
    df["orh"], df["orl"] = g.high.max().reindex(day).values, g.low.min().reindex(day).values
    return df


def market(nifty, vix, p=P):
    """+1 / -1 = Nifty direction that allows longs / shorts, 0 = no trade."""
    n, v = features(nifty), features(vix)
    state = pd.Series(0, index=n.index)
    state[(n.close > n.vwap) & (n.trend > 0)] = 1
    state[(n.close < n.vwap) & (n.trend < 0)] = -1
    calm = (v.close <= p.vix_max) & (v.close / v.pdc - 1 <= p.vix_jump)
    state[~calm.reindex(n.index).fillna(False).astype(bool)] = 0
    state[(n.dopen / n.pdc - 1).abs() > p.max_gap] = 0
    state[n.index.strftime("%Y-%m-%d").isin(C.EVENT_DAYS)] = 0
    return state


def signals(df, state, p=P):
    """Rows of closed 5m candles that pass every rule, with side, stop and target."""
    f = features(df)
    f["mkt"] = state.reindex(f.index).fillna(0)
    close_time = (f.index + pd.Timedelta(minutes=5)).time
    base = ((close_time >= p.first_close) & (close_time <= p.last_close) & (f.vr >= p.vol_ratio)
            & ((f.dopen / f.pdc - 1).abs() <= p.max_gap))
    pc, out = f.close.shift(), []
    for side, lv1, lv2, (lo, hi) in ((1, "orh", "pdh", p.rsi_long), (-1, "orl", "pdl", p.rsi_short)):
        brk = sum((side*(f.close - f[l]) > 0) & (side*(pc - f[l]) <= 0) for l in (lv1, lv2)) > 0
        s = f[base & brk & (f.mkt == side) & (f.trend == side) & (side*(f.close - f.vwap) > 0)
              & f.rsi.between(lo, hi) & (side*f["hist"] > 0)].copy()
        s["side"] = side
        s["stop"] = s.close - side*p.stop_atr*s.atr
        s["target"] = s.close + side*p.reward_r*p.stop_atr*s.atr
        out.append(s)
    return pd.concat(out).sort_index()

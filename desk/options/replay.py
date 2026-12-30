"""Replay of recorded option chain snapshots (records/NAME_YYYY-MM-DD.csv). Research only.

Snapshots are taken every 15 minutes while the Dashboard is open, so this premium backtest is
coarse: stops and targets are checked only at snapshot times, against the bid you could sell at.
"""
from datetime import time
from pathlib import Path
import pandas as pd
from ..core import charges

STOP, TARGET = 0.30, 0.65          # share of premium paid


def load(name="NIFTY", folder="records"):
    files = sorted(Path(folder).glob(f"{name}_*.csv"))
    if not files: return pd.DataFrame()
    df = pd.concat([pd.read_csv(f) for f in files], ignore_index=True)
    df["time"] = pd.to_datetime(df.time)
    return df.sort_values("time", ignore_index=True)


def atm_iv(snaps):
    """Average CE/PE IV (percent) at the strike nearest spot, per snapshot time."""
    out = {}
    for t, g in snaps.groupby("time"):
        k = g.strike.iloc[(g.strike - g.spot).abs().argmin()]
        iv = g[(g.strike == k) & (g.iv > 0)].iv
        if len(iv): out[t] = iv.mean()
    return pd.Series(out, dtype=float)


def iv_rank(snaps, current):
    """Where current ATM IV sits in recorded history, 0-100. None with under 20 snapshots."""
    hist = atm_iv(snaps)
    if len(hist) < 20: return None
    return round(100 * (hist < current).mean())


def pick(g, kind):
    """Strike to buy at one snapshot: delta nearest 0.5 among quoted strikes of that type."""
    s = g[(g.type == kind) & (g.ask > 0) & (g.bid > 0) & g.delta.abs().between(0.4, 0.6)]
    if s.empty: return None
    return s.loc[(s.delta.abs() - 0.5).abs().idxmin()]


def backtest(snaps, kind="CE", lot=1, entry_after=time(9, 45), exit_by=time(15, 0)):
    """One trade per day: buy at the first snapshot after entry_after, hold to stop/target/exit_by."""
    if snaps.empty: return pd.DataFrame()
    rows = []
    for day, d in snaps.groupby(snaps.time.dt.date):
        times = sorted(d.time.unique())
        first = [t for t in times if entry_after <= pd.Timestamp(t).time() < exit_by]
        if not first: continue
        row = pick(d[d.time == first[0]], kind)
        if row is None: continue
        entry, key = float(row.ask), (row.strike, row.type, row.expiry)
        path = d[(d.strike == key[0]) & (d.type == key[1]) & (d.expiry == key[2]) & (d.time > first[0])]
        px, end, why = None, None, "no later quote"
        for r in path.itertuples():
            px, end = float(r.bid), r.time
            if pd.Timestamp(r.time).time() >= exit_by: why = "time"; break
            if r.bid <= entry*(1 - STOP): why = "stop"; break
            if r.bid >= entry*(1 + TARGET): why = "target"; break
            why = "last snapshot"
        if px is None: continue
        cost = charges.round_trip(entry*lot, px*lot, "OPTION")
        rows.append({"day": day, "strike": key[0], "type": kind, "expiry": key[2], "entry": entry,
                     "exit": px, "exit_reason": why, "exit_time": end, "pnl_per_lot": round((px - entry)*lot - cost, 2)})
    return pd.DataFrame(rows)


def latest_bid(symbol, folder="records", max_age_min=20, now=None):
    """Bid for a journal option symbol like 'NIFTY 25000 CE 2027-01-05' from the newest snapshot."""
    try:
        name, strike, kind, expiry = symbol.split()
    except ValueError:
        return None
    s = load(name, folder)
    if s.empty: return None
    last = s[s.time == s.time.max()]
    if now is not None and (pd.Timestamp(now) - last.time.iloc[0]).total_seconds() > max_age_min*60: return None
    row = last[(last.strike == float(strike)) & (last.type == kind) & (last.expiry.astype(str) == expiry)]
    return float(row.bid.iloc[0]) if len(row) and row.bid.iloc[0] > 0 else None

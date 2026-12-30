"""Data checks. Any problem means DATA INVALID: no new trade ideas."""
from datetime import datetime, time
import pandas as pd
from .. import config as C

COLS = ("open", "high", "low", "close", "volume")


def problems(df, now, max_age_min=11, name="data"):
    """List of problems with a 5-minute candle frame; empty list means usable."""
    if df is None or len(df) == 0:
        return [f"{name}: no candles"]
    out = []
    missing = [c for c in COLS if c not in df.columns]
    if missing:
        return [f"{name}: missing columns {missing}"]
    last = df.iloc[-1]
    if last[list(COLS[:4])].isna().any() or (last[list(COLS[:4])] <= 0).any():
        out.append(f"{name}: last candle has missing or zero prices")
    if not (last.low <= min(last.open, last.close) and last.high >= max(last.open, last.close)):
        out.append(f"{name}: last candle high/low inconsistent")
    if df.index.has_duplicates:
        out.append(f"{name}: duplicate timestamps")
    if not df.index.is_monotonic_increasing:
        out.append(f"{name}: timestamps out of order")
    age = (pd.Timestamp(now) - df.index[-1]).total_seconds() / 60
    if age > max_age_min:
        out.append(f"{name}: last candle {age:.0f} min old")
    return out


def market_open(now: datetime):
    """NSE cash session, weekdays 09:15-15:30, excluding holidays in events.csv."""
    return (now.weekday() < 5 and now.strftime("%Y-%m-%d") not in C.HOLIDAYS
            and time(9, 15) <= now.time() <= time(15, 30))

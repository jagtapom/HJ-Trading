"""Paper journal: one CSV row per trade you actually took. Feeds the risk engine."""
import os
from datetime import date, datetime, time
import numpy as np, pandas as pd
from .. import config as C
from ..core import charges
from ..core.risk import Account, Closed, Limits, Position
from . import audit

FILE = "journal.csv"
COLS = ["symbol", "side", "qty", "entry", "stop", "target", "risk", "opened", "closed", "exit", "pnl",
        "horizon", "kind", "group", "expiry"]


def group_of(symbol):
    return C.STOCKS[symbol][1] if symbol in C.STOCKS else ("index" if "NIFTY" in symbol.upper() else symbol)


def load(path=FILE):
    if not os.path.exists(path): return pd.DataFrame(columns=COLS)
    j = pd.read_csv(path, dtype={"opened": str, "closed": str, "expiry": str})
    for col, default in (("horizon", "intraday"), ("kind", "STOCK"), ("expiry", None)):
        if col not in j: j[col] = default
        j[col] = j[col].where(j[col].notna(), default)
    if "group" not in j: j["group"] = None
    j["group"] = [g if isinstance(g, str) and g else group_of(s) for s, g in zip(j.symbol, j.group)]
    return j[COLS]


def add(row: dict, path=FILE):
    row = {c: row.get(c) for c in COLS}
    row["horizon"] = row["horizon"] or "intraday"
    row["kind"] = row["kind"] or "STOCK"
    row["group"] = row["group"] or group_of(row["symbol"])
    j = load(path)
    pd.concat([j, pd.DataFrame([row])], ignore_index=True).to_csv(path, index=False)
    audit.log("journal_open", **row)


def close(i, px, when: date, path=FILE):
    j = load(path)
    r = j.loc[i]
    s = 1 if r.side == "BUY" else -1
    buy, sell = (r.entry, px) if s > 0 else (px, r.entry)
    cost = charges.round_trip(r.qty*buy, r.qty*sell, r.kind)
    pnl = round(s*(px - r.entry)*r.qty - cost, 2)
    j["closed"] = j.closed.astype(object)
    j.loc[i, ["closed", "exit", "pnl"]] = [str(when), px, pnl]
    j.to_csv(path, index=False)
    audit.log("journal_close", symbol=r.symbol, exit=px, pnl=pnl, charges=cost)
    return pnl


def account(j, lim=Limits(), prices=None, kill=False):
    """Builds the risk Account. Open positions carry their live loss when a price is known."""
    prices = prices or {}
    done = j[j.closed.notna()]
    curve = lim.capital + done.pnl.astype(float).cumsum()
    peak = curve.cummax().clip(lower=lim.capital)
    opens = []
    for r in j[j.closed.isna()].itertuples():
        px = prices.get(r.symbol)
        live = (1 if r.side == "BUY" else -1)*(px - r.entry)*r.qty if px is not None else 0.0
        opens.append(Position(r.symbol, r.group, pd.Timestamp(r.opened).date(), float(r.risk),
                              float(r.qty*r.entry), float(live)))
    return Account(
        equity=float(curve.iloc[-1]) if len(curve) else lim.capital,
        peak_equity=float(peak.iloc[-1]) if len(peak) else lim.capital,
        open=opens,
        closed=[Closed(pd.Timestamp(r.opened).date(), pd.Timestamp(r.closed).date(), float(r.pnl))
                for r in done.itertuples()],
        drawdown_locked=bool(((peak - curve) >= lim.max_drawdown*peak).any()), kill_switch=kill)


def exit_reason(r, px, now: datetime):
    """Why an open journal trade should be closed now, or '' to hold."""
    s = 1 if r.side == "BUY" else -1
    if px is not None and s*(px - r.stop) <= 0: return "stop hit"
    if px is not None and s*(px - r.target) >= 0: return "target hit"
    if now.time() >= time(15, 0):
        if r.horizon != "swing": return "time exit"
        if np.busday_count(pd.Timestamp(r.opened).date(), now.date()) >= 1: return "day 2 time exit"
    if r.kind == "OPTION" and isinstance(r.expiry, str) and r.expiry <= str(now.date()):
        return "expiry day: close option"
    return ""

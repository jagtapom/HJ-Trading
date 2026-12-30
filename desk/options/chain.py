"""Option chain research. Produces no trade calls."""
from datetime import date
from math import sqrt
from pathlib import Path
import pandas as pd, requests
from .. import config as C

def _get(path, **params):
    r = requests.get(f"https://api.upstox.com/v2/option/{path}", params=params, timeout=15,
                     headers={"Accept": "application/json", "Authorization": f"Bearer {C.TOKEN}"})
    r.raise_for_status()
    return r.json()["data"]

def expiries(key):
    return sorted({c["expiry"] for c in _get("contract", instrument_key=key)
                   if c["expiry"] >= str(date.today())})


def lot_size(key, expiry):
    """Lot size from the exchange contract list (changes over time; never hard-coded)."""
    lots = {int(c["lot_size"]) for c in _get("contract", instrument_key=key)
            if c.get("expiry") == expiry and c.get("lot_size")}
    if len(lots) != 1: raise ValueError(f"Lot size unclear for {expiry}: {sorted(lots)}")
    return lots.pop()

def chain(key, expiry):
    rows = []
    for x in _get("chain", instrument_key=key, expiry_date=expiry):
        for kind, name in (("CE", "call_options"), ("PE", "put_options")):
            m, g = x[name]["market_data"], x[name].get("option_greeks") or {}
            rows.append({"strike": x["strike_price"], "type": kind, "spot": x["underlying_spot_price"],
                         "ltp": m.get("ltp"), "bid": m.get("bid_price"), "ask": m.get("ask_price"),
                         "volume": m.get("volume"), "oi": m.get("oi"), "prev_oi": m.get("prev_oi"),
                         "iv": g.get("iv"), "delta": g.get("delta"), "theta": g.get("theta")})
    return pd.DataFrame(rows)

def max_pain(df):
    def payout(k):
        itm = ((k - df.strike).where(df.type == "CE", df.strike - k)).clip(lower=0)
        return (itm * df.oi).sum()
    return min(df.strike.unique(), key=payout)

def summary(df):
    ce, pe = df[df.type == "CE"], df[df.type == "PE"]
    return {"pcr": round(pe.oi.sum() / ce.oi.sum(), 2) if ce.oi.sum() else None,
            "max_pain": float(max_pain(df)),
            "call_wall": float(ce.loc[ce.oi.idxmax(), "strike"]),
            "put_wall": float(pe.loc[pe.oi.idxmax(), "strike"])}

def liquid_strikes(df):
    mid = (df.bid + df.ask) / 2
    ok = (df.bid > 0) & ((df.ask - df.bid) / mid <= 0.01) & df.delta.abs().between(0.4, 0.6) & (df.volume > 0)
    return df[ok]

def strike_checks(row, days, iv_rank=None):
    """Reasons a strike is unsuitable to buy; empty list means it passes.

    iv in the chain is in percent, delta and theta per unit, theta per day.
    """
    no = []
    bid, ask = row.get("bid") or 0, row.get("ask") or 0
    if bid <= 0 or ask <= 0: no.append("No two-sided quote")
    elif (ask - bid) / ((ask + bid) / 2) > 0.01: no.append("Spread above 1%")
    delta = row.get("delta")
    if delta is None or delta != delta or not 0.4 <= abs(delta) <= 0.6: no.append("Delta outside 0.4-0.6")
    if not (row.get("volume") or 0) > 0: no.append("No volume today")
    theta, ltp = row.get("theta"), row.get("ltp") or ask
    if theta is not None and theta == theta and ltp and abs(theta) / ltp > 0.05:
        no.append("Time decay above 5% of premium per day")
    if days < 2: no.append("Less than 2 days to expiry")
    if iv_rank is not None and iv_rank > 80: no.append(f"IV high versus recorded history (rank {iv_rank:.0f})")
    return no


def expected_range(spot, vix, days):
    move = spot * vix / 100 * sqrt(max(days, 1) / 365)
    return round(spot - move), round(spot + move)

def snapshot(df, name, expiry, folder="records"):
    Path(folder).mkdir(exist_ok=True)
    path = Path(folder) / f"{name}_{date.today()}.csv"
    df.assign(time=pd.Timestamp.now(), expiry=expiry).to_csv(path, mode="a", index=False, header=not path.exists())
    return path

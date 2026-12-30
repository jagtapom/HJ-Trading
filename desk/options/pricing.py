"""Scenario estimates (Black-Scholes). Not market quotes."""
from math import erf, exp, log, sqrt
import pandas as pd

def price(spot, strike, days, iv, kind="CE", r=0.065):
    if days <= 0 or iv <= 0:
        return max(spot - strike, 0) if kind == "CE" else max(strike - spot, 0)
    t = days/365
    d1 = (log(spot/strike) + (r + iv*iv/2)*t) / (iv*sqrt(t))
    d2 = d1 - iv*sqrt(t)
    N = lambda x: 0.5*(1 + erf(x/sqrt(2)))
    if kind == "CE": return spot*N(d1) - strike*exp(-r*t)*N(d2)
    return strike*exp(-r*t)*N(-d2) - spot*N(-d1)

def scenarios(spot, strike, days, iv, kind, paid, lot, passed, charges=60):
    rows = {}
    for move in (-300, -150, 0, 150, 300):
        rows[f"Nifty {move:+}"] = {f"IV {c:+} pts": round(
            (price(spot+move, strike, days-passed, iv + c/100, kind) - paid)*lot - charges)
            for c in (-3, 0, 3)}
    return pd.DataFrame(rows).T


def implied_vol(premium, spot, strike, days, kind="CE", r=0.065):
    """IV (as a fraction) that reproduces the premium, by bisection. None if out of range."""
    intrinsic = max(spot - strike, 0) if kind == "CE" else max(strike - spot, 0)
    if days <= 0 or premium <= intrinsic: return None
    lo, hi = 0.001, 3.0
    if price(spot, strike, days, hi, kind, r) < premium: return None
    for _ in range(100):
        mid = (lo + hi) / 2
        if price(spot, strike, days, mid, kind, r) < premium: lo = mid
        else: hi = mid
    return round((lo + hi) / 2, 5)


def theta_per_day(spot, strike, days, iv, kind="CE"):
    """Estimated premium lost in one day if nothing else changes."""
    if days <= 1: return price(spot, strike, days, iv, kind) - price(spot, strike, 0, iv, kind)
    return price(spot, strike, days, iv, kind) - price(spot, strike, days - 1, iv, kind)

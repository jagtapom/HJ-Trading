"""Similar past setups (nearest neighbours on signal features). Context only, never a filter."""
import numpy as np, pandas as pd
from .backtest import FEATURES


def similar(history, current, k=20, features=FEATURES):
    """The k past setups closest to `current` (dict or Series), same side only, earlier in time."""
    h = history.dropna(subset=list(features) + ["r"])
    if "side" in current and "side" in h: h = h[h.side == current["side"]]
    if "time" in current and "time" in h: h = h[h.time < current["time"]]
    if h.empty: return h
    x = h[list(features)].to_numpy(float)
    mu, sd = x.mean(0), x.std(0)
    sd[sd == 0] = 1
    cur = np.array([float(current[f]) for f in features])
    dist = np.sqrt((((x - mu)/sd - (cur - mu)/sd) ** 2).sum(1))
    return h.assign(distance=dist).nsmallest(k, "distance")


def describe(near):
    if near is None or near.empty: return {"matches": 0}
    return {"matches": len(near), "win_%": round(100*(near.r > 0).mean(), 1),
            "avg_R": round(near.r.mean(), 2), "note": "Small samples mislead; context only"}

"""Snapshot recorder agent: saves the option chain every 15 minutes during market hours
while the Dashboard is open. The history feeds the premium backtest and IV rank."""
from datetime import datetime
from .. import config as C
from ..options import chain
from ..services import audit, health
from . import coordinator

INDICES = {"NIFTY": C.NIFTY}


def due(last: datetime | None, now: datetime, minutes=C.SNAPSHOT_MINUTES):
    return health.market_open(now) and (last is None or (now - last).total_seconds() >= minutes*60)


def record(now: datetime):
    """Records the nearest expiry of each index. Returns {name: error or ''}."""
    out = {}
    for name, key in INDICES.items():
        try:
            coordinator.option_research(name, key, chain.expiries(key)[0])
            out[name] = ""
        except Exception as e:          # one failed index must not stop the dashboard
            out[name] = f"{type(e).__name__}: {e}"
            audit.log("snapshot_failed", index=name, error=out[name])
    return out

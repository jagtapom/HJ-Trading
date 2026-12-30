"""Monitor agent: system health in one list of (check, ok, detail)."""
from datetime import datetime
from pathlib import Path
import pandas as pd
from .. import config as C
from ..services import audit, journal


def checks(now: datetime, journal_path=journal.FILE, records="records", audit_path=None):
    out = [("Upstox token set", bool(C.TOKEN), "" if C.TOKEN else "Add UPSTOX_TOKEN to .env"),
           ("Telegram configured", bool(C.TG_TOKEN and C.TG_CHAT), "" if C.TG_TOKEN and C.TG_CHAT
            else "Optional: TG_TOKEN and TG_CHAT in .env")]
    future = sorted(d for d in C.EVENT_DAYS | C.HOLIDAYS if d >= now.strftime("%Y-%m-%d"))
    out.append(("Event calendar has upcoming dates", bool(future),
                f"next {future[0]}" if future else "Add RBI, Budget, Fed and NSE holiday dates to events.csv"))
    try:
        j = journal.load(journal_path)
        out.append(("Journal readable", True, f"{len(j)} rows, {int(j.closed.isna().sum())} open"))
    except Exception as e:
        out.append(("Journal readable", False, f"{type(e).__name__}: {e}"))
    try:
        audit.log("health_check", path=audit_path)
        out.append(("Audit log writable", True, ""))
    except OSError as e:
        out.append(("Audit log writable", False, str(e)))
    snaps = sorted(Path(records).glob("*_*.csv"), key=lambda p: p.stat().st_mtime)
    if snaps:
        age = (now - datetime.fromtimestamp(snaps[-1].stat().st_mtime)).total_seconds()/3600
        out.append(("Option snapshots recorded", True, f"latest {snaps[-1].name}, {age:.1f} h ago"))
    else:
        out.append(("Option snapshots recorded", False, "None yet: keep the Dashboard open in market hours"))
    fails = [r for r in audit.read(audit_path) if r.get("event") in ("alert_failed", "snapshot_failed", "data_invalid")
             and str(r.get("time", "")) >= str(pd.Timestamp(now).normalize().date())]
    out.append(("No failures logged today", not fails, f"{len(fails)} failures" if fails else ""))
    return out


def token_works():
    """Calls Upstox once. Returns (ok, detail)."""
    from ..data import upstox
    try:
        df = upstox.today(C.NIFTY)
        return True, f"Nifty last candle {df.index[-1]}" if len(df) else "Connected, no candles today"
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"

import csv, os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_env = ROOT / ".env"
if _env.exists():
    for line in _env.read_text(encoding="utf-8-sig").splitlines():
        k, sep, v = line.partition("=")
        if sep and not k.startswith("#") and v.strip(): os.environ.setdefault(k.strip(), v.strip())
TOKEN = os.getenv("UPSTOX_TOKEN", "")
TG_TOKEN, TG_CHAT = os.getenv("TG_TOKEN", ""), os.getenv("TG_CHAT", "")
NEWS_FEEDS = [u.strip() for u in os.getenv("NEWS_FEEDS", "").split(",") if u.strip()]
NIFTY, VIX, BANKNIFTY = "NSE_INDEX|Nifty 50", "NSE_INDEX|India VIX", "NSE_INDEX|Nifty Bank"
SNAPSHOT_MINUTES = 15       # option chain recorder interval while the Dashboard is open


def load_events(path=ROOT / "events.csv"):
    """events.csv rows: date,name,type  (type = event or holiday)."""
    if not Path(path).exists(): return []
    with open(path, encoding="utf-8-sig") as f:
        return [r for r in csv.DictReader(f) if (r.get("date") or "").strip()]


EVENTS = load_events()
EVENT_DAYS = {r["date"].strip() for r in EVENTS if (r.get("type") or "event").strip().lower() == "event"}
HOLIDAYS = {r["date"].strip() for r in EVENTS if (r.get("type") or "").strip().lower() == "holiday"}
STOCKS = {  # symbol: (Upstox key, correlated group)
    "RELIANCE": ("NSE_EQ|INE002A01018", "energy"), "HDFCBANK": ("NSE_EQ|INE040A01034", "bank"),
    "ICICIBANK": ("NSE_EQ|INE090A01021", "bank"), "SBIN": ("NSE_EQ|INE062A01020", "bank"),
    "AXISBANK": ("NSE_EQ|INE238A01034", "bank"), "INFY": ("NSE_EQ|INE009A01021", "it"),
    "TCS": ("NSE_EQ|INE467B01029", "it"), "BHARTIARTL": ("NSE_EQ|INE397D01024", "telecom"),
    "ITC": ("NSE_EQ|INE154A01025", "fmcg"), "LT": ("NSE_EQ|INE018A01030", "infra"),
}

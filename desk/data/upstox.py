from datetime import date, timedelta
from urllib.parse import quote
import pandas as pd, requests
from .. import config as C

BASE = "https://api.upstox.com/v3/historical-candle"

def _get(path):
    r = requests.get(f"{BASE}/{path}", timeout=15, headers={
        "Accept": "application/json", "Authorization": f"Bearer {C.TOKEN}"})
    r.raise_for_status()
    return r.json()["data"]["candles"]

def _frame(rows):
    df = pd.DataFrame([x[:6] for x in rows], columns=["t", "open", "high", "low", "close", "volume"])
    df["t"] = pd.to_datetime(df.t, utc=True).dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    return df.set_index("t").sort_index()

def history(key, months=6):
    rows, end = [], date.today() - timedelta(days=1)
    for _ in range(months):
        rows += _get(f"{quote(key)}/minutes/5/{end}/{end - timedelta(days=27)}")
        end -= timedelta(days=28)
    return _frame(rows)

def today(key):
    return _frame(_get(f"intraday/{quote(key)}/minutes/5"))

"""Sentiment scores for context only. They never change a trade decision."""
import re
from pathlib import Path
import pandas as pd

POS = {"surge", "rally", "gain", "gains", "jumps", "rises", "record", "beat", "beats", "upgrade", "strong",
       "growth", "buy", "bullish", "inflow", "inflows", "cut", "eases", "optimism", "recovery"}
NEG = {"fall", "falls", "slump", "drop", "drops", "crash", "plunge", "miss", "misses", "downgrade", "weak",
       "sell", "selloff", "bearish", "outflow", "outflows", "hike", "fears", "war", "tension",
       "probe", "default", "loss", "losses", "slowdown", "inflation", "tariff", "tariffs"}
FLOWS = "records/fii_dii.csv"      # date,fii_net,dii_net   (₹ crore, from NSE's daily report)


def score(headlines):
    """-1 (all negative) to +1 (all positive) from simple word counts; 0 with no signal."""
    pos = neg = 0
    for h in headlines:
        words = set(re.findall(r"[a-z]+", h.lower()))
        pos += len(words & POS); neg += len(words & NEG)
    return round((pos - neg) / (pos + neg), 2) if pos + neg else 0.0


def load_flows(path=FLOWS):
    if not Path(path).exists(): return pd.DataFrame(columns=["date", "fii_net", "dii_net"])
    return pd.read_csv(path, parse_dates=["date"]).sort_values("date", ignore_index=True)


def add_flow(day, fii_net, dii_net, path=FLOWS):
    f = load_flows(path)
    f = f[f.date != pd.Timestamp(day)]
    f = pd.concat([f, pd.DataFrame([{"date": pd.Timestamp(day), "fii_net": fii_net, "dii_net": dii_net}])])
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    f.sort_values("date").to_csv(path, index=False, date_format="%Y-%m-%d")


def flow_score(flows, days=5):
    """-1 to +1 from the last few days of combined FII+DII net flow, scaled by its typical size."""
    if len(flows) < 2: return 0.0
    net = flows.fii_net + flows.dii_net
    scale = net.abs().mean()
    return round(max(-1.0, min(1.0, net.tail(days).mean() / scale)), 2) if scale else 0.0

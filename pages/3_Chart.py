from datetime import date
import altair as alt, pandas as pd, streamlit as st
from desk import config as C
from desk.analysis import strategy
from desk.data import upstox
from desk.services import journal

st.title("Price chart and trade detail")


@st.cache_data(ttl=300, show_spinner="Loading candles...")
def candles(key, day):
    months = min(6, max(1, (date.today() - day).days // 28 + 1))
    df = upstox.history(key, months)
    try: df = pd.concat([df, upstox.today(key)])
    except Exception: pass                     # outside market hours the intraday call can be empty
    return strategy.features(df[~df.index.duplicated(keep="last")].sort_index())


def chart(f, lines):
    f = f.reset_index().rename(columns={"t": "time", "index": "time"})
    base = alt.Chart(f).encode(x=alt.X("time:T", title=None))
    color = alt.condition("datum.open <= datum.close", alt.value("#2e7d32"), alt.value("#c62828"))
    wick = base.mark_rule().encode(y=alt.Y("low:Q", scale=alt.Scale(zero=False), title="Price"), y2="high:Q", color=color)
    body = base.mark_bar(width=4).encode(y="open:Q", y2="close:Q", color=color,
                                         tooltip=["time:T", "open", "high", "low", "close", "volume"])
    vwap = base.mark_line(color="#1565c0", strokeDash=[2, 2]).encode(y="vwap:Q")
    lv = pd.DataFrame([{"level": k, "price": v} for k, v in lines.items() if v == v and v is not None])
    rules = alt.Chart(lv).mark_rule(strokeDash=[6, 3]).encode(y="price:Q", color=alt.Color("level:N"),
                                                               tooltip=["level", "price"])
    text = alt.Chart(lv).mark_text(align="left", dx=4, dy=-6).encode(y="price:Q", text="level:N", x=alt.value(0))
    return (wick + body + vwap + rules + text).properties(height=480).interactive()


j = journal.load()
mode = st.radio("Show", ["Any symbol", "A journal trade"], horizontal=True)
if mode == "A journal trade" and len(j[j.kind == "STOCK"]):
    stocks = j[j.kind == "STOCK"]
    i = st.selectbox("Trade", stocks.index[::-1],
                     format_func=lambda i: f"{j.opened[i]} {j.side[i]} {j.symbol[i]} ({'open' if pd.isna(j.closed[i]) else 'closed'})")
    r = j.loc[i]
    sym, day = r.symbol, pd.Timestamp(r.opened).date()
    risk_per_unit = abs(r.entry - r.stop)
    detail = {"side": r.side, "qty": r.qty, "entry": r.entry, "stop": r.stop, "target": r.target,
              "planned risk ₹": r.risk, "horizon": r.horizon, "opened": r.opened, "closed": r.closed,
              "exit": r.exit, "net P&L ₹": r.pnl,
              "R multiple": round(float(r.pnl)/float(r.risk), 2) if pd.notna(r.pnl) and r.risk else None,
              "reward:risk planned": round(abs(r.target - r.entry)/risk_per_unit, 2) if risk_per_unit else None}
    st.json({k: (None if pd.isna(v) else v) if not isinstance(v, str) else v for k, v in detail.items()})
    extra = {"entry": r.entry, "stop": r.stop, "target": r.target} | ({"exit": r.exit} if pd.notna(r.exit) else {})
else:
    if mode == "A journal trade": st.info("No stock trades in the journal yet.")
    sym = st.selectbox("Symbol", ["NIFTY"] + list(C.STOCKS))
    day = st.date_input("Day", date.today())
    extra = {}
key = C.NIFTY if sym == "NIFTY" else C.STOCKS[sym][0]
try:
    f = candles(key, day)
    days = sorted(set(f.index.date))
    show = day if day in days else days[-1]
    if show != day: st.caption(f"No candles for {day}; showing {show}")
    g = f[f.index.date == show]
    last = g.iloc[-1]
    lines = {"PDH": last.pdh, "PDL": last.pdl, "ORH": last.orh, "ORL": last.orl} | extra
    st.altair_chart(chart(g, lines), width="stretch")
    st.caption("Dotted blue = VWAP. PDH/PDL = previous day high/low, ORH/ORL = 09:15-09:30 range.")
    st.dataframe(g[["open", "high", "low", "close", "volume", "vwap", "rsi", "vr", "trend"]].round(2))
except Exception as e:
    st.error(f"Data unavailable: {type(e).__name__}: {e}")

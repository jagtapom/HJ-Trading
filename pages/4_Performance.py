import streamlit as st
from desk.analysis import performance
from desk.services import journal

st.title("Paper trading performance")
j = journal.load()
capital = st.number_input("Starting capital ₹", 10000, value=100000, step=10000)
s = performance.stats(j)
if not s["trades"]:
    st.info("No closed trades yet. Close trades in the Journal tab on the main page.")
else:
    cols = st.columns(4)
    for c, k in zip(cols * 2, ["trades", "win_%", "net_pnl", "avg_R", "profit_factor", "max_drawdown",
                               "expectancy_per_trade", "worst_losing_streak"]):
        c.metric(k.replace("_", " "), s[k] if s[k] is not None else "-")
    if s["trades"] < 30: st.warning(f"Only {s['trades']} closed trades: too few to judge the rules.")
    st.line_chart(performance.equity_curve(j, capital).rename("equity"))
    for by in ("symbol", "horizon", "kind", "side"):
        st.write(f"By {by}"); st.dataframe(performance.breakdown(j, by))
    c = performance.closed(j)
    st.write("By weekday"); st.dataframe(performance.breakdown(c.assign(weekday=c.closed_day.dt.day_name()), "weekday"))
    st.write("R multiples"); st.bar_chart(c.r.round(1).value_counts().sort_index())

import streamlit as st
from desk import config as C
from desk.analysis import backtest, feedback
from desk.data import upstox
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

st.divider()
st.subheader("Learning / Rule Feedback")
report = feedback.closed_report(j)
st.caption("Manual trades become feedback after they are closed. Suggestions never change live rules automatically.")
m1, m2, m3 = st.columns(3)
m1.metric("Closed trades", report["closed_trades"])
m2.metric("Minimum for recommendations", report["minimum_trades"])
m3.metric("Feedback status", "Ready" if report["ready"] else f"Need {report['remaining']} more")
for suggestion in report["suggestions"]: st.info(suggestion)
if len(j[j.closed.notna()]):
    st.write("Closed-trade statistics")
    st.json(report["stats"])
    if not report["by_side"].empty: st.dataframe(report["by_side"], hide_index=True)
    if not report["by_symbol"].empty: st.dataframe(report["by_symbol"], hide_index=True)

if st.button("Analyze rule candidates", disabled=not report["ready"]):
    try:
        with st.spinner("Building six-month rule candidates..."):
            h = {s: upstox.history(v[0]) for s, v in C.STOCKS.items()}
            nifty, vix = upstox.history(C.NIFTY), upstox.history(C.VIX)
            tuning = backtest.tune(h, nifty, vix, {s: v[1] for s, v in C.STOCKS.items()})
        st.write("All candidates, ranked on the earlier period")
        st.dataframe(tuning, hide_index=True)
        viable = feedback.viable_tuning_candidates(tuning)
        if viable.empty:
            st.warning("No candidate has enough positive unseen-period results to recommend.")
        else:
            st.success("Candidates with positive unseen-period results. Review them manually before changing Params.")
            st.dataframe(viable.head(5), hide_index=True)
    except Exception as e:
        st.error(f"Feedback analysis unavailable: {type(e).__name__}: {e}")

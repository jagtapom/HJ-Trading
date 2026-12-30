from datetime import datetime
from zoneinfo import ZoneInfo
import pandas as pd, streamlit as st
from desk import config as C
from desk.agents import monitor
from desk.services import alerts, audit

st.title("System")
now = datetime.now(ZoneInfo("Asia/Kolkata")).replace(tzinfo=None)

st.subheader("Health checks")
rows = monitor.checks(now)
st.dataframe(pd.DataFrame(rows, columns=["check", "ok", "detail"]), hide_index=True)
if st.button("Test Upstox connection"):
    ok, detail = monitor.token_works()
    (st.success if ok else st.error)(detail)
if st.button("Send Telegram test alert"):
    ok, err = alerts.telegram(f"Trading desk test alert {now:%H:%M}")
    (st.success("Sent") if ok else st.error(err))

st.subheader("Event calendar (events.csv)")
st.caption("High-impact days (type=event) block new intraday trades; holidays mark the market closed. "
           "Restart the app after editing events.csv.")
st.dataframe(pd.DataFrame(C.EVENTS), hide_index=True)

st.subheader("Audit log")
log = pd.DataFrame(audit.read(last=1000))
if log.empty:
    st.info("Empty")
else:
    kinds = st.multiselect("Events", sorted(log.event.unique()), default=sorted(log.event.unique()))
    st.dataframe(log[log.event.isin(kinds)].iloc[::-1], hide_index=True)

from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import numpy as np, pandas as pd, streamlit as st
from desk import config as C
from desk.agents import ai, coordinator
from desk.analysis import regime, sentiment, strategy, swing
from desk.core.risk import Limits, check
from desk.data import news, upstox
from desk.options import chain, ideas, replay
from desk.services import audit, journal

st.title("Research (paper only, no live orders)")
now = lambda: datetime.now(ZoneInfo("Asia/Kolkata")).replace(tzinfo=None)
lim = Limits()
a, b, c, d = st.tabs(["Option chain and CE/PE ideas", "Premium replay", "1-2 day stocks", "Sentiment and AI"])

with a:
    name = st.selectbox("Index", ["NIFTY", "BANKNIFTY"])
    key = C.NIFTY if name == "NIFTY" else C.BANKNIFTY
    try:
        expiry = st.selectbox("Expiry", chain.expiries(key))
        if st.button("Analyse, record snapshot and check strikes"):
            report, df = coordinator.option_research(name, key, expiry)
            st.json(report)
            days = (date.fromisoformat(expiry) - date.today()).days
            snaps = replay.load(name)
            atm = replay.atm_iv(df.assign(time=pd.Timestamp.now()))
            rank = replay.iv_rank(snaps, float(atm.iloc[-1])) if len(atm) else None
            st.caption(f"IV rank vs recorded history: {rank if rank is not None else 'needs 20+ snapshots'}")
            near = df[(df.strike - df.spot).abs() <= 300].copy()
            near["checks"] = ["; ".join(chain.strike_checks(r, days, rank)) or "PASS" for r in near.to_dict("records")]
            st.write("Near-the-money strikes and why each passes or fails")
            st.dataframe(near, hide_index=True)

            st.subheader("Paper CE/PE idea")
            if name != "NIFTY":
                st.info("CE/PE ideas use the Nifty market filter, so they are offered for NIFTY only.")
            else:
                nifty, vix = upstox.history(C.NIFTY, 1), upstox.history(C.VIX, 1)
                nifty = pd.concat([nifty, upstox.today(C.NIFTY)]); vix = pd.concat([vix, upstox.today(C.VIX)])
                nifty = nifty[~nifty.index.duplicated(keep="last")]; vix = vix[~vix.index.duplicated(keep="last")]
                state = int(strategy.market(nifty, vix).iloc[-1])
                reg, reg_why = regime.label(nifty, vix)
                st.caption(f"Regime: {reg} ({reg_why})")
                if regime.blocks_trading(reg): state = 0
                lot = chain.lot_size(key, expiry)
                idea, why = ideas.idea(name, state, df, expiry, lot, date.today(), rank)
                if idea is None:
                    st.warning("No option idea: " + "; ".join(why))
                else:
                    acct = journal.account(journal.load(), lim)
                    acct.data_ok = True
                    dec = check(idea, acct, date.today(), lim)
                    audit.log("option_idea", symbol=idea.symbol, entry=idea.entry, stop=idea.stop, target=idea.target,
                              allowed=dec.allowed, reasons=dec.reasons, lot=lot)
                    msg = (f"BUY {idea.symbol} at ~{idea.entry:.2f}, SL {idea.stop:.2f}, target {idea.target:.2f}, "
                           f"lot {lot}, qty {dec.qty}")
                    if dec.allowed:
                        st.success(f"PAPER {msg} | planned risk ₹{dec.planned_risk:,.0f}")
                        st.session_state.option_idea = (idea, dec)
                    else:
                        st.warning(f"AVOID {msg}: {'; '.join(dec.reasons)}")
        if "option_idea" in st.session_state and st.button("I took this option trade (paper)"):
            idea, dec = st.session_state.pop("option_idea")
            journal.add({"symbol": idea.symbol, "side": "BUY", "qty": dec.qty, "entry": idea.entry, "stop": idea.stop,
                         "target": idea.target, "risk": dec.planned_risk, "opened": str(date.today()),
                         "horizon": "intraday", "kind": "OPTION", "group": "index", "expiry": str(idea.expiry)})
            st.success("Added to journal")
    except Exception as e:
        st.error(f"Data unavailable: {type(e).__name__}: {e}")

with b:
    name = st.selectbox("Recorded index", ["NIFTY", "BANKNIFTY"], key="rp")
    snaps = replay.load(name)
    if snaps.empty:
        st.info("No snapshots yet. Keep the Dashboard open in market hours; it records every 15 minutes.")
    else:
        days = sorted(snaps.time.dt.date.unique())
        st.caption(f"{len(snaps.time.unique())} snapshots over {len(days)} days ({days[0]} to {days[-1]}). "
                   "Judge the premium backtest only after several weeks.")
        lot = st.number_input("Lot size", 1, value=65, key="rplot")
        for kind in ("CE", "PE"):
            t = replay.backtest(snaps, kind, lot)
            st.write(f"{kind}: {len(t)} trades, net ₹{t.pnl_per_lot.sum():,.0f} per lot" if len(t) else f"{kind}: no trades yet")
            if len(t): st.dataframe(t, hide_index=True)
        iv = replay.atm_iv(snaps)
        if len(iv): st.line_chart(iv.rename("ATM IV %"))
        day = st.selectbox("Replay a day", days[::-1])
        times = sorted(snaps[snaps.time.dt.date == day].time.unique())
        t = st.select_slider("Snapshot", times, format_func=lambda x: pd.Timestamp(x).strftime("%H:%M"))
        st.dataframe(snaps[snaps.time == t], hide_index=True)

with c:
    st.caption(f"Next-open entry, {swing.STOP_ATR} ATR stop, {swing.REWARD_R}R target, exit at day-2 close, "
               f"skip if the open gaps over {swing.GAP_ATR} ATR. Half normal risk. Shares the daily limits.")
    if st.button("Scan and backtest"):
        results, found = [], []
        acct = journal.account(journal.load(), lim)
        acct.data_ok = True
        for sym, (key, group) in C.STOCKS.items():
            try:
                df = swing.daily(key)
                last = swing.features(df).iloc[-1]
                results += swing.trades(df)
                if last.setup:
                    idea = swing.idea(sym, group, last)
                    found.append((idea, check(idea, acct, date.today(), swing.limits(lim))))
            except Exception as e:
                st.warning(f"{sym}: {e}")
        st.session_state.swing = found
        st.json(swing.validate(results))
        audit.log("swing_scan", setups=[i.symbol for i, _ in found], **{"trades": len(results)})
    for n, (idea, dec) in enumerate(st.session_state.get("swing", [])):
        msg = f"BUY {idea.symbol} ~{idea.entry:.2f} SL {idea.stop:.2f} target {idea.target:.2f} qty {dec.qty}"
        if not dec.allowed:
            st.warning(f"AVOID {msg}: {'; '.join(dec.reasons)}"); continue
        st.success(f"PAPER 1-2 day {msg} | planned risk ₹{dec.planned_risk:,.0f}. Enter at next open only if it "
                   f"is within the gap rule.")
        if st.button("I took this trade", key=f"sw{n}"):
            journal.add({"symbol": idea.symbol, "side": "BUY", "qty": dec.qty, "entry": idea.entry, "stop": idea.stop,
                         "target": idea.target, "risk": dec.planned_risk, "opened": str(now().date()),
                         "horizon": "swing", "kind": "STOCK", "group": idea.group})
            st.success("Added to journal")

with d:
    st.caption("Context only: sentiment never changes a trade decision.")
    feeds = st.text_input("RSS feeds (comma separated; set NEWS_FEEDS in .env to keep them)", ",".join(C.NEWS_FEEDS))
    pasted = st.text_area("Or paste headlines, one per line")
    if st.button("Score headlines"):
        heads, errs = news.headlines([u.strip() for u in feeds.split(",") if u.strip()])
        heads += [h for h in pasted.splitlines() if h.strip()]
        for e in errs: st.warning(e)
        st.metric("Headline score (-1 to +1)", sentiment.score(heads))
        st.write(heads)
        st.session_state.heads = heads
    st.subheader("FII / DII net flows (₹ crore)")
    x, y, z = st.columns(3)
    fday = x.date_input("Date", date.today())
    fii = y.number_input("FII net", value=0.0, step=100.0)
    dii = z.number_input("DII net", value=0.0, step=100.0)
    if st.button("Save flows"):
        sentiment.add_flow(fday, fii, dii); st.success("Saved")
    flows = sentiment.load_flows()
    if len(flows):
        st.metric("Flow score, last 5 days (-1 to +1)", sentiment.flow_score(flows))
        st.bar_chart(flows.set_index("date")[["fii_net", "dii_net"]])
    st.subheader("AI agents (optional, paid)")
    if st.button("AI sentiment on these headlines") and st.session_state.get("heads"):
        st.write(ai.sentiment("\n".join(st.session_state.heads)))
    if st.button("Review my journal"):
        p = Path(journal.FILE)
        st.write(ai.coach(p.read_text()) if p.exists() else "No journal yet.")

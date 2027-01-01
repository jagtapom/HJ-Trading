from datetime import datetime
from zoneinfo import ZoneInfo
import pandas as pd, streamlit as st
from desk import config as C
from desk.agents import coordinator, recorder
from desk.analysis import backtest, patterns
from desk.core import charges
from desk.core.risk import Limits
from desk.data import upstox as data
from desk.options import pricing as options, replay
from desk.services import alerts, audit, health, journal

st.set_page_config(page_title="Trading desk (paper)", layout="wide")
now = lambda: datetime.now(ZoneInfo("Asia/Kolkata")).replace(tzinfo=None)
GROUPS = {s: v[1] for s, v in C.STOCKS.items()}


def alert(key, msg):
    sent = st.session_state.setdefault("sent", set())
    if key in sent: return
    sent.add(key); st.toast(msg)
    ok, err = alerts.telegram(msg)
    if not ok and C.TG_TOKEN: st.warning(err)


@st.cache_data(ttl=6*3600, show_spinner="Loading six months of candles...")
def history(day):
    keys = {s: v[0] for s, v in C.STOCKS.items()} | {"_nifty": C.NIFTY, "_vix": C.VIX}
    return {name: data.history(k) for name, k in keys.items()}


@st.cache_data(ttl=6*3600, show_spinner="Building past setups...")
def past_setups(day):
    h = history(day)
    return backtest.setups({s: h[s] for s in C.STOCKS}, h["_nifty"], h["_vix"], GROUPS)


st.sidebar.header("Settings")
lim = Limits(capital=st.sidebar.number_input("Capital ₹", 10000, value=100000, step=10000),
             risk_per_trade=st.sidebar.slider("Risk per trade %", 0.25, 2.0, 1.0, 0.25)/100)
kill = st.sidebar.toggle("Kill switch")
if kill != st.session_state.get("kill_logged", False):
    st.session_state.kill_logged = kill; audit.log("kill_switch", on=kill)
record_options = st.sidebar.toggle("Record option snapshots every 15 min", value=True)


@st.fragment(run_every="60s")
def live():
    t = now()
    j = journal.load()
    try:
        hist = history(t.date())
        def join(name, key):
            df = pd.concat([hist[name], data.today(key)])
            df = df[~df.index.duplicated(keep="last")].sort_index()
            return df[df.index + pd.Timedelta(minutes=5) <= t]
        nifty, vix = join("_nifty", C.NIFTY), join("_vix", C.VIX)
        frames = {s: join(s, v[0]) for s, v in C.STOCKS.items()}
    except Exception as e:
        audit.log("data_invalid", error=f"{type(e).__name__}: {e}")
        st.error(f"DATA INVALID: NO NEW TRADE IDEAS ({type(e).__name__}: {e})"); return

    prices = {s: float(df.close.iloc[-1]) for s, df in frames.items()}
    for r in j[(j.closed.isna()) & (j.kind == "OPTION")].itertuples():
        prices[r.symbol] = replay.latest_bid(r.symbol, now=t)
    acct = journal.account(j, lim, prices, kill)
    res = coordinator.scan(frames, nifty, vix, acct, lim, t, GROUPS, st.session_state.setdefault("logged", set()))
    open_loss = sum(min(p.open_pnl, 0) for p in acct.open)

    a, b, c, d, e = st.columns(5)
    a.metric("Regime", res["regime"], help=res["regime_reason"])
    a.caption(res["regime_reason"])
    b.metric("Market filter", "Stale" if res["data_problems"] else
             {1: "Longs only", -1: "Shorts only", 0: "No trade"}[res["state"]])
    c.metric("India VIX", f"{vix.close.iloc[-1]:.2f}")
    d.metric("Paper equity", f"₹{acct.equity:,.0f}")
    e.metric("Open loss counted in limits", f"₹{open_loss:,.0f}")
    if res["regime"] == "Shock": st.error("SHOCK REGIME: no new trades")
    if not health.market_open(t): st.info("Market closed (NSE 09:15-15:30, weekdays, holidays in events.csv)")
    for p in res["data_problems"]: st.warning(p)

    for r in j[j.closed.isna()].itertuples():          # exit alerts
        why = journal.exit_reason(r, prices.get(r.symbol), t)
        if why:
            st.error(f"EXIT {r.symbol}: {why}"); alert((r.symbol, r.opened, why), f"EXIT {r.symbol}: {why}")

    for sig in res["signals"]:
        sym = sig["symbol"]
        text = f"{sig['side']} {sym} qty {sig['qty']} entry ~{sig['entry']:.2f} SL {sig['stop']:.2f} target {sig['target']:.2f}"
        if not sig["allowed"]:
            st.warning(f"AVOID {sym}: {'; '.join(sig['reasons'])}"); continue
        st.success(f"PAPER {text}  |  planned risk ₹{sig['planned_risk']:,.0f}")
        alert((sym, sig["candle"]), f"PAPER {text}")
        with st.expander(f"Similar past setups: {sym}"):
            try:
                f = sig["features"]
                cur = {"side": 1 if sig["side"] == "BUY" else -1, "rsi": f["rsi"], "vr": f["vr"],
                       "atr_pct": f["atr"]/f["close"], "vwap_gap": (f["close"] - f["vwap"])/f["atr"]*(1 if sig["side"] == "BUY" else -1),
                       "hist": f["hist"]*(1 if sig["side"] == "BUY" else -1)}
                near = patterns.similar(past_setups(t.date()), cur)
                st.json(patterns.describe(near))
                st.dataframe(near, hide_index=True)
            except Exception as ex:
                st.caption(f"Unavailable: {ex}")
        if st.button("I took this trade", key=f"{sym}{sig['candle']}"):
            journal.add({"symbol": sym, "side": sig["side"], "qty": sig["qty"], "entry": sig["entry"],
                         "stop": sig["stop"], "target": sig["target"], "risk": sig["planned_risk"],
                         "opened": str(t.date()), "horizon": "intraday", "kind": "STOCK", "group": sig["group"]})
            st.rerun()
    if not res["signals"]:
        st.info("No setup on the last closed candle.")
        if res.get("near_misses"):
            with st.expander("Why the latest candles did not qualify"):
                st.dataframe(pd.DataFrame(res["near_misses"]), hide_index=True)
    st.caption(f"Updated {t:%H:%M:%S} IST")


@st.fragment(run_every="60s")
def snapshots():
    if not record_options: return
    t = now()
    if recorder.due(st.session_state.get("last_snapshot"), t):
        st.session_state.last_snapshot = t
        failed = {k: v for k, v in recorder.record(t).items() if v}
        for k, v in failed.items(): st.warning(f"Option snapshot {k} failed: {v}")
    last = st.session_state.get("last_snapshot")
    st.caption(f"Option snapshots: {'last ' + format(last, '%H:%M') if last else 'none this session'} "
               f"(every {C.SNAPSHOT_MINUTES} min in market hours)")


st.markdown(
    """
    <style>
    .hj-brand {
        margin: 0 0 1.25rem 0;
        padding: 1.25rem 1.6rem;
        border: 1px solid rgba(77, 208, 225, 0.28);
        border-radius: 16px;
        background: linear-gradient(135deg, #0b1f33 0%, #123b52 55%, #0f766e 100%);
        box-shadow: 0 10px 28px rgba(4, 24, 40, 0.22);
    }
    .hj-brand h1 {
        margin: 0;
        color: #f8fafc;
        font-size: clamp(2rem, 4vw, 3rem);
        font-weight: 800;
        letter-spacing: 0.04em;
        line-height: 1.1;
    }
    .hj-brand p {
        margin: 0.45rem 0 0;
        color: #b9e6ec;
        font-size: 0.95rem;
    }
    </style>
    <div class="hj-brand">
        <h1>HJ-Trading</h1>
        <p>Paper trading desk · research, risk, and market monitoring</p>
    </div>
    """,
    unsafe_allow_html=True,
)

t1, t2, t3, t4 = st.tabs(["Dashboard", "Journal", "Backtest", "Option simulator"])
with t1:
    live(); snapshots()
with t2:
    j = journal.load()
    with st.expander("Add a manual trade to the journal"):
        st.caption("Use this for a trade you took outside an app-generated signal. This records the trade only and does not place an order.")
        with st.form("manual_journal_entry"):
            a, b, c, d = st.columns(4)
            manual_symbol = a.text_input("Symbol", placeholder="SBIN or NIFTY 25000 CE 2027-01-05")
            manual_side = b.selectbox("Side", ["BUY", "SELL"])
            manual_kind = c.selectbox("Type", ["STOCK", "OPTION"])
            manual_horizon = d.selectbox("Horizon", ["intraday", "swing"])
            a, b, c, d = st.columns(4)
            manual_qty = a.number_input("Quantity", min_value=1, value=1, step=1)
            manual_entry = b.number_input("Entry price", min_value=0.01, value=100.0, step=0.05)
            manual_stop = c.number_input("Stop price", min_value=0.01, value=95.0, step=0.05)
            manual_target = d.number_input("Target price", min_value=0.01, value=110.0, step=0.05)
            a, b, c = st.columns(3)
            manual_opened = a.date_input("Opened", value=now().date())
            manual_group = b.text_input("Risk group (optional)", placeholder="bank, it, index")
            manual_expiry = c.text_input("Expiry (options, YYYY-MM-DD)")
            save_manual = st.form_submit_button("Save manual trade")
        if save_manual:
            direction = 1 if manual_side == "BUY" else -1
            if not manual_symbol.strip():
                st.error("Enter a symbol.")
            elif direction * (manual_entry - manual_stop) <= 0:
                st.error("The stop must be below entry for BUY or above entry for SELL.")
            elif direction * (manual_target - manual_entry) <= 0:
                st.error("The target must be above entry for BUY or below entry for SELL.")
            elif manual_kind == "OPTION" and not manual_expiry.strip():
                st.error("Enter an expiry date for an option trade.")
            else:
                expiry = manual_expiry.strip() or None
                if expiry:
                    try:
                        expiry = str(pd.Timestamp(expiry).date())
                    except Exception:
                        expiry = None
                        st.error("Expiry must use YYYY-MM-DD format.")
                if manual_kind != "OPTION": expiry = None
                if manual_kind == "OPTION" and expiry is None:
                    st.stop()
                journal.add({
                    "symbol": manual_symbol.strip().upper(), "side": manual_side,
                    "qty": int(manual_qty), "entry": float(manual_entry),
                    "stop": float(manual_stop), "target": float(manual_target),
                    "risk": round(abs(manual_entry - manual_stop) * manual_qty, 2),
                    "opened": str(manual_opened), "horizon": manual_horizon,
                    "kind": manual_kind, "group": manual_group.strip(), "expiry": expiry,
                })
                st.success("Manual trade added to the journal.")
                st.rerun()
    st.dataframe(j, hide_index=True)
    openj = j[j.closed.isna()]
    if len(openj):
        i = st.selectbox("Close trade", openj.index, format_func=lambda i: f"{j.symbol[i]} ({j.horizon[i]}, {j.opened[i]})")
        px = st.number_input("Actual exit price", 0.0)
        if st.button("Save exit") and px > 0:
            journal.close(i, px, now().date()); st.rerun()
with t3:
    if st.button("Run six-month backtest"):
        h = history(now().date())
        frames = {s: h[s] for s in C.STOCKS}
        res = backtest.run(backtest.candidates(frames, h["_nifty"], h["_vix"], GROUPS), lim)
        st.json(backtest.summary(res))
        audit.log("backtest", **backtest.summary(res))
        if len(res):
            cut = res.entry_time.quantile(0.7)
            st.write("Earlier 70%", backtest.summary(res[res.entry_time <= cut]))
            st.write("Latest 30%", backtest.summary(res[res.entry_time > cut]))
            st.write("Charge check (itemised estimate vs the flat assumption)",
                     charges.check_assumption(res, lim.cost_pct))
            st.write("Exit reasons", res.exit_reason.value_counts())
            st.line_chart(res.sort_values("exit_time").set_index("exit_time").net_pnl.cumsum())
            st.dataframe(res, hide_index=True)
    st.divider()
    st.caption("Tuning tries 18 combinations, ranks on the earlier 70% and shows the later 30% unseen. "
               "Only change a rule if the later part agrees; otherwise keep the defaults.")
    if st.button("Run tuning (slow)"):
        h = history(now().date())
        st.dataframe(backtest.tune({s: h[s] for s in C.STOCKS}, h["_nifty"], h["_vix"], GROUPS, lim), hide_index=True)
with t4:
    c = st.columns(4)
    spot = c[0].number_input("Nifty spot", value=25000.0)
    strike = c[1].number_input("Strike", value=25000.0, step=50.0)
    kind = c[2].selectbox("Type", ["CE","PE"])
    days = c[3].number_input("Days to expiry", 1, value=5)
    iv = c[0].number_input("IV %", 1.0, value=12.0)/100
    paid = c[1].number_input("Premium paid", 0.05, value=150.0)
    lot = c[2].number_input("Lot size (check Upstox)", 1, value=65)
    passed = c[3].number_input("Days passed", 0, int(days), 1)
    st.write(f"Estimated P&L per lot in ₹. Most you can lose: about ₹{paid*lot:,.0f} plus charges.")
    st.dataframe(options.scenarios(spot, strike, days, iv, kind, paid, lot, passed))
    st.caption(f"Model: estimated time decay ₹{options.theta_per_day(spot, strike, days, iv, kind):.2f} per unit per day; "
               f"IV implied by the premium paid: {(options.implied_vol(paid, spot, strike, days, kind) or 0)*100:.1f}%")

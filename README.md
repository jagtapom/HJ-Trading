# Trading desk (paper mode, manual execution)
Setup: see docs/SETUP.md. Run tests: `.venv/bin/python -m unittest`

    app.py              Dashboard, Journal, Backtest (+ charge check, tuning), Option simulator
    pages/1_Research    option chain + strike checks + paper CE/PE ideas, premium replay,
                        1-2 day stocks (journal + limits), sentiment, FII/DII, AI agents
    pages/2_System      health checks, Upstox/Telegram tests, event calendar, audit log
    pages/3_Chart       price chart with VWAP/PDH/PDL/ORH/ORL and journal trade detail
    pages/4_Performance paper results: R, expectancy, drawdown, breakdowns
    desk/core           risk engine (decides), charges (itemised estimates)
    desk/analysis       rules (Params), regime, backtest/tuning, patterns, swing, sentiment, performance
    desk/options        chain, checks, pricing/IV, replay of snapshots, paper ideas
    desk/agents         coordinator (scan), snapshot recorder, monitor, AI (optional)
    desk/services       journal, alerts, health checks, audit log
    events.csv          event days (block new trades) and NSE holidays

## Safety
- Paper only. No broker orders exist in the code. Live options stay disabled in Limits.
- Risk engine decides; regime Shock, stale data, event days and the kill switch block new trades.
- Open positions count with their live loss against the daily and weekly limits.
- Sentiment, patterns and AI are context only and never change a decision.

## Not built
MCX, API orders, React UI, cloud hosting. Premium backtest needs weeks of recorded snapshots.

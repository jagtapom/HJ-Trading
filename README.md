# HJ-Trading

HJ-Trading is a Streamlit paper-trading desk for Indian markets. It uses Upstox market data to scan selected NSE stocks, evaluate rule-based setups, apply deterministic risk limits, and record manually confirmed paper trades.

The application does not place broker orders. Every trade is shown as a paper idea until the user confirms it in the interface.

Setup instructions are in `docs/SETUP.md`. Run the test suite with:

```bash
.venv/bin/python -m unittest
```

## What the project includes

- `app.py` provides the Dashboard, Journal, Backtest, and Option simulator.
- `pages/1_Research.py` provides option-chain research, paper CE/PE ideas, premium replay, 1–2 day stock setups, sentiment, FII/DII flows, and optional AI review.
- `pages/2_System.py` provides health checks, Upstox and Telegram tests, the event calendar, and the audit log.
- `pages/3_Chart.py` provides candles, VWAP, previous-day levels, opening-range levels, indicators, and journal trade detail.
- `pages/4_Performance.py` provides paper-trading P&L, R multiples, expectancy, drawdown, and breakdowns.
- `desk/analysis` contains the intraday rules, market regime, backtest and tuning logic, swing rules, sentiment scoring, and performance calculations.
- `desk/core` contains the risk engine and estimated charge calculations.
- `desk/options` contains option-chain checks, pricing, paper ideas, snapshots, and premium replay.
- `desk/services` contains the journal, alerts, health checks, and audit log.
- `desk/agents` contains the coordinator, snapshot recorder, monitor, and optional AI helpers.

## Manual journal entries

Open the **Journal** tab and expand **Add a manual trade to the journal**. Enter the symbol, side, quantity, entry, stop, target, trade type, horizon, and opening date. Option trades also require an expiry date. The form validates that the stop and target are on the correct side of the entry, calculates planned risk from the entry-stop distance, and saves the record to `journal.csv`.

This feature records a trade that was taken outside an app-generated signal. It does not send an order to Upstox.

## Learning / Rule Feedback

The Dashboard explains near-miss candles when no stock passes all entry checks. It shows the checks that failed for each side, such as volume, VWAP, RSI, trend, market filter, or breakout.

The Performance page summarizes closed manual trades by side and symbol. After at least 20 closed trades, the **Analyze rule candidates** button runs the existing historical tuning process and shows candidates that also have positive results in the unseen period. These candidates require manual review before `Params` is changed. The application never silently retrains itself or overrides the risk engine.

## Intraday rules

A stock signal is considered only when all of these conditions pass:

1. The closed candle is between **09:16 and 15:15**.
2. Volume is at least 1.5 times the recent average.
3. The opening gap is within 1% of the previous close.
4. Nifty and the stock agree on direction using VWAP and the 15-minute trend.
5. India VIX is at or below 20 and has not jumped more than 10% from its previous close.
6. The Nifty opening gap is within 1%.
7. The date is not marked as a high-impact event day.
8. A long breaks the opening-range high or previous-day high. A short breaks the opening-range low or previous-day low.
9. RSI is 55–70 for longs or 30–45 for shorts.
10. The MACD histogram agrees with the trade direction.

Default trade levels are a 1.5 ATR stop and a 2.5R target. Open intraday positions are forced to a time exit at 15:00.

## Risk rules

The default risk engine uses 1% risk per trade, a 3% daily loss limit, a 6% weekly loss limit, a 10% maximum drawdown lock, and a maximum of three trades per day. It also stops after two consecutive daily losses, requires at least 2R after estimated costs, prevents duplicate positions, limits correlated group exposure, counts open losses, checks available cash, and supports a kill switch.

Stale data, invalid candles, event days, and a Shock regime block new trades. Options are paper-only, buying only, and live option execution remains disabled.

## Options and swing research

Option research prefers liquid near-the-money contracts with delta between 0.40 and 0.60, a spread within 1%, positive volume, manageable theta, at least two days to expiry, and a reasonable recorded IV rank. Paper option ideas use a 30% premium stop and a 65% premium target.

The 1–2 day stock scan uses the 20-day and 50-day EMA, RSI, a five-day breakout, and elevated volume. It uses a 1.5 ATR stop, a 2.5R target, a next-open gap filter, day-two exit logic, and half normal risk.

## Sentiment

The sentiment page accepts RSS feeds and pasted headlines. It currently scores positive and negative words on a -1 to +1 scale, stores manually entered FII/DII flows, and can optionally send headlines to an AI helper. Sentiment is context only and never changes a risk decision.

An authorized financial-news RSS feed can be added through `NEWS_FEEDS` in `.env`. Moneycontrol may be useful as an additional headline source, but its terms restrict automated scraping and machine-readable extraction without permission. Use an official, permitted RSS feed or licensed API and keep the resulting score as context rather than a trade signal.

## Safety and current limitations

- Paper trading only. No broker order API exists in the project.
- Live option execution and option selling are disabled.
- Premium backtesting needs several weeks of recorded snapshots.
- MCX, cloud hosting, and a React interface are not implemented.
- Headline sentiment is a simple score and does not understand context, negation, or event severity.
- Strategy parameters are experimental and need continued out-of-sample paper validation.

## Planned improvements

Likely next steps are authorized news-feed integration, stronger headline classification and ticker mapping, automatic event tagging, more option snapshot history, better slippage and charge calibration, longer out-of-sample validation, and improved paper-order workflows before considering any live integration.

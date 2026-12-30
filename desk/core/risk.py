"""Deterministic risk engine. No AI model or score can override it."""
from dataclasses import dataclass, field
from datetime import date, timedelta
from math import floor, isfinite


@dataclass(frozen=True)
class Limits:                       # provisional, change in one place
    capital: float = 100_000
    risk_per_trade: float = 0.01
    daily_loss: float = 0.03
    weekly_loss: float = 0.06
    max_drawdown: float = 0.10
    trades_per_day: int = 3
    consecutive_losses: int = 2
    min_reward_risk: float = 2.0
    cost_pct: float = 0.001         # round-trip charges, share of trade value (assumed)
    slippage_pct: float = 0.0005    # share of entry price (assumed)
    live_options: bool = False      # stays False until options testing is approved


@dataclass(frozen=True)
class Idea:
    symbol: str
    kind: str                       # "STOCK" or "OPTION"
    side: str                       # "BUY" or "SELL"
    entry: float                    # premium for options
    stop: float
    target: float
    lot: int = 1
    group: str = ""                 # correlated instruments share a group
    expiry: date | None = None
    paper: bool = True


@dataclass(frozen=True)
class Position:
    symbol: str
    group: str
    opened: date
    planned_risk: float
    value: float
    open_pnl: float = 0.0


@dataclass(frozen=True)
class Closed:                       # list in the order the trades closed
    opened: date
    closed: date
    net_pnl: float                  # after charges


@dataclass
class Account:
    equity: float
    peak_equity: float
    open: list = field(default_factory=list)
    closed: list = field(default_factory=list)
    drawdown_locked: bool = False   # cleared only by you
    kill_switch: bool = False
    data_ok: bool = False           # set by the data checks


@dataclass(frozen=True)
class Decision:
    allowed: bool
    qty: int
    planned_risk: float
    reasons: tuple


def check(idea: Idea, acct: Account, today: date, lim: Limits = Limits()) -> Decision:
    no = []
    if (acct.peak_equity - acct.equity) >= lim.max_drawdown * acct.peak_equity:
        acct.drawdown_locked = True
    if acct.kill_switch: no.append("Kill switch is on")
    if not acct.data_ok: no.append("DATA INVALID: no new trade ideas")
    if acct.drawdown_locked and not idea.paper: no.append("Drawdown lock: paper trading only")

    prices = (idea.entry, idea.stop, idea.target)
    if not all(isfinite(p) and p > 0 for p in prices) or idea.lot < 1:
        return Decision(False, 0, 0.0, tuple(no + ["Invalid price or lot size"]))
    if idea.kind not in ("STOCK", "OPTION") or idea.side not in ("BUY", "SELL"):
        return Decision(False, 0, 0.0, tuple(no + ["Unknown instrument or side"]))
    if idea.kind == "OPTION":
        if idea.side != "BUY": no.append("Option selling is not allowed")
        if idea.expiry is None or idea.expiry <= today: no.append("Missing, past or same-day expiry")
        if not idea.paper and not lim.live_options: no.append("Live options are disabled until testing is approved")

    d = 1 if idea.side == "BUY" else -1
    risk, reward = d * (idea.entry - idea.stop), d * (idea.target - idea.entry)
    if risk <= 0 or reward <= 0:
        return Decision(False, 0, 0.0, tuple(no + ["Stop or target is on the wrong side"]))
    cost = idea.entry * (lim.cost_pct + lim.slippage_pct)      # per unit
    if (reward - cost) / (risk + cost) < lim.min_reward_risk - 1e-9:
        no.append("Reward to risk after costs is too low")

    if any(p.symbol == idea.symbol for p in acct.open):
        no.append("Position already open: no adding or averaging")

    week = today - timedelta(days=today.weekday())
    today_closed = [c for c in acct.closed if c.closed == today]
    opened_today = sum(c.opened == today for c in acct.closed) + sum(p.opened == today for p in acct.open)
    if opened_today >= lim.trades_per_day: no.append("Daily trade count reached")
    streak = 0
    for c in reversed(today_closed):
        if c.net_pnl >= 0: break
        streak += 1
    if streak >= lim.consecutive_losses: no.append("Consecutive loss limit: stop for today")

    # Size against the smallest of: per-trade, group, daily, weekly and cash
    base = min(acct.equity, lim.capital)
    at_risk = sum(max(p.planned_risk, -p.open_pnl) for p in acct.open)
    group = idea.group or idea.symbol
    group_risk = sum(max(p.planned_risk, -p.open_pnl) for p in acct.open if p.group == group)
    day_pnl = sum(c.net_pnl for c in today_closed)
    week_pnl = sum(c.net_pnl for c in acct.closed if week <= c.closed <= today)
    budget = min(
        base * lim.risk_per_trade - group_risk,
        base * lim.daily_loss - max(-day_pnl, 0) - at_risk,
        base * lim.weekly_loss - max(-week_pnl, 0) - at_risk,
    )
    cash = base - sum(p.value for p in acct.open)
    units = min(max(budget, 0) / (risk + cost), max(cash, 0) / (idea.entry * (1 + lim.cost_pct)))
    qty = floor(units / idea.lot + 1e-9) * idea.lot
    if qty < 1:
        no.append("One lot does not fit the remaining risk budget or cash")
    if no:
        return Decision(False, 0, 0.0, tuple(no))
    return Decision(True, qty, round(qty * (risk + cost), 2), ("Within all limits",))

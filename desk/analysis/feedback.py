"""Personal trade feedback. Reports patterns without changing live rules."""
from . import performance


MIN_TRADES = 20


def closed_report(journal, minimum=MIN_TRADES):
    """Summarize closed journal trades and state whether feedback is mature enough."""
    closed = performance.closed(journal)
    count = len(closed)
    report = {
        "closed_trades": count,
        "minimum_trades": minimum,
        "ready": count >= minimum,
        "remaining": max(minimum - count, 0),
        "stats": performance.stats(journal),
        "by_side": performance.breakdown(journal, "side"),
        "by_symbol": performance.breakdown(journal, "symbol"),
        "suggestions": [],
    }
    if count < minimum:
        report["suggestions"].append(
            f"Collect {minimum - count} more closed trades before changing strategy parameters."
        )
        return report

    stats = report["stats"]
    if stats.get("avg_R") is not None and stats["avg_R"] <= 0:
        report["suggestions"].append("Average R is non-positive. Review entry quality and execution before loosening filters.")
    if stats.get("win_%") is not None and stats["win_%"] < 45:
        report["suggestions"].append("Win rate is below 45%. Compare the later backtest period before changing thresholds.")
    if stats.get("profit_factor") is not None and stats["profit_factor"] < 1:
        report["suggestions"].append("Profit factor is below 1. Review stop placement, costs, and losing setups.")
    if not report["suggestions"]:
        report["suggestions"].append("Results are not showing an obvious weakness. Compare tuned candidates on unseen data.")
    return report


def viable_tuning_candidates(tuning, minimum_late_trades=5):
    """Keep tuning rows with enough unseen trades and positive unseen results."""
    if tuning is None or tuning.empty:
        return tuning
    return tuning[(tuning.late_trades >= minimum_late_trades)
                  & (tuning.late_pnl > 0)
                  & tuning.late_pf.notna()].sort_values(
                      ["late_pf", "late_pnl"], ascending=False, ignore_index=True)

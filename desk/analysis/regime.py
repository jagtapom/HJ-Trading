"""Market regime label. Rule-based; Shock blocks new trades."""
from .strategy import P, features, market

LABELS = ("Trending", "Range", "Volatile", "Shock")


def label(nifty, vix, p=P):
    """Returns (label, reason) from the last closed candles of Nifty and India VIX.

    Shock    VIX above vix_max (20) or up more than vix_jump (10%) on the day.
    Volatile VIX above 16, or Nifty's day range already 1.5x its 20-day average range.
    Trending the market filter allows a direction (price and 15m trend agree).
    Range    everything else.
    """
    v, n = features(vix), features(nifty)
    vlast, nlast = v.iloc[-1], n.iloc[-1]
    jump = vlast.close / vlast.pdc - 1 if vlast.pdc == vlast.pdc and vlast.pdc else 0.0
    if vlast.close > p.vix_max or jump > p.vix_jump:
        return "Shock", f"India VIX {vlast.close:.2f}, {jump:+.1%} on the day"
    day = n.index.normalize()
    rng = n.high.groupby(day).max() - n.low.groupby(day).min()
    avg = rng.iloc[:-1].tail(20).mean()
    if vlast.close > 16 or (avg == avg and avg > 0 and rng.iloc[-1] > 1.5 * avg):
        return "Volatile", f"India VIX {vlast.close:.2f}, day range {rng.iloc[-1]:.0f} vs avg {avg:.0f}"
    if int(market(nifty, vix, p).iloc[-1]) != 0:
        return "Trending", "Nifty price and 15-minute trend agree"
    return "Range", "No clear direction"


def blocks_trading(name):
    return name == "Shock"

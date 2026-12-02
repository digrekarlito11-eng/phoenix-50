from math import isfinite
from statistics import mean


def signals(closes, *, age_seconds, spread_bps, fee_bps=10, slippage_bps=2):
    """Closed candles only, oldest first. Return research signals, never orders."""
    values = tuple(closes)
    costs = (age_seconds, spread_bps, fee_bps, slippage_bps)
    if any(not isfinite(x) or x < 0 for x in costs):
        raise ValueError('invalid market metadata')
    if any(not isfinite(x) or x <= 0 for x in values):
        raise ValueError('invalid close')
    result = dict.fromkeys(('momentum', 'trend', 'breakout', 'reversal'), 'WAIT')
    if len(values) < 21 or age_seconds > 90 or spread_bps > 10:
        return result
    p = values[-1]
    prior = values[-21:-1]
    fast, slow = mean(values[-5:]), mean(values[-20:])
    hurdle = (2 * fee_bps + spread_bps + 2 * slippage_bps) / 10000
    scores = {'momentum': p / values[-4] - 1,
              'trend': fast / slow - 1,
              'breakout': p / max(prior) - 1,
              'reversal': mean(prior) / p - 1 if p > values[-2] else 0}
    for name, score in scores.items():
        if score > hurdle:
            result[name] = 'LONG_CANDIDATE'
    return result

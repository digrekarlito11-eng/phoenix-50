"""Offline research only. No exchange clients or order execution."""
from dataclasses import dataclass
from math import isfinite
from statistics import mean
from engine import signals

AGENTS = ('momentum', 'trend', 'breakout', 'reversal')

@dataclass(frozen=True)
class Candle:
    end: int
    close: float

@dataclass(frozen=True)
class Outcome:
    trade_id: str
    agent: str
    closed_at: int
    net_return: float

def evaluate(candles, *, now, interval, spread_bps):
    if type(now) is not int or interval not in (60, 300, 900):
        raise ValueError('invalid clock or interval')
    rows = tuple(candles)
    for i, row in enumerate(rows):
        if type(row.end) is not int or row.end > now or row.end % interval:
            raise ValueError('invalid candle timestamp')
        if not isfinite(row.close) or row.close <= 0:
            raise ValueError('invalid price')
        if i and row.end - rows[i-1].end != interval:
            raise ValueError('gap or duplicate')
    return signals([r.close for r in rows], age_seconds=now-rows[-1].end if rows else 0,
                   spread_bps=spread_bps)

def select(candidates, outcomes, *, now):
    """One market/exchange per call; caller supplies settled net paper returns."""
    if type(now) is not int or set(candidates) != set(AGENTS):
        raise ValueError('invalid selection input')
    if any(v not in ('WAIT','LONG_CANDIDATE') for v in candidates.values()):
        raise ValueError('invalid signal')
    seen = set()
    groups = {a: [] for a in AGENTS}
    for row in outcomes:
        if (not row.trade_id or row.trade_id in seen or row.agent not in AGENTS
            or type(row.closed_at) is not int or row.closed_at >= now
            or not isfinite(row.net_return) or not -1 <= row.net_return <= 1):
            raise ValueError('invalid or future outcome')
        seen.add(row.trade_id)
        groups[row.agent].append(row)
    eligible = {}
    for agent, rows in groups.items():
        recent = sorted(rows, key=lambda r: (r.closed_at,r.trade_id))[-100:]
        values = [r.net_return for r in recent]
        if len(values) < 30 or candidates[agent] != 'LONG_CANDIDATE':
            continue
        gains = sum(v for v in values if v > 0)
        losses = -sum(v for v in values if v < 0)
        if losses > 0 and gains > 1.5 * losses and mean(values) > 0:
            eligible[agent] = mean(values)
    return max(sorted(eligible), key=eligible.get) if eligible else 'WAIT'

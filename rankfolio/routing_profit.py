from datetime import datetime, timedelta
from math import floor
from statistics import mean
from zoneinfo import ZoneInfo
EASTERN=ZoneInfo('America/New_York')
COST_PER_SIDE = 0.0005
PROFIT_RATE = 0.01

def one_percent_profit_plan(entry):
    """Return a target for a 1% net gain after estimated costs."""
    target = entry * (1 + PROFIT_RATE) * (1 + COST_PER_SIDE) / (1 - COST_PER_SIDE)
    return dict(profitStrategy='onePercent', profitExitPrice=target)


def high_target(entry):
    from decimal import Decimal, ROUND_CEILING
    price = Decimal(str(entry))
    cost = Decimal(str(COST_PER_SIDE))
    raw = price * (1 + Decimal(str(PROFIT_RATE))) * (1 + cost) / (1 - cost)
    target = raw.quantize(Decimal('.01') if raw >= 1 else Decimal('.0001'), rounding=ROUND_CEILING)
    return float(target)


def profit_exit_plan(entry, entered, breakout, daily_bars, *, daily_only=False, near_high=False):
    """Choose a profit exit using only daily candles preceding the entry session."""
    entry_day = datetime.fromtimestamp(entered, EASTERN).date()
    cutoff = entry_day - timedelta(days=365)
    prior = [bar for bar in daily_bars if bar[0] < entry_day]
    year = [bar for bar in prior if bar[0] >= cutoff]
    if not year:
        return None
    year_high = max(bar[1] for bar in year)
    if near_high and round(entry, 8) >= round(year_high * .99, 8):
        # No current-session highs. A short or stale series cannot verify a yearly high.
        if (len({bar[0] for bar in year}) < 240 or
                min(bar[0] for bar in year) > cutoff + timedelta(days=7) or
                max(bar[0] for bar in year) < entry_day - timedelta(days=7)):
            return one_percent_profit_plan(entry)
        target = high_target(entry)
        return dict(profitStrategy='yearHigh',priorYearHigh=year_high,profitExitPrice=float(target))
    if entry > year_high and not daily_only:
        if len(year) < 240 or prior[0][0] > cutoff:
            return None
        target = entry * (1 + PROFIT_RATE) * (1 + COST_PER_SIDE) / (1 - COST_PER_SIDE)
        return dict(profitStrategy='yearHigh', priorYearHigh=year_high, profitExitPrice=target)

    if len(year) < 15:
        return None
    plan = dict(profitStrategy='daily', priorYearHigh=year_high, profitExitPrice=None)
    ranges = [max(high-low, abs(high-prev[3]), abs(low-prev[3]))
              for prev, (_, high, low, _) in zip(year, year[1:])]
    atr = mean(ranges[:14])
    for width in ranges[14:]:
        atr = (13 * atr + width) / 14
    resistance = min((bar[1] for bar in year if bar[1] > entry), default=None)
    estimate = min(entry + atr, resistance - .01) if resistance is not None else entry + atr
    target = floor(estimate * 100 + 1e-8) / 100
    plan.update(dailyAtr=atr, dailyResistance=resistance)
    break_even = entry * (1 + COST_PER_SIDE) / (1 - COST_PER_SIDE)
    if target <= break_even or breakout >= entry or target - entry < 1.5 * (entry - breakout):
        return plan
    return dict(plan, profitExitPrice=target)



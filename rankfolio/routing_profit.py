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


def profit_exit_plan(entry, entered, breakout, daily_bars, *, daily_only=False):
    """Choose a profit exit using only daily candles preceding the entry session."""
    entry_day = datetime.fromtimestamp(entered, EASTERN).date()
    cutoff = entry_day - timedelta(days=365)
    prior = [bar for bar in daily_bars if bar[0] < entry_day]
    year = [bar for bar in prior if bar[0] >= cutoff]
    if not year:
        return None
    year_high = max(bar[1] for bar in year)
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



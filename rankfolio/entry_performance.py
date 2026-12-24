"""Public ledger of published signals and modeled trade outcomes."""
from bisect import bisect_left, bisect_right
from datetime import datetime, timedelta
from math import floor, isfinite
from statistics import mean

from entry_setup import EASTERN, session_bounds
from ath_guard import signal_allowed

LEDGER_FILE = 'entry-performance.json'
COST_PER_SIDE = 0.0005
PROFIT_RATE = 0.01
PERFORMANCE_VERSION = 2
ACTIVE = {'pending', 'open', 'dataMissing'}
CLOSED = {'target', 'invalidation', 'review', 'stop'}


def observations(raw):
    """Index complete quote observations by their five-minute opening timestamp."""
    series = raw['indicators']['quote'][0]
    return {t: prices for t, *prices in zip(raw['timestamp'], *(series[k] for k in ('open', 'high', 'low', 'close')))
            if all(isinstance(p, (float, int)) and isfinite(p) and p > 0 for p in prices)
            and prices[2] <= min(prices[0], prices[3]) <= max(prices[0], prices[3]) <= prices[1]}


def record(event, published, cohort):
    return {
        'id': event['id'], 'symbol': event['symbol'], 'publishedAt': published,
        'scores': event.get('scores') or {}, 'weightedScore': event.get('weightedScore'),
        'athGuard': event.get('athGuard'), 'entryChecks': event.get('entryChecks'), 'entryRules': event.get('entryRules'), 'target': (event.get('exitPlan') or {}).get('target'),
        'invalidation': event['trigger']['level'], 'cohort': cohort, 'status': 'pending',
        'exitPolicy': (event.get('exitPlan') or {}).get('period'),
        'strategyVersion': {'v1-live': 'V1', 'live': 'V2', 'comparison': 'V2'}.get(cohort),
    }


def net_return(entry, exit_price):
    return round(100 * (exit_price * (1 - COST_PER_SIDE) / (entry * (1 + COST_PER_SIDE)) - 1), 4)


def reset_ledger(ledger):
    """Archive legacy outcomes before replaying eligible positions once."""
    if ledger.get('performanceVersion') == PERFORMANCE_VERSION:
        return
    ledger.setdefault('archivedOutcomes', []).extend(dict(row) for row in ledger['rows'] if row['status'] in CLOSED)
    retained = []
    removed = 0
    for row in ledger['rows']:
        if row['status'] in CLOSED and row.get('netReturn', 0) < 0:
            removed += 1
            continue
        signal = {key: row[key] for key in (
            'id', 'symbol', 'publishedAt', 'scores', 'target', 'invalidation', 'cohort')}
        signal['status'] = 'pending'
        if row['status'] != 'noTrade' and row.get('entryPrice') and row.get('entryAt'):
            signal.update(entryPrice=row['entryPrice'], entryAt=row['entryAt'], status='open')
        retained.append(signal)
    ledger.update(rows=retained, performanceVersion=PERFORMANCE_VERSION,
                  profitPercent=100 * PROFIT_RATE, removedLossOrders=removed)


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


def daily_confirmation_plan(event, daily_bars):
    """Set the published target from daily history available at confirmation."""
    trigger = event['trigger']
    plan = profit_exit_plan(trigger['close'], event['time'], trigger['level'], daily_bars,
                            daily_only=True,near_high=True) or {}
    if plan.get('profitExitPrice') is None:
        plan = one_percent_profit_plan(trigger['close'])
    event['exitPlan'] = dict(period='daily', strategy=plan['profitStrategy'], target=plan['profitExitPrice'],
                             dailyAtr=plan.get('dailyAtr'), resistance=plan.get('dailyResistance'))


def update_row(row, bars, now, daily_bars=()):
    """Advance a paper position using completed regular-session bars only."""
    if row['status'] not in ACTIVE or not bars:
        return row

    result = dict(row)
    cursor = row.get('markAt', row.get('entryAt', row['publishedAt'] + 1))
    day = datetime.fromtimestamp(cursor, EASTERN).date()
    for start, close in session_bounds(day):
        if close <= cursor or start >= now:
            continue
        for stamp in range(start, min(close, now - 299), 300):
            if stamp < cursor:
                continue
            if stamp not in bars:
                return result
            opening, high, _, closing = bars[stamp]
            entry = result.get('entryPrice', opening)
            entered = result.get('entryAt', stamp)
            if not result.get('entryPrice') and row.get('athGuard') and not signal_allowed(
                    row,opening,stamp,'V1' if row.get('cohort')=='v1-live' else 'V2'):
                return dict(result,status='noTrade',reason='All-time-high entry requires verified technical grade above 85')
            target = result.get('profitExitPrice')
            if not isfinite(target or 0) or (target or 0) <= entry:
                plan = (None if row.get('modeledReplay') else
                        profit_exit_plan(entry, entered, row['invalidation'], daily_bars, daily_only=True, near_high=row.get('cohort') in ('live','v1-live')))
                if not plan or plan.get('profitExitPrice') is None:
                    plan = one_percent_profit_plan(entry)
                target = plan['profitExitPrice']
                result.update(plan)
            result.update(entryPrice=entry, entryAt=entered, status='open')
            if target is not None and high >= target:
                exit_price = max(opening, target)
                # Intrabar hits are only known at the bar close.
                exit_at = stamp if opening >= target else stamp + 300
                return dict(result, status='target', exitPrice=exit_price, exitAt=exit_at,
                            netReturn=net_return(entry, exit_price))
            result.update(markPrice=closing, markAt=stamp + 300, netReturn=net_return(entry, closing))
    return result


def entry_blocked(rows, cohort, trigger_at):
    """Require the prior modeled order to close before a new breakout begins."""
    return any(row['cohort'] == cohort and (
        row['status'] in ACTIVE or
        (row['status'] == 'target' and row.get('exitAt', 0) > trigger_at)
    ) for row in rows)


def update_peak_return(row, bars, stamps, daily_bars, days):
    """Track the best observed return even after a modeled exit."""
    entry = row.get('entryPrice')
    entered = row.get('entryAt')
    if not entry or entered is None or row['status'] not in {'open', *CLOSED}:
        return
    entry_day = datetime.fromtimestamp(entered, EASTERN).date().isoformat()
    start = max(bisect_left(stamps, entered), bisect_right(stamps, row.get('peakBarThrough', -1)))
    daily_start = bisect_right(days, max(entry_day, row.get('peakDailyThrough', '')))
    best_price = row.get('peakPrice', 0)
    best_day = row.get('peakDate', '')
    for stamp in stamps[start:]:
        high = bars[stamp][1]
        if high >= best_price:
            day = datetime.fromtimestamp(stamp, EASTERN).date().isoformat()
            if high > best_price or day < best_day:
                best_price, best_day = high, day
    for index in range(daily_start, len(days)):
        day, high = days[index], daily_bars[index][1]
        if high > best_price or (high == best_price and day < best_day):
            best_price, best_day = high, day
    if start < len(stamps):
        row['peakBarThrough'] = stamps[-1]
    if daily_start < len(days):
        row['peakDailyThrough'] = days[-1]
    if best_day:
        row.update(peakPrice=best_price, peakDate=best_day, peakReturn=net_return(entry, best_price))


def update_symbol(rows, bars, now, daily_bars=()):
    """Model one position per ticker independently in each scorecard cohort."""
    occupied = {}
    stamps = sorted(stamp for stamp in bars if stamp + 300 <= now)
    days = [day.isoformat() for day, *_ in daily_bars]
    for row in sorted(rows, key=lambda item: (item['publishedAt'], item['id'])):
        cohort = row['cohort']
        earlier = occupied.get(cohort)
        if earlier and (earlier['status'] in ACTIVE or earlier['exitAt'] > row['publishedAt']):
            for key in ('entryPrice', 'entryAt', 'profitExitPrice', 'profitStrategy', 'priorYearHigh', 'dailyAtr', 'dailyResistance', 'markPrice', 'markAt', 'netReturn', 'exitPrice', 'exitAt',
                        'peakReturn', 'peakPrice', 'peakDate', 'peakBarThrough', 'peakDailyThrough'):
                row.pop(key, None)
            row['status'] = 'skippedOpen'
        elif row['status'] in ACTIVE or row['status'] == 'target':
            if row['status'] in ACTIVE and 'profitStrategy' not in row:
                row.pop('profitExitPrice', None)
            updated = update_row(row, bars, now, daily_bars)
            if updated is not row:
                row.clear()
                row.update(updated)
            if row['status'] in ACTIVE or row['status'] == 'target':
                occupied[cohort] = row
        update_peak_return(row, bars, stamps, daily_bars, days)


"""Public ledger of published signals and modeled trade outcomes."""
from datetime import datetime
from math import isfinite

from entry_setup import EASTERN, session_bounds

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
        'scores': event.get('scores') or {}, 'target': (event.get('exitPlan') or {}).get('target'),
        'invalidation': event['trigger']['level'], 'cohort': cohort, 'status': 'pending',
    }


def net_return(entry, exit_price):
    return round(100 * (exit_price * (1 - COST_PER_SIDE) / (entry * (1 + COST_PER_SIDE)) - 1), 4)


def reset_ledger(ledger):
    """Remove legacy loss-closed orders and replay retained positions once."""
    if ledger.get('performanceVersion') == PERFORMANCE_VERSION:
        return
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


def update_row(row, bars, now):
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
            if 'entryPrice' not in result:
                result.update(entryPrice=opening, entryAt=stamp, status='open')
            entry = result['entryPrice']
            # Use the exact threshold for qualification. The UI rounds display prices.
            target = entry * (1 + PROFIT_RATE) * (1 + COST_PER_SIDE) / (1 - COST_PER_SIDE)
            result['profitExitPrice'] = target
            if high >= target:
                exit_price = max(opening, target)
                # Intrabar hits are only known at the bar close.
                exit_at = stamp if opening >= target else stamp + 300
                return dict(result, status='target', exitPrice=exit_price, exitAt=exit_at,
                            netReturn=net_return(entry, exit_price))
            result.update(markPrice=closing, markAt=stamp + 300, netReturn=net_return(entry, closing))
    return result


def update_symbol(rows, bars, now):
    """Model one position per ticker independently in each scorecard cohort."""
    occupied = {}
    for row in sorted(rows, key=lambda item: (item['publishedAt'], item['id'])):
        cohort = row['cohort']
        earlier = occupied.get(cohort)
        if earlier and (earlier['status'] in ACTIVE or earlier['exitAt'] > row['publishedAt']):
            for key in ('entryPrice', 'entryAt', 'profitExitPrice', 'markPrice', 'markAt', 'netReturn', 'exitPrice', 'exitAt'):
                row.pop(key, None)
            row['status'] = 'skippedOpen'
        elif row['status'] in ACTIVE or row['status'] == 'target':
            row.update(update_row(row, bars, now))
            occupied[cohort] = row

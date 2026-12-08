"""Public ledger of published signals and modeled trade outcomes."""
from datetime import datetime
from math import isfinite

from entry_setup import EASTERN, bar_closes, session_bounds

LEDGER_FILE = 'entry-performance.json'
COST_PER_SIDE = 0.0005
FRAMES = ('1W', '1D', '1H')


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


def resolve(row, bars, now):
    """Replay only bars that could have been traded after publication."""
    if row['status'] not in ('pending', 'open'):
        return row

    published = row['publishedAt']
    day = datetime.fromtimestamp(published, EASTERN).date()
    sessions = session_bounds(day)
    end = [close for start, close in sessions if datetime.fromtimestamp(start, EASTERN).date() > day][4]
    stop = row['invalidation']
    target = row['target']
    result = dict(row, reviewAt=end)
    for start, close in sessions:
        if close <= published or close > end:
            continue
        quarter_hours = set(bar_closes(start, close, 900))
        for stamp in range(start, close, 300):
            if stamp <= published:
                continue
            if stamp + 300 > now:
                return result
            if stamp not in bars:
                result['status'] = 'dataMissing' if now >= end else result['status']
                return result

            opening, high, _, closing = bars[stamp]
            if 'entryPrice' not in result:
                result.update(entryPrice=opening, entryAt=stamp)
                if opening <= stop or (target is not None and opening >= target):
                    return dict(result, status='noTrade')
                result['status'] = 'open'
            entry = result['entryPrice']

            if target is not None and high >= target and not result.get('exitNextBar'):
                exit_price = max(opening, target)
                return dict(result, status='target', exitPrice=exit_price, exitAt=stamp,
                            netReturn=net_return(entry, exit_price))
            if result.pop('exitNextBar', False):
                return dict(result, status='invalidation', exitPrice=opening, exitAt=stamp,
                            netReturn=net_return(entry, opening))
            if stamp + 300 == end:
                status = 'invalidation' if closing < stop else 'review'
                return dict(result, status=status, exitPrice=closing, exitAt=end,
                            netReturn=net_return(entry, closing))
            if stamp + 300 in quarter_hours and closing < stop:
                result['exitNextBar'] = True
            result.update(markPrice=closing, markAt=stamp + 300, netReturn=net_return(entry, closing))
    return result


def update_row(row, bars, now):
    if row['status'] not in ('pending', 'open', 'dataMissing'):
        return row
    # Rebuild from the immutable publication snapshot so retries and corrected
    # or late market candles produce the same result without double-counting.
    original = {key: row[key] for key in (
        'id', 'symbol', 'publishedAt', 'scores', 'target', 'invalidation', 'cohort')}
    return resolve(dict(original, status='pending'), bars, now)

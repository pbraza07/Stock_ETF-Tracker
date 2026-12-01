"""FX history in quote currency per unit of base currency."""
from datetime import datetime, timezone
from math import isfinite

RANGES = {'1D':('1d','5m'), '5D':('5d','30m'), '1W':('5d','1h'), '1M':('1mo','1d'),
          'YTD':('ytd','1d'), '1Y':('1y','1d'), '5Y':('5y','1wk'), '10Y':('10y','1mo')}


def period_extremes(raw, inverse=False):
    candles = raw['indicators']['quote'][0]
    lows = candles.get('low') or []
    highs = candles.get('high') or []
    bars = [(low, high) for low, high in zip(lows, highs)
            if low and high and 0 < low <= high and isfinite(high)]
    if not bars:
        return None
    low = min(row[0] for row in bars)
    high = max(row[1] for row in bars)
    return dict(low=1/high if inverse else low, high=1/low if inverse else high,
                basis='Reported candle lows and highs')


def rates(base, target, period, chart, bucket):
    history, interval = RANGES[period]
    raw_legs = {}
    def leg(code):
        result = chart('USD'+code+'=X', interval, history, bucket)
        raw_legs[code] = result
        values = {}
        for t,p in zip(result['timestamp'],result['indicators']['quote'][0]['close']):
            if p and p>0:
                key = t if interval.endswith(('m','h')) else datetime.fromtimestamp(t,timezone.utc).date().isoformat()
                values[key] = (t,p)
        return result['meta'],values
    source, dest = (leg(c) if c!='USD' else ({}, {}) for c in (base,target))
    keys = source[1].keys() & dest[1].keys() if base!='USD' and target!='USD' else (source[1] or dest[1]).keys()
    points = []
    for k in sorted(keys):
        a,b = source[1].get(k,(0,1)),dest[1].get(k,(0,1))
        points.append([max(a[0],b[0]), b[1]/a[1]])
    if base == 'USD' or target == 'USD':
        extremes = period_extremes(raw_legs[target if base == 'USD' else base], inverse=target == 'USD')
    else:
        # Independent extremes of the two USD legs need not occur at the same time.
        try:
            direct = chart(base + target + '=X', interval, history, bucket)
            extremes = period_extremes(direct) if direct['meta'].get('symbol') == base + target + '=X' else None
        except (OSError, ValueError, KeyError, TypeError, IndexError):
            extremes = None
    return dict(extremes=extremes,rate=dest[0].get('regularMarketPrice',1)/source[0].get('regularMarketPrice',1),
                time=min(m['regularMarketTime'] for m in (source[0],dest[0]) if m), points=points)

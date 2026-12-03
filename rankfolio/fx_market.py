"""FX history in quote currency per unit of base currency."""
from datetime import datetime, timezone
from math import isfinite
from zoneinfo import ZoneInfo

RANGES = {'1D':('1d','5m'), '5D':('5d','30m'), '1W':('5d','1h'), '1M':('1mo','1d'),
          'YTD':('ytd','1d'), '1Y':('1y','1d'), '5Y':('5y','1wk'), '10Y':('10y','1mo'), '20Y':('max','1mo')}


def period_extremes(raw, inverse=False, interval="1d"):
    candles = raw['indicators']['quote'][0]
    lows = candles.get('low') or []
    highs = candles.get('high') or []
    bars = [(t, low, high) for t, low, high in zip(raw["timestamp"], lows, highs)
            if low and high and 0 < low <= high and isfinite(high)]
    if not bars:
        return None
    low_time, low, _ = min(bars, key=lambda row: (row[1], row[0]))
    high_time, _, high = max(bars, key=lambda row: (row[2], -row[0]))
    return dict(low=1/high if inverse else low, high=1/low if inverse else high,
                lowTime=high_time if inverse else low_time, highTime=low_time if inverse else high_time,
                interval=interval, zone=raw['meta'].get('exchangeTimezoneName') or 'UTC',
                basis='Reported candle lows and highs')


def rates(base, target, period, chart, bucket):
    history, interval = RANGES[period]
    raw_legs = {}
    def leg(code):
        result = chart('USD'+code+'=X', interval, history, bucket)
        raw_legs[code] = result
        values = {}
        zone = ZoneInfo(result['meta'].get('exchangeTimezoneName') or 'UTC') if period == '20Y' else None
        for t,p in zip(result['timestamp'],result['indicators']['quote'][0]['close']):
            if p and p>0:
                if zone:
                    month = datetime.fromtimestamp(t, zone)
                    key = datetime(month.year, month.month, 1, 12, tzinfo=timezone.utc).timestamp()
                else:
                    key = t if interval.endswith(('m','h')) else datetime.fromtimestamp(t,timezone.utc).date().isoformat()
                values[key] = (int(key) if zone else t,p)
        return result['meta'],values
    source, dest = (leg(c) if c!='USD' else ({}, {}) for c in (base,target))
    keys = source[1].keys() & dest[1].keys() if base!='USD' and target!='USD' else (source[1] or dest[1]).keys()
    points = []
    for k in sorted(keys):
        a,b = source[1].get(k,(0,1)),dest[1].get(k,(0,1))
        points.append([max(a[0],b[0]), b[1]/a[1]])
    if period == '20Y':
        return dict(rate=dest[0].get('regularMarketPrice',1)/source[0].get('regularMarketPrice',1),
                    time=min(m['regularMarketTime'] for m in (source[0],dest[0]) if m), points=points)
    inverse = target == 'USD'
    symbol = ('USD' + base if inverse else base + target) + '=X'
    direct = raw_legs.get(base if inverse else target) if 'USD' in (base,target) else None
    # Prefer daily observations to date extremes on multiyear charts.
    extremes = None
    for resolution in dict.fromkeys((('1d', interval) if interval in ('1wk','1mo') else (interval,))):
        try:
            raw = direct if direct is not None and resolution == interval else chart(symbol, resolution, history, bucket)
            if raw['meta'].get('symbol') == symbol:
                extremes = period_extremes(raw, inverse, resolution)
            if extremes:
                break
        except (OSError, ValueError, KeyError, TypeError, IndexError):
            continue
    return dict(extremes=extremes,rate=dest[0].get('regularMarketPrice',1)/source[0].get('regularMarketPrice',1),
                time=min(m['regularMarketTime'] for m in (source[0],dest[0]) if m), points=points)

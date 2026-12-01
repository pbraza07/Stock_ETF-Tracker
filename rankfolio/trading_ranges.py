"""Trailing trading-session extremes from daily highs and lows."""
from datetime import datetime
from math import isfinite
from zoneinfo import ZoneInfo


def trading_ranges(daily):
    meta = daily['meta']
    zone = ZoneInfo(meta['exchangeTimezoneName'])
    day = lambda stamp: datetime.fromtimestamp(stamp, zone).date()
    latest = day(meta['regularMarketTime'])
    candles = daily['indicators']['quote'][0]
    sessions = {}

    def price(v):
        return isinstance(v, (int, float)) and isfinite(v) and v > 0

    def merge(date, low, high):
        old_low, old_high = sessions.get(date, (None, None))
        lows = [v for v in (old_low, low) if price(v)]
        highs = [v for v in (old_high, high) if price(v)]
        sessions[date] = (min(lows, default=None), max(highs, default=None))

    lows, highs = candles.get('low') or [], candles.get('high') or []
    for i, stamp in enumerate(daily.get('timestamp', [])):
        date = day(stamp)
        if date <= latest:
            merge(date, lows[i] if i < len(lows) else None, highs[i] if i < len(highs) else None)
    merge(latest, meta.get('regularMarketDayLow'), meta.get('regularMarketDayHigh'))
    low, high = sessions[latest]
    last = meta.get('regularMarketPrice')
    if low and high and price(last):
        merge(latest, last, last)
    dates = sorted(sessions)
    result = {}
    for count in (5, 10, 50):
        window = [sessions[d] for d in dates[-count:]]
        if len(window) == count and all(lo and hi and lo <= hi for lo, hi in window):
            result[str(count)] = dict(low=min(lo for lo, _ in window), high=max(hi for _, hi in window),
                                      through=latest.isoformat())
    return result

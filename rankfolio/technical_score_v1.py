"""Directional technical score on completed OHLCV bars."""
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from math import isfinite
from statistics import mean, pstdev
from price_history import download
from trade_signals import FRAMES, closed_bars, ema
from zoneinfo import ZoneInfo

SCORE_FRAMES = (*FRAMES, "1W", "1Mo")

WEIGHTS = {'RSI':15, 'MACD':20, 'EMA 20/50/200':15, 'Relative volume':15,
           'Bollinger Bands':10, 'Support and resistance':10, 'ADX':10, 'Stochastic RSI':5}

def clip(value):
    return max(-1, min(1, value))

def wilder(values):
    result = [values[0]]
    for value in values[1:]:
        result.append((13*result[-1]+value)/14)
    return result

def scorecard(raw, source, minutes, now):
    return score_bars(closed_bars(raw, source, minutes, now, ohlcv=True))


@lru_cache(maxsize=256)
def monthly_history(symbol, day):
    end = day * 86400
    start = end - 30 * 366 * 86400
    return download(symbol, None, '1mo', bounds=(start, end))


def long_scorecard(raw, frame, now):
    return score_bars(completed_long_bars(raw, frame, now))


def completed_long_bars(raw, frame, now):
    zone = ZoneInfo(raw['meta']['exchangeTimezoneName'])
    periods = {}
    if frame == '1W':
        for stamp, high, low, close, volume in closed_bars(raw, 1440, 1440, now, ohlcv=True):
            day = datetime.fromtimestamp(stamp, zone).date()
            end = day + timedelta(days=7-day.weekday())
            bucket = periods.setdefault(end, [])
            bucket.append((high, low, close, volume))
    else:
        quote = raw['indicators']['quote'][0]
        for stamp, high, low, close, volume in zip(raw.get('timestamp', []), quote['high'],
                                                  quote['low'], quote['close'], quote['volume']):
            if not (high and low and close and 0 < low <= high and close > 0):
                continue
            month = datetime.fromtimestamp(stamp, timezone.utc).date().replace(day=1)
            end = (month + timedelta(days=32)).replace(day=1)
            periods.setdefault(end, []).append((high, low, close, volume))
    bars = []
    for end, bucket in sorted(periods.items()):
        stamp = int(datetime.combine(end, datetime.min.time(), zone).timestamp())
        if stamp <= now:
            highs, lows, closes, volumes = zip(*bucket)
            volume = sum(volumes) if all(v is not None for v in volumes) else None
            bars.append((stamp, max(highs), min(lows), closes[-1], volume))
    return bars


def score_bars(bars):
    bars = bars[-400:]
    if len(bars)<200:
        return None
    stamps,high,low,close,volume = zip(*bars)
    moves = [b-a for a,b in zip(close,close[1:])]
    gains = wilder([max(0,x) for x in moves])
    losses = wilder([max(0,-x) for x in moves])
    rsi = [100*g/(g+l) if g+l else 50 for g,l in zip(gains,losses)]
    macd = [a-b for a,b in zip(ema(close,12),ema(close,26))]
    e20,e50,e200 = (ema(close,n)[-1] for n in (20,50,200))
    current = close[-1]
    center, deviation = mean(close[-20:]),pstdev(close[-20:])
    support,resistance = min(low[-21:-1]),max(high[-21:-1])
    ranges,plus,minus = [],[],[]
    for i in range(1,len(bars)):
        up,down=high[i]-high[i-1],low[i-1]-low[i]
        ranges.append(max(high[i]-low[i],abs(high[i]-close[i-1]),abs(low[i]-close[i-1])))
        plus.append(up if up>max(0,down) else 0)
        minus.append(down if down>max(0,up) else 0)
    atr=wilder(ranges)[-1]
    scale=atr or current*.001
    balance=[(p-m)/(p+m) if p+m else 0 for p,m in zip(wilder(plus),wilder(minus))]
    adx=wilder([100*abs(v) for v in balance])[-1]
    rlo,rhi=min(rsi[-14:]),max(rsi[-14:])
    base_volume=mean(volume[-21:-1]) if all(v is not None for v in volume[-21:]) else None
    volume_signal=None
    if base_volume and volume[-1] is not None:
        volume_signal=clip(volume[-1]/base_volume-1)
        volume_signal=max(0,volume_signal)*clip(moves[-1]/scale)
    directions=[
        clip((rsi[-1]-50)/20),clip((macd[-1]-ema(macd,9)[-1])/(.3*scale)),
        mean(clip(v/scale) for v in (current-e20,e20-e50,e50-e200)),volume_signal,
        clip((current-center)/(2*deviation)) if deviation else 0,
        clip(2*(current-support)/(resistance-support)-1) if resistance>support else 0,
        clip(adx/35)*clip(2*balance[-1]),2*(rsi[-1]-rlo)/(rhi-rlo)-1 if rhi>rlo else 0,
    ]
    components={name:round(50*(1+value),1) if value is not None and isfinite(value) else None
                for name,value in zip(WEIGHTS,directions)}
    # Unavailable volume contributes a neutral 50 and is flagged in the breakdown.
    score=round(sum(WEIGHTS[name]*(value if value is not None else 50)
                    for name,value in components.items())/100,2)
    return dict(score=score,time=stamps[-1],components=components)

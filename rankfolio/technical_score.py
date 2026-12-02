"""Directional technical score on completed OHLCV bars."""
from math import isfinite
from statistics import mean, pstdev
from trade_signals import closed_bars, ema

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
    bars = closed_bars(raw, source, minutes, now, ohlcv=True)[-400:]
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

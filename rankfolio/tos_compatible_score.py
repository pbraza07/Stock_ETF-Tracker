"""Schwab OHLCV implementation of the supplied RankFolio RFModel ThinkScript.

This is a formula-equivalent estimate, not an API reading of Thinkorswim.
TOS prefetch, chart settings and available history can differ. No order logic.
"""
from math import floor, isfinite
from statistics import mean, pstdev
from schwab_technical_grades import WEIGHTS, overhead_resistance, ema, clip

def tos_round(value, decimals=1):
    # All grades are nonnegative. ThinkScript Round-style nearest decimal.
    factor=10**decimals
    return floor(value*factor+0.5)/factor

def wilders_sma_seed(values, length=14):
    """First valid observation is SMA of length; then Wilder recurrence."""
    if len(values)<length:return [None]*len(values)
    result=[None]*(length-1)+[mean(values[:length])]
    for x in values[length:]:
        result.append((result[-1]*(length-1)+x)/length)
    return result

def ema400(values,length):
    # The supplied RFEMA400 removes influence before the last 400 closes.
    return ema(values[-400:],length)[-1]

def score_tos(bars):
    if len(bars)<200:return None
    stamps,high,low,close,volume=zip(*bars)
    if not all(isfinite(x) and x>0 for x in close):return None
    moves=[b-a for a,b in zip(close,close[1:])]
    gains=wilders_sma_seed([max(0,x) for x in moves])
    losses=wilders_sma_seed([max(0,-x) for x in moves])
    rsi=[100*(g/(g+l)) if g+l else 50 for g,l in zip(gains,losses) if g is not None and l is not None]
    macd=[a-b for a,b in zip(ema(close,12),ema(close,26))]
    histogram=macd[-1]-ema(macd,9)[-1]
    ranges=[];plus=[];minus=[]
    for i in range(1,len(bars)):
        up=high[i]-high[i-1];down=low[i-1]-low[i]
        ranges.append(max(high[i]-low[i],abs(high[i]-close[i-1]),abs(low[i]-close[i-1])))
        plus.append(up if up>max(0,down) else 0)
        minus.append(down if down>max(0,up) else 0)
    atr=wilders_sma_seed(ranges)[-1]
    scale=atr if atr>0 else close[-1]*.001
    p=wilders_sma_seed(plus);m=wilders_sma_seed(minus)
    balance=[(a-b)/(a+b) if a+b else 0 for a,b in zip(p,m) if a is not None and b is not None]
    adx=wilders_sma_seed([100*abs(x) for x in balance])[-1]
    e20,e50,e200=(ema400(close,n) for n in (20,50,200))
    current=close[-1]
    base_volume=mean(volume[-21:-1]) if all(v is not None for v in volume[-21:]) else None
    volume_ok=base_volume is not None and base_volume>0 and volume[-1] is not None
    volume_signal=max(0,clip(volume[-1]/base_volume-1))*clip(moves[-1]/scale) if volume_ok else 0
    center,deviation=mean(close[-20:]),pstdev(close[-20:])
    resistance=overhead_resistance(high,current)
    lo_rsi,hi_rsi=min(rsi[-14:]),max(rsi[-14:])
    directions=[
        clip((rsi[-1]-50)/20),clip(histogram/(.3*scale)),
        mean(clip(x/scale) for x in (current-e20,e20-e50,e50-e200)),
        volume_signal,clip((current-center)/(2*deviation)) if deviation else 0,
        clip(2*(resistance/current-1)/.01-1) if resistance is not None else 1,
        clip(adx/35)*clip(2*balance[-1]),
        2*(rsi[-1]-lo_rsi)/(hi_rsi-lo_rsi)-1 if hi_rsi>lo_rsi else 0,
    ]
    components={k:tos_round(50*(1+v)) for k,v in zip(WEIGHTS,directions)}
    return dict(score=tos_round(sum(WEIGHTS[k]*v for k,v in components.items())/100,2),
                time=stamps[-1],weights=WEIGHTS,components=components,
                volumeAvailable=volume_ok,initialization='SMA-seeded Wilder; EMA400',
                barsUsed=len(bars),nativeTosVerified=False,
                atr=atr,adx=tos_round(adx,2))

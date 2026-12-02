"""Close-confirmed trend signals with chronological, per-direction evidence."""
from datetime import datetime
from itertools import groupby
from math import sqrt
from zoneinfo import ZoneInfo

FRAMES = {'5M': (5, 5), '15M': (5, 15), '30M': (5, 30), '1H': (60, 60),
          '4H': (60, 240), '1D': (1440, 1440)}
RULES = [('EMA', 'RSI'), ('EMA', 'MACD'), ('EMA', 'RSI', 'MACD')]


def closed_bars(raw, source, minutes, now, ohlcv=False):
    meta = raw['meta']
    zone = ZoneInfo(meta['exchangeTimezoneName'])
    session = meta['currentTradingPeriod']['regular']
    opening = datetime.fromtimestamp(session['start'], zone)
    def local(t):
        return datetime.fromtimestamp(t, zone)
    quote = raw['indicators']['quote'][0]
    bars = [(t, p, i) for i,(t,p) in enumerate(zip(raw.get('timestamp', []),quote['close']))
            if p is not None and p > 0]
    result = []
    for day, ticks in groupby(bars, lambda row: local(row[0]).date()):
        start = int(datetime.combine(day, opening.time(), zone).timestamp())
        end = session['end'] if day == local(session['end']).date() else start + 390 * 60
        for bucket, items in groupby(ticks, lambda row: max(0, row[0]-start)//(minutes*60)):
            items = list(items)
            close = min(start + (bucket+1)*minutes*60, end)
            if close <= now and (source == 1440 or items[-1][0] < close <= items[-1][0]+source*60):
                if not ohlcv:
                    result.append((close, items[-1][1]))
                    continue
                indexes=[item[2] for item in items]
                highs=[quote.get('high',[])[i] for i in indexes]
                lows=[quote.get('low',[])[i] for i in indexes]
                volumes=[quote.get('volume',[None]*len(quote['close']))[i] for i in indexes]
                if all(h and l and 0<l<=h for h,l in zip(highs,lows)):
                    volume=sum(volumes) if all(v is not None for v in volumes) else None
                    result.append((close,max(highs),min(lows),items[-1][1],volume))
    return result


def ema(values, period):
    line = []
    for value in values:
        line.append(value if not line else line[-1]+2/(period+1)*(value-line[-1]))
    return line


def analyze(bars, minutes, now):
    if len(bars) < 100:
        return {'points': [], 'signals': [], 'state': 'Insufficient history'}
    prices = [p for _, p in bars]
    fast, slow = ema(prices, 12), ema(prices, 26)
    macd = [a-b for a,b in zip(fast, slow)]
    smooth = ema(macd, 9)
    gains = losses = 0
    points, events = [], []
    previous = [0]*len(RULES)
    for i, (t, p) in enumerate(bars):
        delta = p-prices[max(0, i-1)]
        gains = (13*gains+max(delta, 0))/14
        losses = (13*losses+max(-delta, 0))/14
        rsi = 100*gains/(gains+losses) if gains+losses else 50
        hist = macd[i]-smooth[i]
        spread = 100*(fast[i]/slow[i]-1)
        points.append([t,p,spread,rsi,hist])
        flags = {'EMA': (spread>0)-(spread<0), 'RSI': (rsi>55)-(rsi<45),
                 'MACD': (hist>0)-(hist<0)}
        for j, rule in enumerate(RULES):
            sign = flags[rule[0]]
            side = sign if all(flags[k]==sign for k in rule) else 0
            if i >= 50 and side and previous[j] != side:
                events.append((i,j,side))
            previous[j] = side
    # Freeze model selection before validation. Purge the four-bar outcome horizon at each boundary.
    split = len(bars)//2
    validation_end = len(bars)-min(80, len(bars)//5)
    def evidence(j, side, start, end):
        wins = count = 0
        next_index = start
        for i, rule, direction in events:
            if rule != j or direction != side or i < next_index or i+4 >= end:
                continue
            next_index = i+4
            wins += side*(prices[i+4]/prices[i]-1) > .001
            count += 1
        rate = wins/count if count else 0
        z = 1.96
        lower = ((rate+z*z/(2*count)-z*sqrt((rate*(1-rate)+z*z/(4*count))/count))/(1+z*z/count)
                 if count else 0)
        return lower, rate, count
    signals = []
    for side in (-1, 1):
        candidates = [(evidence(j,side,50,split),j) for j in range(len(RULES))]
        training, best = max(candidates)
        lower,rate,count = evidence(best,side,split,validation_end)
        if training[2]<15 or count<20 or rate<.65 or lower<=.5:
            continue
        for i,j,direction in events:
            if i>=validation_end and j==best and direction==side:
                t,p = bars[i]
                signals.append(dict(time=t, price=p, side='BUY' if side==1 else 'SELL',
                                    indicators=RULES[j], rate=round(rate*100), samples=count,
                                    active=i==len(bars)-1 and 0<=now-t<minutes*60))
    return {'points':points[validation_end:], 'signals':sorted(signals,key=lambda e:e['time']),
            'state':'Ready'}

"""Read-only Schwab technical-grade shadow, intentionally separate from all live strategies.
Uses the same score_bars formulas as main's current technical_score.py.
No fallback to Yahoo, no order methods, no position or ledger writes.
"""
from datetime import date, datetime, timedelta, time as clock
from pathlib import Path
from zoneinfo import ZoneInfo
from math import isfinite
from statistics import mean, pstdev
from functools import lru_cache

ET = ZoneInfo("America/New_York")
FRAMES = {"5M":300,"15M":900,"30M":1800,"1H":3600,"4H":14400}
ALL_FRAMES = (*FRAMES, "1D", "1W", "1Mo")

def ema(values, period):
    out = []
    for value in values:
        out.append(value if not out else out[-1] + 2/(period+1)*(value-out[-1]))
    return out

WEIGHTS = {'RSI':10, 'MACD':20, 'EMA 20/50/200':20, 'Relative volume':20,
           'Bollinger Bands':5, 'Room to resistance':15, 'ADX with +DI/−DI':5, 'Stochastic RSI':5}


def overhead_resistance(highs, reference):
    """Nearest overhead swing high within the last 60 completed bars."""
    highs = highs[-60:]
    return min((high for i, high in enumerate(highs[2:-2], 2)
                if high > reference and high == max(highs[i-2:i+3])),
               default=None)


def clip(value):
    return max(-1, min(1, value))

def wilder(values):
    result = [values[0]]
    for value in values[1:]:
        result.append((13*result[-1]+value)/14)
    return result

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
    resistance = overhead_resistance(high, current)
    room = resistance/current-1 if resistance is not None else None
    ranges,plus,minus = [],[],[]
    for i in range(1,len(bars)):
        up,down=high[i]-high[i-1],low[i-1]-low[i]
        ranges.append(max(high[i]-low[i],abs(high[i]-close[i-1]),abs(low[i]-close[i-1])))
        plus.append(up if up>max(0,down) else 0)
        minus.append(down if down>max(0,up) else 0)
    atr=wilder(ranges)[-1]
    scale=atr or current*.001
    plus_smoothed, minus_smoothed = wilder(plus), wilder(minus)
    balance=[(p-m)/(p+m) if p+m else 0 for p,m in zip(plus_smoothed, minus_smoothed)]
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
        clip(2*room/.01-1) if room is not None else 1,
        clip(adx/35)*clip(2*balance[-1]),2*(rsi[-1]-rlo)/(rhi-rlo)-1 if rhi>rlo else 0,
    ]
    components={name:round(50*(1+value),1) if value is not None and isfinite(value) else None
                for name,value in zip(WEIGHTS,directions)}
    # Unavailable volume contributes a neutral 50 and is flagged in the breakdown.
    score=round(sum(WEIGHTS[name]*(value if value is not None else 50)
                    for name,value in components.items())/100,2)
    return dict(score=score,time=stamps[-1],components=components,weights=WEIGHTS,
                atr=atr,
                adx=round(adx, 2), plusDI=round(100*plus_smoothed[-1]/atr, 2) if atr else 0,
                minusDI=round(100*minus_smoothed[-1]/atr, 2) if atr else 0)


def day_of(stamp):
    return datetime.fromtimestamp(stamp, ET).date()

# Generated from exchange_calendars 4.13.4 XNYS. Refresh before the
# coverage horizon or whenever the exchange announces a calendar change.
# Keep this read-only comparison deployable on the stdlib-only quote server.
_CALENDAR_START = date(2004, 1, 1)
_CALENDAR_END = date(2030, 12, 31)

@lru_cache(maxsize=1)
def _bundled_sessions():
    result = {}
    previous = _CALENDAR_START - timedelta(days=1)
    with Path(__file__).with_name("xnys_sessions.csv").open(encoding="ascii") as file:
        if file.readline().strip() != "# XNYS exchange_calendars 4.13.4; 2004-01-01 through 2030-12-31":
            raise ValueError("Unknown exchange-calendar coverage")
        for line in file:
            day, start, end = line.strip().split(",")
            day, start, end = date.fromisoformat(day), int(start), int(end)
            if not previous < day <= _CALENDAR_END or not start < end or day_of(start) != day or day_of(end) != day:
                raise ValueError("Invalid exchange-calendar row")
            result[day] = (start, end)
            previous = day
    if len(result) != 6790:
        raise ValueError("Incomplete exchange calendar")
    return result

@lru_cache(maxsize=2)
def sessions_for_day(last):
    first = last - timedelta(days=21*366)
    if first < _CALENDAR_START or last > _CALENDAR_END:
        raise ValueError("Exchange calendar does not cover requested history")
    return {day: stamps for day, stamps in _bundled_sessions().items() if first <= day <= last}

def normalize(payload, now):
    if not isinstance(payload, dict) or not isinstance(payload.get("candles"), list):
        raise ValueError("Invalid Schwab price history")
    out = {}
    for b in payload["candles"]:
        if not isinstance(b,dict):
            continue
        ms=b.get("datetime")
        o,h,l,c,v=(b.get(k) for k in ("open","high","low","close","volume"))
        if type(ms) is not int or not 0 < ms <= now*1000 or ms % 1000:
            continue
        if not all(type(x) in (int,float) and isfinite(x) for x in (o,h,l,c)):
            continue
        if not 0 < l <= min(o,c) <= max(o,c) <= h:
            continue
        if not (type(v) in (int,float) and isfinite(v) and v >= 0):
            v=None
        out[ms//1000]=(h,l,c,v)
    return out

def combine(stamp, values):
    return (stamp,max(v[0] for v in values),min(v[1] for v in values),
            values[-1][2],sum(v[3] for v in values) if all(v[3] is not None for v in values) else None)

def intraday_bars(rows, sessions, width, now, input_width=300):
    # Strict continuity per regular-session candle, including early closes.
    result=[]
    first=min(rows,default=now)
    for day,(start,end) in sessions.items():
        if end < first or start >= now:
            continue
        for start_bar in range(start,end,width):
            close=min(start_bar+width,end)
            if close>now:
                break
            ticks=[rows.get(t) for t in range(start_bar,close,input_width)]
            if ticks and all(v is not None for v in ticks):
                result.append(combine(close,ticks))
    return result

def daily_bars(rows,sessions,now):
    result={}
    for stamp,value in sorted(rows.items()):
        day=day_of(stamp)
        if day in sessions and sessions[day][1]<=now:
            result[day]=combine(sessions[day][1],[value])
    return result

def period_key(day,frame):
    if frame=="1W": return day + timedelta(days=7-day.weekday())
    return (day.replace(day=1)+timedelta(days=32)).replace(day=1)

def long_bars(daily, sessions, frame, now):
    groups={}
    for day in sessions:
        key=period_key(day,frame)
        stamp=int(datetime.combine(key,clock(),ET).timestamp())
        if stamp<=now:
            groups.setdefault(stamp,[]).append(day)
    out=[]
    for stamp,days in sorted(groups.items()):
        if all(day in daily for day in days):
            out.append(combine(stamp,[daily[day][1:] for day in days]))
    return out

def expected_series(sessions, now):
    out={}
    recent=sorted((start,end) for start,end in sessions.values() if start<now)[-400:]
    for f,width in FRAMES.items():
        eligible=[min(t+width,end) for start,end in recent
                  for t in range(start,end,width) if min(t+width,end)<=now]
        out[f]=eligible
    out["1D"]=sorted(end for _,end in sessions.values() if end<=now)
    for f in ("1W","1Mo"):
        out[f]=sorted({int(datetime.combine(period_key(day,f),clock(),ET).timestamp()) for day in sessions
                    if int(datetime.combine(period_key(day,f),clock(),ET).timestamp())<=now})
    return out

def calculate(minute_payload,daily_payload,sessions,now,wide_payload=None,*,compare_tos=False):
    intraday=normalize(minute_payload,now)
    daily=daily_bars(normalize(daily_payload,now),sessions,now)
    bars={f:intraday_bars(intraday,sessions,w,now) for f,w in FRAMES.items()}
    wide = normalize(wide_payload,now) if wide_payload is not None else {}
    wide_bars={f:intraday_bars(wide,sessions,FRAMES[f],now,1800) for f in ("30M","1H","4H")} if wide else {}
    bars["1D"]=list(daily.values())
    bars["1W"]=long_bars(daily,sessions,"1W",now)
    bars["1Mo"]=long_bars(daily,sessions,"1Mo",now)
    expected=expected_series(sessions,now)
    result={}
    def summarize(frame,series,input_resolution):
        latest=series[-1][0] if series else None
        expected_close=expected[frame][-1] if expected[frame] else None
        fresh=bool(latest is not None and latest==expected_close)
        # Do not silently compress missing bars within the indicator warm-up window.
        by_stamp={bar[0]:bar for bar in series}
        tail=[]
        for stamp in reversed(expected[frame][-400:]):
            if stamp not in by_stamp:break
            tail.append(by_stamp[stamp])
        grade=score_bars(list(reversed(tail))) if fresh else None
        result = {"provider":"Schwab","sourceResolution":input_resolution,"barCount":len(series),"contiguousBarCount":len(tail),"time":latest,
                       "expectedClose":expected_close,"fresh":fresh,
                       "status":"ready" if grade else "stale" if not fresh and latest else "insufficient_history",
                       "grade":grade}
        if compare_tos:
            from tos_compatible_score import score_tos
            tos_grade=score_tos(list(reversed(tail))) if grade else None
            result["tosGrade"]=tos_grade
            result["tosDelta"]=round(tos_grade["score"]-grade["score"],2) if tos_grade and grade else None
        return result
    for frame,series in bars.items():
        primary=summarize(frame,series,"5m" if frame in FRAMES else "daily")
        alternate=wide_bars.get(frame)
        if primary["status"]!="ready" and alternate:
            # Use one coherent source resolution, never splice or invent candles.
            # Check shared most-recent bars (OHLC, close and volume) for agreement.
            recent_primary={b[0]:b[1:] for b in series[-10:]}
            overlap=[(recent_primary[b[0]], b[1:]) for b in alternate[-10:] if b[0] in recent_primary]
            def agrees(a,b):
                return all(x is not None and y is not None and abs(x-y)<=max(1e-6,abs(x)*1e-6)
                           for x,y in zip(a[:3],b[:3])) and (a[3] is None or b[3] is None or a[3]==b[3])
            if overlap and all(agrees(a,b) for a,b in overlap):
                candidate=summarize(frame,alternate,"30m")
                if candidate["status"]=="ready":primary=candidate
        result[frame]=primary
    response={"provider":"Schwab","model":"current-directional","asOf":now,"routingEligible":False,"frames":result}
    if compare_tos:
        response["tosComparison"]={"model":"tos-compatible-rfmodel","nativeTosVerified":False,
            "dataSource":"Schwab regular-session completed candles","routingEligible":False,
            "note":"Formula-equivalent estimate; native chart parity requires a synchronized TOS observation."}
    return response

def snapshot(get,symbol,now,sessions=None,*,compare_tos=False):
    # Use one 5-minute request for all intraday frames and one daily request
    # for 1D, 1W, and 1Mo; stay within provider coverage and never fabricate grades.
    minute=get("/marketdata/v1/pricehistory",dict(symbol=symbol.replace("-","/"),
        periodType="day",frequencyType="minute",frequency=5,
        startDate=(now-240*86400)*1000,endDate=now*1000,needExtendedHoursData="false"))
    daily=get("/marketdata/v1/pricehistory",dict(symbol=symbol.replace("-","/"),
        periodType="year",period=20,frequencyType="daily",frequency=1,needExtendedHoursData="false"))
    resolved=sessions if sessions is not None else sessions_for_day(day_of(now))
    result=calculate(minute,daily,resolved,now,compare_tos=compare_tos)
    wide=None
    if any(result["frames"][f]["status"]!="ready" for f in ("30M","1H","4H")):
        # Only try a third market-data GET when coverage is lacking; no live order APIs.
        from urllib.error import HTTPError
        try:
            wide=get("/marketdata/v1/pricehistory",dict(symbol=symbol.replace("-","/"),
                periodType="day",frequencyType="minute",frequency=30,
                startDate=(now-270*86400)*1000,endDate=now*1000,needExtendedHoursData="false"))
            result=calculate(minute,daily,resolved,now,wide,compare_tos=compare_tos)
        except (HTTPError, OSError, ValueError):
            wide=None
    if compare_tos:
        # Diagnostics are strictly opt-in, never a source of published scores.
        from tos_candle_audit import intraday_audit
        try:
            result["intradayAudit"]=intraday_audit(result["frames"],minute,wide,resolved,now)
        except (ValueError, TypeError, KeyError, OSError):
            result["intradayAudit"]={}
    return result

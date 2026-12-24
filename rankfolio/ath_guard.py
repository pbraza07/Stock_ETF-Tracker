"""New-entry-only record-high guard; no order or exit dependencies."""
from datetime import datetime, timezone
from functools import lru_cache
from math import isfinite
from zoneinfo import ZoneInfo
EASTERN=ZoneInfo('America/New_York')
WEIGHTS={'1H':25,'1D':25,'30M':20,'15M':15,'1W':10,'1Mo':5}
V1=('1W','1D','1H')
THRESHOLD=85

def finite(v):
    return type(v) in (int,float) and isfinite(v)

def grade(scores,version):
    if not isinstance(scores,dict):return None
    frames=V1 if version=='V1' else tuple(WEIGHTS)
    if not all(finite(scores.get(f)) and 0<=scores[f]<=100 for f in frames):return None
    if version=='V1':return sum(scores[f] for f in frames)/len(frames)
    return sum(scores[f]*WEIGHTS[f] for f in frames)/100

def current_grade(readings,now,version='V2'):
    try:
        context=readings['15M']['entry']
        if not context['time']<=now<context['expires']:return None
        frames=V1 if version=='V1' else tuple(WEIGHTS)
        scores={}
        for f in frames:
            r=readings[f]
            if not context['expected'][f]<=r['time']<=now:return None
            scores[f]=r['score']
        return grade(scores,version)
    except (KeyError,TypeError,ValueError):return None

def permitted(price,prior_high,technical_grade):
    # Below ANY verified high is safely not at a record. With incomplete
    # history, a potentially record-setting price must pass the strict gate.
    return bool(finite(price) and price>0 and (
        finite(prior_high) and prior_high>0 and round(price,2 if price>=1 else 4)<round(prior_high,2 if prior_high>=1 else 4) or
        finite(technical_grade) and THRESHOLD<technical_grade<=100))

def observed_high(raw,day,monthly=False):
    try:
        values=[]
        for t,h in zip(raw['timestamp'],raw['indicators']['quote'][0]['high']):
            d=datetime.fromtimestamp(t,timezone.utc if monthly else EASTERN).date()
            if (d.replace(day=1)<day.replace(day=1) if monthly else d<day) and finite(h) and h>0:
                values.append(h)
        return max(values,default=None)
    except (KeyError,TypeError,ValueError,OverflowError):return None

@lru_cache(maxsize=512)
def prior_high(chart,symbol,day):
    # Max-range monthly candles BEFORE this month, plus completed daily bars
    # through yesterday. Today is excluded even if its candle is published.
    values=[]
    for interval,period,monthly in (('1mo','max',True),('1d','3mo',False)):
        try:
            h=observed_high(chart(symbol,interval,period,day.toordinal()),day,monthly)
            if h is not None:values.append(h)
        except (OSError,KeyError,ValueError,TypeError,IndexError):pass
    return max(values,default=None)

def evidence(chart,symbol,now,score,reference,known_high=None):
    day=datetime.fromtimestamp(now,EASTERN).date()
    # Avoid two extra requests when existing completed history already proves
    # that the reference is below a historical high.
    high=known_high
    if not finite(high) or not finite(reference) or reference>=high:
        h=prior_high(chart,symbol,day)
        if finite(h):high=max(h,high) if finite(high) else h
    return dict(version=1,day=day.isoformat(),asOf=int(now),priorHigh=high,technicalGrade=score)

def validated_score(signal,now,version):
    p=signal.get('athGuard') or {}
    day=datetime.fromtimestamp(now,EASTERN).date().isoformat()
    # A stale/missing publication cannot manufacture a valid above-85 grade.
    fresh=p.get('version')==1 and p.get('day')==day and finite(p.get('asOf')) and 0<=now-p['asOf']<=900
    score=grade(signal.get('scores'),version) if fresh else None
    if score is None or not finite(p.get('technicalGrade')) or abs(score-p['technicalGrade'])>1e-6:score=None
    return score

def signal_allowed(signal,price,now,version):
    p=signal.get('athGuard') or {}
    day=datetime.fromtimestamp(now,EASTERN).date().isoformat()
    high=p.get('priorHigh') if p.get('day')==day else None
    return permitted(price,high,validated_score(signal,now,version))

def entry_gate(chart,symbol,price,now,signal,version):
    if signal_allowed(signal,price,now,version):return True
    day=datetime.fromtimestamp(now,EASTERN).date()
    return permitted(price,prior_high(chart,symbol,day),validated_score(signal,now,version))

"""Schwab-only scanner input candidate; no brokerage or order API calls here."""
import json
import os
import time
from datetime import datetime
from functools import lru_cache
from threading import Lock
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from schwab_technical_grades import (ET, FRAMES, ALL_FRAMES, normalize, daily_bars,
    intraday_bars, long_bars, expected_series, calculate, sessions_for_day, day_of)
from technical_score_v1 import score_bars as legacy_score
from entry_setup import entry_context
from entry_setup_v1 import entry_context as legacy_context
from ath_guard import current_grade, permitted
from technical_score import overhead_resistance
from trade_signals import analyze, ema

URL = 'https://rankfolio-quotes.onrender.com/api/scanner/schwab-inputs'
IDENTITY_LOCK = Lock()
_identity = None

def identity():
    global _identity
    with IDENTITY_LOCK:
        if _identity and time.monotonic() < _identity[0]:
            return _identity[1]
        request = Request(os.environ['ACTIONS_ID_TOKEN_REQUEST_URL']+'&audience=rankfolio-checkpoint',
                          headers={'Authorization':'Bearer '+os.environ['ACTIONS_ID_TOKEN_REQUEST_TOKEN']})
        with urlopen(request, timeout=10) as response:
            token=json.load(response)['value']
        _identity=(time.monotonic()+60,token)
        return token

def fetch(symbol, kind='full'):
    req=Request(URL,data=json.dumps({'symbol':symbol,'kind':kind}).encode(),
                headers={'Authorization':'Bearer '+identity(),'Content-Type':'application/json'})
    with urlopen(req,timeout=90) as response:
        payload=json.load(response)
    if payload.get('provider')!='Schwab' or payload.get('symbol')!=symbol:
        raise ValueError('Unexpected scanner provider')
    return payload

def as_payload(rows):
    return {'candles':[dict(zip(('datetime','open','high','low','close','volume'),[r[0]*1000,*r[1:]]))
                       for r in rows]}

def as_raw(rows):
    return {'timestamp':[r[0] for r in rows],
            'indicators':{'quote':[{k:[r[i] for r in rows] for i,k in enumerate(('open','high','low','close','volume'),1)}]}}

def tail(series, expected):
    by_stamp={bar[0]:bar for bar in series}
    result=[]
    for stamp in reversed(expected[-400:]):
        if stamp not in by_stamp:break
        result.append(by_stamp[stamp])
    return list(reversed(result))

def build(symbol, payload, now, sessions=None, *, model="current-directional"):
    """Re-use the verified model and unchanged V1/V2 rule inputs.
    Missing/stale data never falls back to Yahoo or old grades for new entries."""
    if payload.get('provider')!='Schwab' or payload.get('symbol')!=symbol:
        raise ValueError('Unexpected provider')
    if type(payload.get('asOf')) is not int or not 0 <= now-payload['asOf'] <= 120:
        raise ValueError('Stale scanner response')
    sessions=sessions if sessions is not None else sessions_for_day(day_of(now))
    minute=as_payload(payload['minute'])
    daily=as_payload(payload['daily'])
    wide=as_payload(payload['wide']) if 'wide' in payload else None
    if model not in ('current-directional','tos-compatible-rfmodel'):raise ValueError('Invalid scanner scoring model')
    preview=calculate(minute,daily,sessions,now,wide,compare_tos=model=='tos-compatible-rfmodel')
    ticks=normalize(minute,now)
    daily_map=daily_bars(normalize(daily,now),sessions,now)
    bars={f:intraday_bars(ticks,sessions,w,now) for f,w in FRAMES.items()}
    if wide:
        wide_ticks=normalize(wide,now)
        for f in ('30M','1H','4H'):
            if preview['frames'][f]['sourceResolution']=='30m':
                bars[f]=intraday_bars(wide_ticks,sessions,FRAMES[f],now,1800)
    bars['1D']=list(daily_map.values())
    bars['1W']=long_bars(daily_map,sessions,'1W',now)
    bars['1Mo']=long_bars(daily_map,sessions,'1Mo',now)
    expected=expected_series(sessions,now)
    grade_key='tosGrade' if model=='tos-compatible-rfmodel' else 'grade'
    scores={f:dict(frame[grade_key],provider='Schwab',model=model) for f,frame in preview['frames'].items()
            if frame['status']=='ready' and frame.get(grade_key)}
    legacy={f:legacy_score(tail(bars[f],expected[f])) for f in ('15M','1H','1D','1W') if f in scores}
    legacy={f:dict(g,provider='Schwab',model='legacy-v1') for f,g in legacy.items() if g}
    raw=as_raw(payload['minute'])
    high=max((b[1] for day,b in daily_map.items() if day<day_of(now)),default=None)
    for version,book,context_fn in (('V1',legacy,legacy_context),('V2',scores,entry_context)):
        if '15M' not in book:continue
        ctx=context_fn(raw,now)
        ref=max(ctx.get('close') or 0,(ctx.get('trigger') or {}).get('close',0))
        grade=current_grade(book,now,version)
        if ref:
            ctx['athGuard']=dict(version=1,day=day_of(now).isoformat(),asOf=now,priorHigh=high,
                                 technicalGrade=grade,allowed=permitted(ref,high,grade))
        book['15M']['entry']=ctx
    daily_highs=[b[1] for b in bars['1D']][-60:]
    ctx=(scores.get('15M') or {}).get('entry')
    if ctx and ctx.get('close') and scores.get('1D') and daily_highs:
        price=ctx['close'];res=overhead_resistance(daily_highs,price)
        ctx['entryChecks']=dict(atrPct=100*scores['1D']['atr']/price,resistance=res,
                               roomPct=100*(res/price-1) if res else None)
    # Require every timeframe to be freshly computed before routing; a narrower
    # legacy or V2 rule is unchanged once source completeness is established.
    ready = all(f in scores for f in ALL_FRAMES) and all(f in legacy for f in ('15M','1H','1D','1W'))
    events=[]
    if ready:
        for f,w in FRAMES.items():
            for e in analyze([(b[0],b[3]) for b in bars[f]],w//60,now)['signals']:
                events.append(dict(e,symbol=symbol,frame=f,score=e['rate'],id=f"{symbol}/{f}/{e['side']}/{e['time']}"))
        for e in analyze([(b[0],b[3]) for b in bars['1D']],1440,now)['signals']:
            events.append(dict(e,symbol=symbol,frame='1D',score=e['rate'],id=f"{symbol}/1D/{e['side']}/{e['time']}"))
    return {'scores':scores,'legacy':legacy,'events':events,'ready':ready,
            'weekly':bars['1W'][-120:],
            'daily':[(day,b[1],b[2],b[3]) for day,b in daily_map.items()],
            'frames':{f:{k:v[k] for k in ('status','time','contiguousBarCount')} for f,v in preview['frames'].items()}}

def benchmark(symbol, now):
    payload=fetch(symbol,'daily')
    if not 0 <= int(time.time())-payload['asOf'] <= 120:return None
    session=sessions_for_day(day_of(now))
    series=list(daily_bars(normalize(as_payload(payload['daily']),now),session,now).values())
    end=max(end for _,end in session.values() if end<=now)
    if not series or series[-1][0]!=end:return None
    closes=[b[3] for b in series]
    if len(closes)<21:return None
    line=ema(closes[-63:],20)
    return closes[-1]>line[-1]>line[-2]


def extended_shadow(symbol, payload, now, cutoff=None, sessions=None):
    """Scanner input contract for the replay-compatible candidate, never routes."""
    from schwab_extended_scanner import assess_payload
    if payload.get('provider') != 'Schwab' or payload.get('symbol') != symbol:
        raise ValueError('Unexpected scanner source')
    if payload.get('sourceMode') != 'extended-5m':
        raise ValueError('Replay model requires extended-history source')
    if type(payload.get('asOf')) is not int or not 0 <= now-payload['asOf'] <= 120:
        raise ValueError('Stale scanner response')
    cutoff=now if cutoff is None else cutoff
    if not 0 < cutoff <= now:
        raise ValueError('Invalid cutoff')
    return assess_payload(symbol,as_payload(payload['minute']),as_payload(payload['daily']),cutoff,sessions)

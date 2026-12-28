"""Explicit, authenticated, read-only extended-history comparison.

No scheduler, scanner, strategy or order methods. No persistent writes.
The provider can omit overnight trades; returned candles are never fabricated.
"""
from schwab_technical_grades import FRAMES,sessions_for_day,day_of
from tos_candle_audit import provider_clock_audit

def extended_snapshot(get,symbol,now):
    # One request only. Regular quote/grade refresh remains untouched.
    payload=get("/marketdata/v1/pricehistory",dict(symbol=symbol.replace("-","/"),
        periodType="day",frequencyType="minute",frequency=5,
        startDate=(now-240*86400)*1000,endDate=now*1000,needExtendedHoursData="true"))
    sessions=sessions_for_day(day_of(now))
    result={}
    for frame,width in FRAMES.items():
        result[frame]=provider_clock_audit(payload,sessions,width,now,300)
    return {"provider":"Schwab","model":"extended-chart-clock-research","routingEligible":False,
            "nativeTosVerified":False,"asOf":now,"frames":result,
            "note":"One requested extended-history response; native overnight coverage is not guaranteed."}

def parse_reference(when,observed,now):
    """Validate user-supplied Eastern local minute and optional eight grades."""
    import re
    from datetime import datetime
    from math import isfinite
    from schwab_technical_grades import ET,ALL_FRAMES
    if not isinstance(when,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}",when):
        raise ValueError("Invalid comparison time")
    dt=datetime.fromisoformat(when)
    a=dt.replace(tzinfo=ET,fold=0);b=dt.replace(tzinfo=ET,fold=1)
    if a.utcoffset()!=b.utcoffset():
        raise ValueError("Ambiguous Eastern comparison time")
    stamp=int(a.timestamp())
    if not 0<=now-stamp<=7*86400:
        raise ValueError("Choose a comparison time within the last seven days")
    if observed is None:return stamp,{}
    if not isinstance(observed,list) or len(observed)!=len(ALL_FRAMES) or not all(
        type(v) in (int,float) and isfinite(v) and 0<=v<=100 for v in observed):
        raise ValueError("Supply eight grades between 0 and 100")
    return stamp,dict(zip(ALL_FRAMES,observed))

def replay_snapshot(get,symbol,asof,observed):
    """Compare all eight at one historical cutoff. Not a routing source."""
    from schwab_technical_grades import calculate,ALL_FRAMES
    result=extended_snapshot(get,symbol,asof)
    history=get("/marketdata/v1/pricehistory",dict(symbol=symbol.replace("-","/"),
        periodType="year",period=20,frequencyType="daily",frequency=1,needExtendedHoursData="false"))
    sessions=sessions_for_day(day_of(asof))
    long=calculate({'candles':[]},history,sessions,asof,compare_tos=True)
    for name in ("1D","1W","1Mo"):
        row=long['frames'][name];g=row.get('tosGrade')
        result['frames'][name]={'status':'research-only','routingEligible':False,
            'score':g['score'] if g else None,'time':row['time'],
            'expectedClose':row['expectedClose'],'bars':row['contiguousBarCount'],
            'components':g['components'] if g else None,
            'fresh':row['fresh'],'sourceResolution':'daily','outsideSessionRecords':0}
    for name in ALL_FRAMES:
        row=result['frames'].get(name)
        if row is None:row=result['frames'][name]={'status':'unavailable','routingEligible':False}
        value=observed.get(name)
        row['nativeReference']=value
        row['referenceGap']=round(row['score']-value,2) if value is not None and row.get('score') is not None else None
        row['withinOnePoint']=abs(row['referenceGap'])<=1 if row['referenceGap'] is not None else None
    result['model']='historical-eight-frame-research'
    result['note']='User-supplied reference grades; each native candle timestamp must be independently confirmed. No routing.'
    result['comparisonCount']=sum(r.get('referenceGap') is not None for r in result['frames'].values())
    result['withinOnePointCount']=sum(r.get('withinOnePoint') is True for r in result['frames'].values())
    return result

"""Read-only candle diagnostics for independent native chart comparison.
Never selects an alternative for production scoring or order logic.
"""
from datetime import datetime, time as clock
from zoneinfo import ZoneInfo
from math import isfinite
from schwab_technical_grades import normalize, combine, FRAMES
from tos_compatible_score import score_tos

CT=ZoneInfo("America/Chicago")

def windows(sessions, width, now, anchor):
    for day,(start,end) in [(d,s) for d,s in sorted(sessions.items()) if s[0]<now][-400:]:
        origin=start if anchor=="market-open" else int(datetime.combine(day,clock(),CT).timestamp())
        cursor=start
        while cursor<end:
            boundary=min(end,origin+((cursor-origin)//width+1)*width)
            if boundary>now:break
            yield cursor,boundary
            cursor=boundary

def audit_candles(payload, sessions, width, now, input_width, anchor):
    rows=normalize(payload,now)
    if not rows:return None
    opens={}
    for b in payload['candles']:
        if not isinstance(b,dict) or type(b.get('datetime')) is not int:continue
        stamp=b['datetime']//1000
        row=rows.get(stamp)
        v=b.get('open')
        if row and type(v) in (int,float) and isfinite(v) and row[1]<=v<=row[0] and (
            b.get('high'),b.get('low'),b.get('close'))==row[:3]:
            opens[stamp]=v
    expected=list(windows(sessions,width,now,anchor))
    bars={}
    for start,end in expected[-402:]:
        if (end-start)%input_width:continue
        values=[rows.get(t) for t in range(start,end,input_width)]
        if values and all(v is not None for v in values) and start in opens:
            bars[end]=combine(end,values)
    # Show latest three *expected* completed candles. A gap remains explicit.
    samples=[]
    for start,end in expected[-3:]:
        row=bars.get(end)
        if not row:
            samples.append({'start':start,'end':end,'status':'missing'})
            continue
        prior=[]
        for _,stamp in reversed([w for w in expected if w[1]<=end][-400:]):
            if stamp not in bars:break
            prior.append(bars[stamp])
        grade=score_tos(list(reversed(prior))) if len(prior)>=200 else None
        samples.append({'start':start,'end':end,'status':'ready' if grade else 'insufficient_history',
                        'open':opens[start],'high':row[1],'low':row[2],'close':row[3],'volume':row[4],
                        'bars':len(prior),'score':grade['score'] if grade else None,
                        'components':grade['components'] if grade else None})
    return {'alignment':anchor,'sourceResolution':f'{input_width//60}m','samples':samples,'routingEligible':False}

def intraday_audit(frames, minute_payload, wide_payload, sessions, now):
    result={}
    for frame,width in FRAMES.items():
        row=frames[frame]
        wide=row['sourceResolution']=='30m'
        payload=wide_payload if wide else minute_payload
        resolution=1800 if wide else 300
        if not payload:continue
        primary=audit_candles(payload,sessions,width,now,resolution,'market-open')
        item={'marketOpen':primary,'routingEligible':False}
        if frame in ('1H','4H'):
            item['clockAligned']=audit_candles(payload,sessions,width,now,resolution,'midnight-central')
        result[frame]=item
    return result

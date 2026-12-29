"""Read-only scanner comparison adapter. Not imported by live scan_market.py."""
import json
import time
from copy import deepcopy
from math import isfinite
from urllib.request import Request, urlopen
from schwab_technical_grades import ALL_FRAMES

URL='https://rankfolio-quotes.onrender.com/api/scanner/progressive-preview'

def compare(symbol, published, shadow, now):
    """Produce a separate diagnostic object; never mutate published grades."""
    asof=shadow.get('asOf') if isinstance(shadow,dict) else None
    ok=(isinstance(shadow,dict) and shadow.get('symbol')==symbol and shadow.get('mode')=='progressive-shadow'
        and shadow.get('routingEligible') is False and shadow.get('publishedGradesChanged') is False
        and type(asof) is int and 0<=now-asof<=120)
    source_frames=shadow.get('frames',{}) if ok else {}
    if not isinstance(source_frames,dict): source_frames={}
    frames={}
    for f in ALL_FRAMES:
        legacy=deepcopy(published.get(f))
        new=source_frames.get(f,{})
        if not isinstance(new,dict): new={}
        score=new.get('score')
        valid=(new.get('source')=='Schwab' and new.get('keepPublishedGrade') is False
               and new.get('routingEligible') is False and type(score) in (int,float) and isfinite(score) and 0<=score<=100
               and type(new.get('time')) is int and new['time']==new.get('expectedClose') and new['time']<=now)
        aligned=valid and new.get('chartClockCompatibleWithStrategy') is True and new.get('strategyExpectedClose')==new['time']
        frames[f]=dict(published=legacy, candidate=deepcopy(new) if valid else None,
                       source='Schwab-shadow' if aligned else 'existing-published',
                       reason=None if aligned else ('chart-clock-mismatch' if valid else new.get('reason','unverified-shadow')),
                       routingEligible=False)
    return dict(symbol=symbol,mode='scanner-comparison-only',frames=frames,
                strategyAlignedCount=sum(v['source']=='Schwab-shadow' for v in frames.values()),routingEligible=False)

def fetch_and_compare(symbol,published,*,identity,clock=time.time,opener=urlopen):
    # Explicit opt-in caller only. No retry, no publication and no live routing.
    try:
        req=Request(URL,data=json.dumps({'symbol':symbol}).encode(),headers={'Authorization':'Bearer '+identity(),'Content-Type':'application/json'})
        with opener(req,timeout=45) as response: shadow=json.load(response)
    except (OSError,ValueError,KeyError,TypeError): shadow={}
    return compare(symbol,published,shadow,int(clock()))

"""Offline audit of synchronized TOS observations vs Schwab shadow grades.
No authentication, network, database, orders, scheduler or notifications.
A successful audit is evidence for a later rollout review, not authorization to trade.
"""
import argparse
import json
import math
from pathlib import Path

FRAMES = ('5M','15M','30M','1H','4H','1D','1W','1Mo')
TOLERANCE = 1.0

def number(v):return type(v) in (int,float) and math.isfinite(v)

def audit(native, comparison):
    symbol=native.get('symbol')
    source_ok=(isinstance(symbol,str) and bool(symbol) and symbol==comparison.get('symbol')
        and native.get('session')=='regular' and native.get('aggregation')=='market-open'
        and comparison.get('provider')=='Schwab'
        and comparison.get('routingEligible') is False
        and comparison.get('tosComparison',{}).get('model')=='tos-compatible-rfmodel'
        and comparison.get('tosComparison',{}).get('routingEligible') is False)
    result={}
    for frame in FRAMES:
        n=native.get('frames',{}).get(frame) or {}
        r=comparison.get('frames',{}).get(frame) or {}
        g=r.get('tosGrade') or {}
        value=n.get('score');model=g.get('score')
        valid=(source_ok and r.get('provider')=='Schwab' and r.get('fresh') is True
            and r.get('status')=='ready' and type(r.get('contiguousBarCount')) is int
            and r['contiguousBarCount']>=200 and number(value) and 0<=value<=100
            and number(model) and 0<=model<=100 and type(n.get('closeTime')) is int
            and n['closeTime']>0 and n['closeTime']==r.get('time')==g.get('time')==r.get('expectedClose'))
        delta=round(model-value,2) if number(value) and number(model) else None
        result[frame]={'native':value,'schwabTosCompatible':model,'delta':delta,
            'sameVerifiedClose':bool(valid),'passed':bool(valid and abs(model-value)<=TOLERANCE)}
    return {'symbol':symbol,'threshold':TOLERANCE,'frames':result,
        'allEightPassed':all(v['passed'] for v in result.values()),
        'routingEligible':False}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('native',type=Path);parser.add_argument('comparison',type=Path)
    args=parser.parse_args()
    res=audit(json.loads(args.native.read_text()),json.loads(args.comparison.read_text()))
    print(json.dumps(res,allow_nan=False,indent=2))
    return 0 if res['allEightPassed'] else 1

if __name__=='__main__':raise SystemExit(main())

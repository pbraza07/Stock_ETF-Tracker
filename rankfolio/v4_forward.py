"""Isolated paper ledger. No trading credentials or routing imports."""
from v4 import (replay, GROUPS, now, day, root, precision, stats, EASTERN,
                profit_exit_plan, one_percent_profit_plan, net_return)
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json,time
from ath_guard import permitted,signal_allowed
import exchange_calendars as xc
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

calendar=xc.get_calendar('XNYS')
def close(d):
    return int(calendar.session_close(str(d)).timestamp())

def update(row,snap):
    if row['status'] not in ('Pending','Open'):return
    if row['status']=='Pending':
        start=row['start']
        tick=next((a for a in snap['ticks'] if a[0]==start),None)
        if not tick:
            if now>start+3600:row.update(status='Missing entry')
            return
        p=tick[1]
        if row.get('athGuard') and not permitted(p,row['athGuard'].get('priorHigh'),row['athGuard'].get('technicalGrade') if 0<=start-row['t']<=900 else None):
            row.update(status='Filtered',reason='All-time-high technical grade must exceed 85');return
        plan=profit_exit_plan(p,start,row['level'],snap['days'],daily_only=True) or {}
        goal=plan.get('profitExitPrice') or one_percent_profit_plan(p)['profitExitPrice']
        end=calendar.session_offset(str(day(start)),4)
        row.update(status='Open',price=p,goal=goal,expiry=close(end.date()),cursor=start)
    for t,o,h,l,c in snap['ticks']:
        if t<row['cursor']:continue
        if t!=row['cursor']:
            row['gap']=True
            return
        row.pop('gap',None)
        hit=h>=row['goal']
        if hit or t+300>=row['expiry']:
            fill=max(o,row['goal']) if hit else c
            row.update(status='Closed',end=t+300,exit=fill,r=net_return(row['price'],fill),target=hit)
            return
        row.update(mark=c,markAt=t+300,cursor=t+300)
        if t+300==close(day(t)):
            nxt=calendar.next_session(str(day(t)))
            row['cursor']=int(calendar.session_open(nxt).timestamp())

def main():
    path=root/'data/v4-forward.json'
    ledger=json.loads(path.read_text()) if path.exists() else {'rows':[]}
    rows=ledger['rows']
    snapshots={};train=[];failed=[]
    pairs=[(s,k) for k,v in GROUPS.items() for s in v.split()]
    def run(pair):
        s=pair[0];snap={}
        try:
            events=replay(pair,snap)
            snapshots[s]=snap
            return events
        except Exception as e:
            print(s,type(e).__name__,str(e)[:80]);failed.append(s);return []
    with ThreadPoolExecutor(4) as pool:
        for events in pool.map(run,pairs):train.extend(events)
    train=sorted([v for v in train if day(v['end'])<day(now)],key=lambda v:v['t'])
    y=[int(v['r']>0) for v in train]
    ready=len(y)>=40 and min(sum(y),len(y)-sum(y))>=5 and not failed
    if ready:
        models=[make_pipeline(StandardScaler(),LogisticRegression(C=.1)),HistGradientBoostingClassifier(max_iter=30,max_leaf_nodes=4,l2_regularization=5,random_state=4)]
        for m in models:m.fit([v['x'] for v in train],y)
    for row in rows:
        if row['symbol'] in snapshots:update(row,snapshots[row['symbol']])
    seen={(r['symbol'],r['t']) for r in rows}
    active={r['symbol'] for r in rows if r['status'] in ('Pending','Open')}
    detected=int(time.time())
    start=(detected//300+1)*300
    session=day(detected)
    if ready and str(session)>='2026-12-23' and calendar.is_session(str(session)) and start<close(session):
        for s,snap in snapshots.items():
            for v in snap['candidates']:
                if (s,v['t']) in seen or not 0<=detected-v['t']<=1200:continue
                score=sum(float(m.predict_proba([v['x']])[0,1]) for m in models)/2
                status='Filtered' if score<.65 or not precision(v) else 'Overlap' if s in active else 'Pending'
                rows.append(dict(**v,p=score,detected=detected,start=start,status=status))
                if status=='Pending':active.add(s)
    ledger.update(asOf=detected,trained=len(train),ready=ready,failed=failed,scanned=len(snapshots),
                  results=stats([v for v in rows if v['status']=='Closed']))
    print('Forward',len(snapshots),len(train),ready,len(rows),failed)
    if not snapshots:raise RuntimeError('No usable symbols')
    path.write_text(json.dumps(ledger,allow_nan=False))

if __name__=='__main__':main()


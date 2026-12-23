"""Paper research only. No broker imports, credentials or order publication."""
import csv,json,time,math,statistics as st
from datetime import datetime,timezone
from pathlib import Path
from bisect import bisect_right
from concurrent.futures import ThreadPoolExecutor
from urllib.request import Request,urlopen
from functools import lru_cache
from technical_score import score_bars,completed_long_bars,overhead_resistance
from technical_score_v1 import score_bars as legacy
from trade_signals import closed_bars,ema
from entry_setup import ENTRY_WEIGHTS,EASTERN
from entry_performance import profit_exit_plan,one_percent_profit_plan,net_return

now=int(time.time())
root=Path(__file__).resolve().parents[1]
def day(t):return datetime.fromtimestamp(t,EASTERN).date()
def get(s,interval,period):
    url=f'https://query1.finance.yahoo.com/v8/finance/chart/{s}?interval={interval}&range={period}'
    with urlopen(Request(url,headers={'User-Agent':'Mozilla/5.0'}),timeout=15) as f:
        return json.load(f)['chart']['result'][0]
def direction(b,t):
    a=[v[3] for v in b if v[0]<=t][-63:]
    if len(a)<21:return None
    e=ema(a,20)
    return a[-1]>e[-1]>e[-2]
@lru_cache(None)
def daily(s):return get(s,'1d','10y')
@lru_cache(None)
def db(s):return closed_bars(daily(s),1440,1440,now,True)
def replay(pair):
    s,sector=pair
    raw=get(s,'5m','60d')
    bars={'15M':closed_bars(raw,5,15,now,True),'30M':closed_bars(raw,5,30,now,True),
          '1H':closed_bars(get(s,'60m','2y'),60,60,now,True),'1D':db(s),
          '1W':completed_long_bars(daily(s),'1W',now),'1Mo':completed_long_bars(get(s,'1mo','max'),'1Mo',now)}
    ts={k:[v[0] for v in a] for k,a in bars.items()}
    @lru_cache(None)
    def score(k,i,old=False):return (legacy if old else score_bars)(bars[k][max(0,i-240):i])
    days=[(day(t),h,l,c) for t,h,l,c,_ in bars['1D']]
    bench=[db(x) for x in ('SPY','QQQ',sector)]
    q=raw['indicators']['quote'][0]
    ticks=[(t,o,h,l,c) for t,o,h,l,c in zip(raw['timestamp'],q['open'],q['high'],q['low'],q['close']) if t+300<=now and all((o,h,l,c))]
    times=[v[0] for v in ticks]
    output=[]; active=None; above=False; fired=set(); B=bars['15M']
    for i in range(200,len(B)):
        t,h,l,c,_=B[i]
        if day(t)!=day(B[i-1][0]):active=None;fired.clear()
        level=max(a[1] for a in B[i-20:i])
        if active and c<active:active=None;fired.clear()
        if not active and c>level:active=level
        ix={k:bisect_right(a,t) for k,a in ts.items()}
        if min(ix.values())<200:continue
        grades={k:score(k,j) for k,j in ix.items()}
        if not all(grades.values()):continue
        g={k:v['score'] for k,v in grades.items()}
        avg=sum(g[k]*w for k,w in ENTRY_WEIGHTS.items())/100
        vol=grades['15M']['components']['Relative volume']
        atr=100*grades['1D']['atr']/c
        resistance=overhead_resistance([a[1] for a in bars['1D'][:ix['1D']]],c)
        room=100*(resistance/c-1) if resistance else None
        trend=[direction(b,t) for b in bench]
        if vol is None or None in trend:continue
        market=sum(trend)/3
        hits=[]
        if active:
            if 'V1' not in fired and all(score(k,ix[k],True)['score']>=75 for k in ('1H','1D','1W')):hits.append('V1')
            if 'V2' not in fired and min(g['1H'],g['1D'])>=75 and sum(math.floor(x+.5)>=70 for x in g.values())>=4:hits.append('V2')
            fired.update(hits)
        if room is not None:
            composite=.4*avg+.2*vol+15*market+7.5*(min(1,atr)+min(1,room))+5
            if composite>=74.5 and not above:hits.append('V3')
            above=composite>=74.5
        if not hits:continue
        j=bisect_right(times,t)
        if j>=len(times) or times[j]!=t+300 or day(times[j])!=day(t):continue
        start,p,*_=ticks[j]
        plan=profit_exit_plan(p,start,active or level,days,daily_only=True) or {}
        target=plan.get('profitExitPrice') or one_percent_profit_plan(p)['profitExitPrice']
        sessionDays=[d for d,*_ in days if d>=day(start)]
        if len(sessionDays)<5:continue
        last=sessionDays[4]
        path=[]
        for stamp,o,hi,lo,cl in ticks[j:]:
            if day(stamp)>last:break
            path.append((stamp,o,hi,lo,cl))
        if not path or day(path[-1][0])!=last or any(day(a[0])==day(b[0]) and b[0]-a[0]!=300 for a,b in zip(path,path[1:])):continue
        if datetime.fromtimestamp(path[-1][0],EASTERN).hour!=15 or datetime.fromtimestamp(path[-1][0],EASTERN).minute!=55:continue
        x=[avg,vol,atr,room if room is not None else -1,market,*[int(k in hits) for k in ('V1','V2','V3')]]
        for stamp,o,hi,lo,cl in path:
            if hi>=target:break
        output.append(dict(symbol=s,t=t,end=stamp+300,x=x,hits=hits,r=net_return(p,max(o,target) if hi>=target else cl),target=hi>=target))
    return output

def evaluate(events):
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    dates=sorted(set(day(v['t']) for v in events))
    if len(dates)<10:raise ValueError('Too few sessions')
    first=dates[len(dates)//2];test=[v for v in events if day(v['t'])>=first]
    for d in dates[len(dates)//2:]:
        train=[v for v in events if day(v['end'])<d]
        batch=[v for v in test if day(v['t'])==d]
        if len(train)<40 or min(sum((v['r']>0)==k for v in train) for k in (True,False))<5:continue
        X=[v['x'] for v in train];y=[int(v['r']>0) for v in train]
        models=[make_pipeline(StandardScaler(),LogisticRegression(C=.1)),HistGradientBoostingClassifier(max_iter=30,max_leaf_nodes=4,l2_regularization=5,random_state=4)]
        predictions=[m.fit(X,y).predict_proba([v['x'] for v in batch])[:,1] for m in models]
        for v,a,b in zip(batch,*predictions):
            v['p']=float((a+b)/2)
            if v['p']>=.65:v['hits'].append('V4')
    eligible=[v for v in test if 'p' in v]
    if not eligible:raise ValueError('No eligible training folds')
    report={}
    for k in ('V1','V2','V3','V4'):
        busy={};trades=[]
        for v in eligible:
            if k in v['hits'] and busy.get(v['symbol'],0)<=v['t']:
                trades.append(v);busy[v['symbol']]=v['end']
        a=[v['r'] for v in trades]
        report[k]=dict(n=len(a),wins=sum(r>0 for r in a),targets=sum(v['target'] for v in trades),mean=round(st.mean(a),4) if a else None,worst=min(a,default=None))
    return dict(results=report,first=str(day(eligible[0]['t'])),last=str(day(eligible[-1]['t'])),observations=len(eligible),brier=round(st.mean((v['p']-int(v['r']>0))**2 for v in eligible),4),trades=trades)

if __name__=='__main__':
    groups={'XLK':'AAPL MSFT NVDA AMD AVGO ORCL CRM CSCO INTC QCOM','XLY':'AMZN TSLA HD MCD NKE SBUX','XLC':'GOOGL META NFLX DIS','XLF':'JPM BAC GS MS V MA','XLV':'JNJ LLY PFE MRK UNH ABBV','XOM':'','XLE':'XOM CVX','XLP':'WMT KO PEP COST','XLI':'CAT GE'}
    pairs=[(s,k) for k,v in groups.items() for s in v.split()]
    events=[];failed=[]
    def run(pair):
        try:return replay(pair)
        except Exception as exc:
            print(pair,type(exc).__name__,str(exc)[:140],flush=True);failed.append(pair[0]);return []
    with ThreadPoolExecutor(4) as pool:
        for rows in pool.map(run,pairs):events.extend(rows)
    events.sort(key=lambda v:v['t'])
    print('Events',len(events),'failed',failed,flush=True)
    report=evaluate(events)
    report.update(asOf=now,failed=failed,universe=len(pairs),symbols=len(set(v['symbol'] for v in events)))
    print(report['results'],flush=True)
    previous=root/'data/v4.json'
    history=json.loads(previous.read_text()).get('history',[]) if previous.exists() else []
    report['history']=[*history, {k:report[k] for k in ('asOf','first','last','results','observations','brier')}]
    Path('v4.json').write_text(json.dumps(report,allow_nan=False))

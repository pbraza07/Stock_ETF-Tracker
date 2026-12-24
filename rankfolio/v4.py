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
def replay(pair,snapshot=None):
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
    if snapshot is not None:snapshot.update(days=days,ticks=ticks,candidates=[])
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
        x=[avg,vol,atr,room if room is not None else -1,market,*[int(k in hits) for k in ('V1','V2','V3')]]
        if snapshot is not None and day(t)==day(now) and t<=now:
            prior_high=max([h for d,h,_,_ in days if d<day(t)]+[a[1] for a in bars['1Mo'] if a[0]<=t],default=None)
            snapshot['candidates'].append(dict(symbol=s,t=t,x=x,level=active or level,
                technicalScores=g,athGuard=dict(version=1,day=str(day(t)),asOf=t,priorHigh=prior_high,technicalGrade=avg)))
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
        for stamp,o,hi,lo,cl in path:
            if hi>=target:break
        output.append(dict(alternatives=exits(path,p,atr),entry=p,symbol=s,t=t,end=stamp+300,x=x,hits=hits,r=net_return(p,max(o,target) if hi>=target else cl),target=hi>=target))
    return output


def exits(path,p,atr):
    from entry_performance import COST_PER_SIDE as cost
    def price(r):return p*(1+r/100)*(1+cost)/(1-cost)
    out={}
    for name,gain,loss in [('Conservative',.75,1),('Balanced',1,1.5),('Adaptive',atr*.5,atr*.75),('Trailing',None,1.5),('Time decay',1,None)]:
        stop=price(-loss) if loss else None
        target=price(gain) if gain else None
        reason='Day 5'
        sessions=set()
        for stamp,o,hi,lo,cl in path:
            sessions.add(day(stamp))
            fill=cl
            if target and o>=target:
                reason='Target';fill=o;break
            if stop and lo<=stop:
                fill=min(o,stop);reason='Stop';break
            if target and hi>=target:
                reason='Target';fill=target;break
            if name=='Trailing':
                stop=max(stop,hi*.985)
            if name=='Time decay' and len(sessions)>=2 and datetime.fromtimestamp(stamp,EASTERN).strftime('%H:%M')=='15:55' and net_return(p,cl)<0:
                reason='Weak close';break
        out[name]=dict(end=stamp+300,r=net_return(p,fill),target=reason=='Target',reason=reason)
    return out

def stats(rows):
    a=[v['r'] for v in rows]
    wins=sum(r>0 for r in a)
    losses=-sum(min(r,0) for r in a)
    return dict(n=len(a),wins=wins,rate=round(100*wins/len(a),2) if a else None,
        targets=sum(v['target'] for v in rows),mean=round(st.mean(a),4) if a else None,
        worst=min(a,default=None),factor=round(sum(max(r,0) for r in a)/losses,3) if losses else None,
        net10k=round(sum(a)*100,2),stocks=len(set(v['symbol'] for v in rows)))

def select(rows):
    busy={};result=[]
    for v in rows:
        if busy.get(v['symbol'],0)<=v['t']:
            result.append(v);busy[v['symbol']]=v['end']
    return result

def precision(v):
    return v['x'][3]>=1.5 and 0<v['x'][2]<=4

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

        from lightgbm import LGBMClassifier
        from xgboost import XGBClassifier
        from catboost import CatBoostClassifier
        from sklearn.ensemble import GradientBoostingRegressor
        import numpy as np
        challengers=[LGBMClassifier(n_estimators=25,num_leaves=4,min_child_samples=8,n_jobs=1,verbosity=-1,random_state=4),
            XGBClassifier(n_estimators=25,max_depth=2,learning_rate=.08,n_jobs=1,random_state=4),
            CatBoostClassifier(iterations=25,depth=2,thread_count=1,verbose=False,allow_writing_files=False,random_seed=4)]
        Z=np.asarray([v['x'] for v in batch])
        forecasts=[m.fit(np.asarray(X),y).predict_proba(Z)[:,1] for m in challengers]
        returns=[v['r'] for v in train]
        ev,tail=[GradientBoostingRegressor(loss=loss,alpha=.1,n_estimators=25,max_depth=2,min_samples_leaf=8,random_state=4).fit(X,returns).predict(Z) for loss in ('squared_error','quantile')]
        for i,v in enumerate(batch):
            v['models']=dict(zip(['Logistic','HistGB','LightGBM','XGBoost','CatBoost'],[float(a[i]) for a in predictions+forecasts]))
            v['ensemble']=st.mean(v['models'].values())
            v['expected']=float(ev[i]);v['q10']=float(tail[i])
        for v,a,b in zip(batch,*predictions):
            v['p']=float((a+b)/2)
            if v['p']>=.65:v['hits'].append('Original')
    eligible=[v for v in test if 'p' in v]
    if not eligible:raise ValueError('No eligible training folds')
    groups={k:select([v for v in eligible if k in v['hits']]) for k in ('V1','V2','V3','Original')}
    groups['V4']=select([v for v in eligible if 'Original' in v['hits'] and precision(v)])
    trades=groups['V4']
    report={k:stats(a) for k,a in groups.items()}
    variants={k:stats([{**v,**v['alternatives'][k]} for v in trades]) for k in eligible[0]['alternatives']}
    def model_stats(fn):
        return stats(select([v for v in eligible if precision(v) and fn(v)]))
    models={k:model_stats(lambda v:v['models'][k]>=.65) for k in eligible[0]['models']}
    models['Ensemble']=model_stats(lambda v:v['ensemble']>=.65)
    models['Positive EV']=model_stats(lambda v:v['ensemble']>=.65 and v['expected']>0)
    models['Trend + volume']=model_stats(lambda v:v['p']>=.65 and v['x'][4]>=2/3 and v['x'][1]>=70)
    rejected=[dict(symbol=v['symbol'],t=v['t'],r=v['r'],reason='Resistance' if v['x'][3]<1.5 else 'ATR') for v in eligible if 'Original' in v['hits'] and not precision(v)]
    return dict(version=2,variants=variants,models=models,rejected=rejected,results=report,first=str(day(eligible[0]['t'])),last=str(day(eligible[-1]['t'])),observations=len(eligible),brier=round(st.mean((v['p']-int(v['r']>0))**2 for v in eligible),4),trades=trades)

GROUPS={'XLK':'AAPL MSFT NVDA AMD AVGO ORCL CRM CSCO INTC QCOM','XLY':'AMZN TSLA HD MCD NKE SBUX','XLC':'GOOGL META NFLX DIS','XLF':'JPM BAC GS MS V MA','XLV':'JNJ LLY PFE MRK UNH ABBV','XOM':'','XLE':'XOM CVX','XLP':'WMT KO PEP COST','XLI':'CAT GE'}
if __name__=='__main__':
    groups=GROUPS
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
    report['history']=[*history, {k:report[k] for k in ('version','asOf','first','last','results','observations','brier')}]
    Path('v4.json').write_text(json.dumps(report,allow_nan=False))


"""Daily research sleeve. Never publishes to any brokerage feed."""
import csv,json,time,math,re
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from urllib.request import Request,urlopen
from urllib.parse import quote
import pandas as pd
import numpy as np
import warnings
warnings.filterwarnings("ignore",message="X does not have valid feature names.*")
import exchange_calendars as xc
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import HistGradientBoostingClassifier
from catboost import CatBoostClassifier
from lightgbm import LGBMClassifier
from xgboost import XGBClassifier
MAP={
    'communication services': 'XLC', 'telecommunications': 'XLC', 'consumer cyclical': 'XLY', 'consumer discretionary': 'XLY',
    'consumer defensive': 'XLP', 'consumer staples': 'XLP', 'energy': 'XLE',
    'financial services': 'XLF', 'finance': 'XLF', 'financials': 'XLF', 'healthcare': 'XLV', 'health care': 'XLV',
    'industrials': 'XLI', 'technology': 'XLK', 'information technology': 'XLK',
    'basic materials': 'XLB', 'materials': 'XLB', 'real estate': 'XLRE', 'utilities': 'XLU',
}

def fetch(symbol):
    for i in range(3):
        try:
            url='https://query1.finance.yahoo.com/v8/finance/chart/'+quote(symbol)+'?interval=1d&range=10y'
            with urlopen(Request(url,headers={'User-Agent':'Mozilla/5.0'}),timeout=15) as f:
                d=json.load(f)['chart']['result'][0]
            idx=pd.to_datetime(d['timestamp'],unit='s',utc=True).tz_convert('America/New_York').tz_localize(None).normalize()
            a=pd.DataFrame(d['indicators']['quote'][0],index=idx)
            a['adj']=d['indicators']['adjclose'][0]['adjclose']
            a['opening']=a.open*a.adj/a.close
            a['dollars']=a.volume*a.close
            return a[~a.index.duplicated(keep='last')].where(a.adj>0)
        except Exception as e:
            if i==2:print(symbol,type(e).__name__,flush=True)
            time.sleep(.5)
    return None

def stats(nav):
    years={}
    for year,g in nav.groupby(nav.index.year):
        k=nav.index.get_loc(g.index[0])
        years[str(year)]=round(100*(g.iloc[-1]/(nav.iloc[k-1] if k else 1)-1),2)
    rolling=nav/nav.shift(252)-1
    return dict(cagr=round(100*(nav.iloc[-1]**(365.25/(nav.index[-1]-nav.index[0]).days)-1),2),
        drawdown=round(100*(nav/nav.cummax().clip(lower=1)-1).min(),2),
        total=round(100*(nav.iloc[-1]-1),2),years=years,
        rolling40=round(100*(rolling.dropna()>=.4).mean(),2) if len(nav)>252 else None,worstYear=round(100*rolling.min(),2) if len(nav)>252 else None,
        fiveMonths=round(100*(nav.iloc[-1]/nav.asof(nav.index[-1]-pd.DateOffset(months=5))-1),2) if len(nav)>120 else None)

def portfolio(dates,op,cl,targets,cost):
    # Prior positions earn overnight return. New targets trade at the next session open.
    cash=1.;values=np.zeros(cl.shape[1]);curve=[];turnover=0;held=[]
    C=cl.to_numpy();O=op.to_numpy()
    for i,d in enumerate(dates):
        if i:
            held=values>0
            if not np.isfinite(O[i,held]).all() or not np.isfinite(C[i-1,held]).all():raise ValueError(f'Missing held open {d} {list(op.columns[held & ~np.isfinite(O[i])])}')
            values[held]*=O[i,held]/C[i-1,held]
        if i and dates[i-1] in targets:
            w=targets[dates[i-1]]
            equity=cash+values.sum()
            target=w*equity
            for _ in range(5):
                fee=cost*np.abs(target-values).sum()
                target=w*(equity-fee)
            turnover+=np.abs(target-values).sum()/equity
            cash=equity-fee-target.sum()
            values=target
        held=values>0
        if not np.isfinite(C[i,held]).all() or not np.isfinite(O[i,held]).all():raise ValueError(f'Missing held price {d} {list(op.columns[held & ~np.isfinite(C[i])])}')
        values[held]*=C[i,held]/O[i,held]
        curve.append(cash+values.sum())
    nav=pd.Series(curve,index=dates)
    return dict(**stats(nav),turnover=round(turnover,2)),nav

def models():
    return [LogisticRegression(C=.1,max_iter=300),
            HistGradientBoostingClassifier(max_leaf_nodes=6,max_iter=40,l2_regularization=5,random_state=17),
            LGBMClassifier(n_estimators=35,num_leaves=6,n_jobs=1,verbosity=-1,random_state=17),
            XGBClassifier(n_estimators=35,max_depth=3,learning_rate=.06,n_jobs=1,random_state=17),
            CatBoostClassifier(iterations=35,depth=4,thread_count=1,verbose=False,random_seed=17,allow_writing_files=False)]
def forward(latest,cal,o,c):
    """Carry only published decisions across runs, without filling missed dates retrospectively."""
    old=Path('prior.json')
    state=json.loads(old.read_text()).get('forward',{}) if old.exists() else {}
    ledger=state.get('ledger',{})
    now=pd.Timestamp.now(tz='UTC')
    stamp=latest['date']
    if (latest['rebalance'] and stamp not in ledger and
        cal.session_close(stamp)<now<cal.session_open(cal.next_session(stamp))):
        ledger[stamp]=dict(published=int(now.timestamp()),picks=latest['picks'])
    if not ledger:return dict(ledger={},status='Waiting for first weekly close')
    dates=c.loc[min(ledger):].index
    weights={}
    for d,plan in ledger.items():
        if pd.Timestamp(d) not in dates:raise ValueError('Missing ledger date')
        if plan['published']>=cal.session_open(cal.next_session(d)).timestamp():raise ValueError('Late plan')
        w=pd.Series(0.,index=c.columns)
        for p in plan['picks']:
            if p['symbol'] not in c.columns:raise ValueError('Missing forward holding')
            w[p['symbol']]=p['weight']/100
        if w.sum()>1.0001:raise ValueError('Excess exposure')
        if w.sum()>1:w/=w.sum()
        weights[pd.Timestamp(d)]=w.to_numpy()
    if len(dates)<2:return dict(ledger=ledger,status='First plan pending next open')
    _,nav=portfolio(dates,o.loc[dates],c.loc[dates],weights,.001)
    return dict(ledger=ledger,status='Paper tracking',first=min(ledger),net=round(100*(nav.iloc[-1]-1),3),
        drawdown=round(100*(nav/nav.cummax()-1).min(),3))

def main():
    folder=Path(__file__).resolve().parents[1]
    catalog={r['Symbol']:MAP[r['Sector'].lower()] for r in csv.DictReader((folder/'data/market_snapshot.csv').open(encoding='utf-8-sig')) if r['Type']=='Stock' and r['Sector'].lower() in MAP and re.fullmatch('[A-Z][A-Z0-9.-]{0,12}',r['Symbol'])}
    with ThreadPoolExecutor(5) as pool:
        allnames=sorted(set(catalog)|{'SPY'})
        data=dict(zip(allnames,pool.map(fetch,allnames)))
    cal=xc.get_calendar('XNYS')
    now=pd.Timestamp.now(tz='UTC')
    end=pd.Timestamp('2026-12-21')
    if cal.session_close(end)+pd.Timedelta(minutes=15)>now:end=cal.previous_session(end)
    dates=cal.sessions_in_range(end-pd.DateOffset(years=9),end).tz_localize(None)
    end=dates[-1]
    def frame(k):return pd.DataFrame({s:z[k] for s,z in data.items() if z is not None}).reindex(dates)
    adj=frame('adj');opening=frame('opening')
    spy=adj.pop('SPY');so=opening.pop('SPY')
    complete=spy.notna()&so.notna()
    skipped=dates[~complete].strftime('%Y-%m-%d').tolist()
    print('Benchmark gaps',len(skipped),skipped[:5],skipped[-5:],flush=True)
    if complete.sum()<1900:raise ValueError('Insufficient SPY sessions')
    dates=dates[complete];end=dates[-1]
    spy=spy.loc[dates];so=so.loc[dates];adj=adj.loc[dates];opening=opening.loc[dates]
    names=sorted(s for s in adj if pd.notna(adj[s].iloc[-1]) and adj[s].count()>300 and adj[s].dropna().size==len(adj[s].loc[adj[s].first_valid_index():]) and opening[s].loc[adj[s].first_valid_index():].notna().all())
    print('Coverage',len(names),'of',len(catalog),flush=True)
    if len(names)<.75*len(catalog):raise ValueError('Coverage too low')
    c=adj[names];o=opening[names]
    dollar=frame('dollars')[names].loc[dates].rolling(20).mean()
    ret=c.pct_change(fill_method=None)
    vol=ret.rolling(63).std()*np.sqrt(252)
    mom=c.shift(21)/c.shift(252)-1
    hi=c/c.rolling(126).max()-1
    trend=c/c.rolling(100).mean()-1
    sec=pd.DataFrame({k:ret[[s for s in names if catalog[s]==k]].mean(axis=1).rolling(63).sum() for k in set(catalog.values())})
    sector=pd.DataFrame({s:sec[catalog[s]] for s in names})
    features=[mom,c/c.shift(63)-1,c/c.shift(21)-1,c/c.shift(5)-1,vol,ret.rolling(21).std(),hi,trend,sector,dollar,dollar/dollar.shift(21)]
    X=np.stack([z.rank(axis=1,pct=True).to_numpy() for z in features],axis=-1)
    future=(o.shift(-22)/o.shift(-1)).div(so.shift(-22)/so.shift(-1),axis=0)
    Y=future.to_numpy()
    mask=np.isfinite(X).all(axis=2)&(dollar.to_numpy()>=50e6)&(vol.to_numpy()>0)
    week=[i for i,d in enumerate(dates) if cal.next_session(d).date().isocalendar().week!=d.date().isocalendar().week]
    first=next(i for i in week if dates[i]>=end-pd.DateOffset(years=5))
    signal=week+[len(dates)-1] if week[-1]!=len(dates)-1 else week
    marketMA=spy.rolling(200).mean()
    marketVol=spy.pct_change().rolling(21).std()*np.sqrt(252)
    sample=["LRCX","VRTX","CME","DHR","UNH"] # random.Random(2461130507).sample(sorted(universe),5)
    if not set(sample)<=set(names):raise ValueError('Original sample unavailable')
    month=[i for i in range(first,len(dates)) if cal.next_session(dates[i]).month!=dates[i].month]
    month=sorted(set([first]+month))
    signal=sorted(set(signal+month))
    targets={'AI':{},'Five':{}}
    year=None;latest=None
    for i in signal:
        if i<first:continue
        d=dates[i]
        if d.year!=year:
            year=d.year
            train=[j for j in week if i-1008<=j and j+22<i]
            valid=mask[train]&np.isfinite(Y[train])
            F=X[train][valid];L=(Y[train][valid]>1).astype(int)
            fitted=[model.fit(F,L) for model in models()]
            print('Fit',year,len(L),flush=True)
        ix=np.where(mask[i])[0]
        if len(ix)<40:raise ValueError('Too few eligible stocks')
        probabilities=np.column_stack([m.predict_proba(X[i,ix])[:,1] for m in fitted])
        ranks=pd.DataFrame(probabilities).rank(pct=True).mean(axis=1).to_numpy()
        budget=min(1,.15/max(.01,marketVol.iloc[i]))*(1 if spy.iloc[i]>marketMA.iloc[i] else .25)
        for strategy in targets:
            score=X[i,ix,0] if strategy=='Momentum' else .5*ranks+.5*X[i,ix,0]
            selected=[];sectors={};weights=np.zeros(len(names))
            for j in np.argsort(-score):
                n=ix[j];s=names[n];k=catalog[s]
                if strategy=='Five' and s not in sample:continue
                if trend.iat[i,n]<=0 or mom.iat[i,n]<=0 or sectors.get(k,0)>=2:continue
                sectors[k]=sectors.get(k,0)+1
                weights[n]=budget*.1*min(1,.35/vol.iat[i,n])*(score[j] if strategy=='Five' else 1)
                selected.append(dict(symbol=s,sector=k,weight=round(100*weights[n],3),rank=round(100*score[j],1)))
                if len(selected)==10:break
            targets[strategy][d]=weights
            if strategy=='AI':
                latest=dict(date=str(d.date()),picks=selected,exposure=round(100*weights.sum(),2),rebalance=i in week,eligible=len(ix))
                if i in week:plan=latest
    index=dates[first:]
    results={};series={}
    base=np.array([.1 if n in sample else 0 for n in names])
    stocks={n:dict(hold=stats(c[n].loc[index]/c[n].loc[index[0]])) for n in sample}
    for label,period in [('weekly',week),('monthly',month)]:
        def simulate(kind,w,cost=.001):
            plans={dates[i]:w[dates[i]] for i in period if i>=first}
            results[label+kind],series[label+kind]=portfolio(index,o.iloc[first:],c.iloc[first:],plans,cost)
        simulate('Full',targets['AI'])
        simulate('Five',targets['Five'])
        simulate('Stress',targets['Five'],.003)
        simulate('Fixed',{d:base for d in targets['AI']})
        simulate('Top10',{d:w*(base>0) for d,w in targets['AI'].items()})
        for n in sample:
            j=names.index(n)
            # Each sleeve starts at one fifth of total capital, half maximum invested.
            plans={dates[i]:np.array([5*targets['Five'][dates[i]][j]]) for i in period if i>=first}
            stocks[n][label],_=portfolio(index,o[[n]].loc[index],c[[n]].loc[index],plans,.001)
    report=dict(seed=2461130507,first=str(index[0].date()),last=str(index[-1].date()),stocks=stocks,results=results,coverage=len(names),skipped=skipped)
    print('Results',results,flush=True)
    Path('sample.json').write_text(json.dumps(report,allow_nan=False))
if __name__=='__main__':main()

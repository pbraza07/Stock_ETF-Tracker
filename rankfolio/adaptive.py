"""V4.1 weekly paper experiment. Does not connect to a broker."""
from trend import (Path, MAP, csv, re, ThreadPoolExecutor, fetch, xc, pd, np,
                   models, LogisticRegression, portfolio, stats, forward, time, json)

from urllib.request import Request,urlopen
from urllib.parse import quote

def dated_fetch(symbol,through):
    for i in range(3):
        try:
            url='https://query1.finance.yahoo.com/v8/finance/chart/'+quote(symbol)+f'?interval=1d&period1={through-315576000}&period2={through}'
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


def main():
    folder=Path(__file__).resolve().parents[1]
    catalog={r['Symbol']:MAP[r['Sector'].lower()] for r in csv.DictReader((folder/'data/market_snapshot.csv').open(encoding='utf-8-sig')) if r['Type']=='Stock' and r['Sector'].lower() in MAP and re.fullmatch('[A-Z][A-Z0-9.-]{0,12}',r['Symbol'])}
    with ThreadPoolExecutor(5) as pool:
        allnames=sorted(set(catalog)|{'SPY'})
        data=dict(zip(allnames,pool.map(fetch,allnames)))
    cal=xc.get_calendar('XNYS')
    now=pd.Timestamp.now(tz='UTC')
    end=cal.date_to_session(now.tz_convert('America/New_York').date(),direction='previous')
    if cal.session_close(end)+pd.Timedelta(minutes=15)>now:end=cal.previous_session(end)
    dates=cal.sessions_in_range(end-pd.DateOffset(years=9),end).tz_localize(None)
    end=dates[-1]
    # Re-request stale full histories with a session-specific end. Never splice adjusted series.
    def current(s):
        return data[s] is not None and end in data[s].index and pd.notna(data[s].loc[end,'adj'])
    stale=[s for s in allnames if not current(s)]
    if stale:
        through=int((end+pd.Timedelta(days=1)).tz_localize('America/New_York').timestamp())
        with ThreadPoolExecutor(4) as pool:
            for s,z in zip(stale,pool.map(lambda s:dated_fetch(s,through),stale)):
                if z is not None and end in z.index and len(z)>300 and pd.notna(z.loc[end,'adj']):
                    data[s]=z
    def frame(k):return pd.DataFrame({s:z[k] for s,z in data.items() if z is not None}).reindex(dates)
    adj=frame('adj');opening=frame('opening')
    spy=adj.pop('SPY');so=opening.pop('SPY')
    complete=spy.notna()&so.notna()
    skipped=dates[~complete].strftime('%Y-%m-%d').tolist()
    print('Benchmark gaps',len(skipped),skipped[:5],skipped[-5:],flush=True)
    if complete.sum()<1900:raise ValueError('Insufficient SPY sessions')
    if skipped and skipped!=[str(dates[-1].date())]:raise ValueError('Incomplete benchmark history')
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
    mask=np.isfinite(X).all(axis=2)&(dollar.to_numpy()>=50e6)&(vol.to_numpy()>0)
    week=[i for i,d in enumerate(dates) if cal.next_session(d).date().isocalendar().week!=d.date().isocalendar().week]
    first=next(i for i in week if dates[i]>=end-pd.DateOffset(years=5))
    signal=week+[len(dates)-1] if week[-1]!=len(dates)-1 else week
    marketMA=spy.rolling(200).mean()
    marketVol=spy.pct_change().rolling(21).std()*np.sqrt(252)
    labels=['Momentum','Breakout','Pullback','Accumulation proxy','Reversion','Continuation']
    flow=frame('dollars')[names].loc[dates]
    ma20=c.rolling(20).mean()
    setups=np.stack([
        (mom>0)&(X[:,:,0]>.8)&(c>ma20),
        (c>c.shift().rolling(40).max())&(flow>1.25*dollar),
        (trend>0)&(c<ma20)&(ret>0),
        ((np.sign(ret)*flow).rolling(10).sum()>3*dollar)&(trend>0),
        (c<ma20-1.5*c.rolling(20).std())&(ret>0),
        (trend>0)&(ma20>ma20.shift(10))&(ret>0)&(mom>0)
    ],axis=-1)
    bull=(spy>marketMA).to_numpy()
    market=np.stack([bull,marketVol.to_numpy(),spy.pct_change(21).to_numpy()],axis=1)
    X=np.concatenate([X,setups,np.repeat(market[:,None,:],len(names),axis=1)],axis=2)
    ok=mask&setups.any(axis=2)&np.isfinite(X).all(axis=2)
    exits={j:k+1 for j,k in zip(week,week[1:]) if k+1<len(dates)}
    net=np.full(ok.shape,np.nan)
    for j,k in exits.items():
        net[j]=o.iloc[k]/o.iloc[j+1]*(1-.001)/(1+.001)-1
    def batch(rows):
        valid=ok[rows]&np.isfinite(net[rows])
        return X[rows][valid],net[rows][valid]
    def predict(f):
        return np.column_stack([m.predict_proba(f)[:,1] for m in fitted])
    plans={};quarter=None;wins=[];errors=[];history=[];counts=np.zeros(6,int)
    for i in signal:
        if i<first:continue
        d=dates[i]
        if quarter!=(d.year,d.quarter):
            quarter=(d.year,d.quarter)
            rows=[j for j,k in exits.items() if i-1008<=j and k<i]
            split=rows[-39]
            f,y=batch([j for j in rows if exits[j]<split])
            u,z=batch(rows[-39:])
            if len(y)<500 or len(z)<100:raise ValueError('Too few training examples')
            fitted=[m.fit(f,y>0) for m in models()]
            raw=predict(u)
            loss=((raw-(z>0)[:,None])**2).mean(axis=0)
            weights=1/np.maximum(.001,loss)
            weights/=weights.sum()
            calibrator=LogisticRegression(C=10).fit((raw@weights)[:,None],z>0)
            gain=z[z>0].mean();lossSize=-z[z<=0].mean()
        ix=np.flatnonzero(ok[i])
        probs=calibrator.predict_proba((predict(X[i,ix])@weights)[:,None])[:,1] if len(ix) else np.array([])
        edge=probs*gain-(1-probs)*lossSize
        budget=min(1,.15/max(.01,marketVol.iloc[i]))*(1 if bull[i] else .25)
        w=np.zeros(len(names));sectors={};watch=[];picks=[]
        for pos in np.argsort(-edge):
            j=ix[pos];symbol=names[j];sectorName=catalog[symbol]
            reason=('Low expected return' if edge[pos]<.003 else 'Probability below 55%' if probs[pos]<.55
                    else 'Sector cap' if sectors.get(sectorName,0)>=2 else 'Position limit' if len(picks)>=10 else 'Paper candidate')
            if reason=='Paper candidate':
                w[j]=budget*.10*min(1,.35/vol.iat[i,j])
                sectors[sectorName]=sectors.get(sectorName,0)+1
            row=dict(symbol=symbol,dailyVol=round(float(vol.iat[i,j])/np.sqrt(252),6),weight=round(100*w[j],4),probability=round(100*probs[pos],2),
                     expected=round(100*edge[pos],3),reason=reason,
                     setups=[labels[k] for k in np.flatnonzero(setups[i,j])])
            watch.append(row)
            if w[j]>0:
                picks.append(row)
                if i in exits:wins.append(bool(net[i,j]>0))
        plans[d]=w
        if i in exits:
            errors.extend(((probs-(net[i,ix]>0))**2).tolist())
            counts+=setups[i,ix].sum(axis=0)
        latest=dict(date=str(d.date()),rebalance=i in week,picks=picks,watch=watch,
                    regime='Above SPY 200-day average' if bull[i] else 'Defensive',
                    exposure=round(100*w.sum(),2))
        if i in week:history.append(latest)
    index=dates[first:]
    results={}
    for key,cost in [('base',.001),('stress',.003)]:
        results[key],_=portfolio(index,o.loc[index],c.loc[index],plans,cost)
    # Predeclared challenger: trade every second decision, holding until the next one.
    alternate={d:plans[d] for d in list(plans)[::2]}
    for key,cost in [('fortnight',.001),('fortnightStress',.003)]:
        results[key],_=portfolio(index,o.loc[index],c.loc[index],alternate,cost)
    session=cal.next_session(end)
    window=dict(day=str(session.date()),start=int(cal.session_open(session).timestamp()),
                end=int(cal.session_close(session).timestamp()))
    results['SPY']=stats(spy.loc[index]/spy.loc[index[0]])
    report=dict(window=window,missing=skipped,first=str(index[0].date()),last=str(end.date()),coverage=len(names),universe=names,
                results=results,latest=latest,weekly=history[-1],forward=forward(dict(latest,rebalance=latest['rebalance'] and not skipped),cal,o,c),
                setupCounts=dict(zip(labels,counts.tolist())),observations=len(wins),
                winRate=round(100*np.mean(wins),2) if wins else None,brier=round(np.mean(errors),5),
                modelWeights=weights.tolist(),asOf=int(time.time()))
    assert all(sum(x['weight'] for x in h['picks'])<=100.001 and len(h['picks'])<=10 for h in history)
    Path('adaptive.json').write_text(json.dumps(report,allow_nan=False))
    print('Results',results,flush=True)

if __name__=='__main__':main()

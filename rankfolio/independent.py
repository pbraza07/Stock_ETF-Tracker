"""Independent long-only research. No previous strategy feed, account or order imports."""
import csv,json,time,math,re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from datetime import datetime,date,timedelta
from zoneinfo import ZoneInfo
from urllib.request import Request,urlopen
from urllib.parse import quote
import numpy as np
import pandas as pd
import exchange_calendars as xc
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.ensemble import HistGradientBoostingClassifier
from lightgbm import LGBMClassifier
from xgboost import XGBRegressor
from catboost import CatBoostClassifier
ET=ZoneInfo('America/New_York')
MAP={
    'communication services': 'XLC', 'telecommunications': 'XLC', 'consumer cyclical': 'XLY', 'consumer discretionary': 'XLY',
    'consumer defensive': 'XLP', 'consumer staples': 'XLP', 'energy': 'XLE',
    'financial services': 'XLF', 'finance': 'XLF', 'financials': 'XLF', 'healthcare': 'XLV', 'health care': 'XLV',
    'industrials': 'XLI', 'technology': 'XLK', 'information technology': 'XLK',
    'basic materials': 'XLB', 'materials': 'XLB', 'real estate': 'XLRE', 'utilities': 'XLU',
}
NAMES=['Momentum breakout','Trend continuation','Pullback recovery','Mean reversion','Sector rotation','Relative strength','Volatility contraction']
FEATURES='trend move volume atr room liquidity spy qqq sectorMove relative vix vixMove gap vwap volatility breadth timeSlot'.split()
def bars(s,now):
    url='https://query1.finance.yahoo.com/v8/finance/chart/'+quote(s)+'?interval=5m&range=60d&includePrePost=false'
    with urlopen(Request(url,headers={'User-Agent':'Mozilla/5.0'}),timeout=12) as f:
        raw=json.load(f)['chart']['result'][0]
    idx=pd.to_datetime(raw['timestamp'],unit='s',utc=True).tz_convert(ET)
    z=pd.DataFrame(raw['indicators']['quote'][0],index=idx)
    if s=='^VIX':z['volume']=0
    z=z.dropna()
    z=z[~z.index.duplicated()].sort_index()
    z=z[(z.index.minute%5==0)&(z.index.second==0)&(z.index+pd.Timedelta(minutes=5)<=now)]
    z=z.between_time('09:30','15:59')
    z=z[(z.close>0)&(z.open>0)&(z.low>0)&(z.high>=z.low)]
    z=z.resample('15min',closed='left',label='right').agg({'open':'first','high':'max','low':'min','close':'last','volume':'sum'}).where(z.close.resample('15min',closed='left',label='right').count()==3).dropna()
    if len(z)<300:raise ValueError('short history')
    return z
def features(s,sector,z,bench):
    c=z.close; d=z.index.normalize()
    daily=z.groupby(d).agg({'open':'first','close':'last','high':'max','low':'min','volume':'sum'})
    prev=daily.close.shift()
    tr=pd.concat([daily.high-daily.low,(daily.high-prev).abs(),(daily.low-prev).abs()],axis=1).max(axis=1)
    def align(a):return a.reindex(d).to_numpy()
    a=pd.DataFrame(index=z.index)
    a['atr']=align(tr.rolling(14).mean().shift())/c*100
    a['liquidity']=align((daily.close*daily.volume).rolling(15).mean().shift())/1e6
    a['gap']=align((daily.open/prev-1)*100)
    hist=np.stack([align(daily.high.shift(i)) for i in range(1,31)],axis=1)
    room=(hist/c.to_numpy()[:,None]-1)*100
    a['room']=np.where(room>0,room,np.inf).min(axis=1)
    a['room']=a.room.replace(np.inf,-1)
    a['vwap']=100*(c/((c*z.volume).groupby(d).cumsum()/z.volume.groupby(d).cumsum())-1)
    a['timeSlot']=z.index.hour*4+z.index.minute//15
    a['move']=c.pct_change(4)*100
    fast=c.ewm(span=8).mean();slow=c.ewm(span=26).mean()
    a['trend']=(fast/slow-1)*100
    a['volume']=z.volume/z.volume.rolling(20).mean().shift()
    a['volatility']=c.pct_change().rolling(8).std()*100
    for key,k in [('spy','SPY'),('qqq','QQQ'),('sectorMove',sector),('vixMove','^VIX')]:
        a[key]=bench[k].close.pct_change(4)*100
    a['vix']=bench['^VIX'].close
    a['breadth']=bench['breadth']
    a['relative']=a.move-a.spy
    prior=z.high.rolling(20).max().shift()
    setups=[(c>prior)&(a.volume>1.2),(fast>slow)&(c>fast)&(c.shift()<=fast.shift()),
        (c>slow)&(c.shift()<=slow.shift())&(slow>slow.shift(4)),
        (c.shift()<slow.shift()-1.5*c.rolling(20).std().shift())&(c>c.shift()),
        (a.sectorMove>a.spy+.3)&(a.move>a.sectorMove)&(a.volume>1),
        (a.relative>.6)&(a.move>0)&(a.volume>1.2),
        (a.volatility.shift()<a.volatility.rolling(40).median().shift()*.65)&(c>z.high.rolling(5).max().shift())]
    a['setup']=np.select(setups,NAMES,default='')
    a['symbol']=s;a['sector']=sector;a['price']=c
    a['level']=z.low.rolling(4).min()
    a=a.replace([np.inf,-np.inf],np.nan).dropna()
    selected=a[(a.setup!='')&(a.liquidity>=50)].copy()
    return a,selected
def label(z,candidates):
    # Enter one full bar later. Stop first on ambiguous bars, gap fills at open.
    days=z.index.normalize().unique()
    ends={d:days[i+4] for i,d in enumerate(days[:-4])}
    vals=z[['open','high','low','close']].to_numpy()
    out=[]
    for t in candidates.index:
        i=z.index.get_loc(t)+2
        if i>=len(z) or z.index[i].date()!=t.date():continue
        last=ends.get(t.normalize())
        if last is None:continue
        end=z.index.searchsorted(last+pd.Timedelta(hours=16))
        if end>=len(z) or z.index[end]!=last+pd.Timedelta(hours=16):continue
        p=vals[i,0]
        if p<=0:continue
        goal=p*1.01*1.0005/.9995;stop=p*.985
        for j in range(i,end+1):
            o,h,l,fill=vals[j]
            if o>=goal:fill=o;break
            if l<=stop:fill=min(o,stop);break
            if h>=goal:fill=goal;break
        out.append((t,z.index[j],100*(fill*.9995/(p*1.0005)-1),j-i+1))
    return candidates.join(pd.DataFrame(out,columns=['time','end','ret','bars']).set_index('time'),how='inner') if out else None

def fit(train,cal,test):
    y=(train.ret>0).astype(int).values
    if min(np.bincount(y,minlength=2))<10 or (cal.ret>0).nunique()<2:raise ValueError('Insufficient outcomes')
    numeric=FEATURES+['setupCode']
    def x(df):return df[numeric].to_numpy()
    cats=FEATURES+['setup','sector']
    models=[make_pipeline(StandardScaler(),LogisticRegression(C=.1,max_iter=500)),
        HistGradientBoostingClassifier(max_iter=40,max_leaf_nodes=6,l2_regularization=5,random_state=4),
        LGBMClassifier(n_estimators=40,num_leaves=6,n_jobs=1,verbosity=-1,random_state=4)]
    for m in models:m.fit(x(train),y)
    cat=CatBoostClassifier(iterations=40,depth=4,verbose=False,allow_writing_files=False,random_seed=4,thread_count=2)
    cat.fit(train[cats],y,cat_features=['setup','sector'])
    def raw(df):
        return np.column_stack([m.predict_proba(x(df))[:,1] for m in models]+[cat.predict_proba(df[cats])[:,1]])
    calibrator=LogisticRegression(C=1).fit(raw(cal).mean(axis=1,keepdims=True),(cal.ret>0).astype(int))
    scores=raw(test)
    result=test.copy()
    result['prob']=calibrator.predict_proba(scores.mean(axis=1,keepdims=True))[:,1]
    result['rankScore']=scores[:,2]
    for key,params in [('ev',{}),('down',dict(objective='reg:quantileerror',quantile_alpha=.1))]:
        reg=XGBRegressor(n_estimators=45,max_depth=3,learning_rate=.07,n_jobs=1,random_state=4,**params)
        reg.fit(x(train),train.ret.values)
        result[key]=reg.predict(x(test))
    result['passed']=(result.prob>=.80)&(result.ev>=.35)&(result.atr<=4)&(result.atr>0)&(result.room>=1.5)&(result.down>=-2)
    return result
def split(history,asof):
    h=history[history.end<asof]
    dates=h.index.normalize().unique().sort_values()
    if len(dates)<6:raise ValueError('Insufficient sessions')
    cut=dates[int(.7*len(dates))]
    return h[h.end<cut],h[h.index>=cut]
def summary(rows):
    busy={};picked=[]
    for t,v in rows.sort_index().iterrows():
        if v.symbol in busy and t<=busy[v.symbol]:continue
        picked.append(v);busy[v.symbol]=v.end
    r=np.array([v.ret for v in picked])
    return dict(count=len(r),wins=int(sum(r>0)),mean=float(r.mean()) if len(r) else None,
                net=round(float(r.sum()*100),2),worst=float(r.min()) if len(r) else None,
                withinFive=int(sum(v.ret>=.9999 for v in picked)))
def main():
    now=pd.Timestamp.now(tz=ET)
    root=Path(__file__).resolve().parents[1]
    universe={r['Symbol']:MAP[r['Sector'].lower()] for r in csv.DictReader((root/'data/market_snapshot.csv').open(encoding='utf-8-sig')) if r['Type']=='Stock' and r['Sector'].lower() in MAP and re.fullmatch('[A-Z][A-Z0-9.-]{0,12}',r['Symbol'])}
    print('Universe',len(universe),flush=True)
    calendar=xc.get_calendar('XNYS')
    today=str(now.date());session=calendar.date_to_session(today,direction='previous')
    if now<calendar.session_open(session)+pd.Timedelta(minutes=15):session=calendar.previous_session(session)
    expected=min(now.floor('15min'),calendar.session_close(session).tz_convert(ET))
    def fetch(s):
        for attempt in range(2):
            try:return bars(s,now)
            except Exception as e:
                if attempt:print(s,type(e).__name__,str(e)[:60],flush=True);return None
                time.sleep(.6)
    symbols=sorted(set(universe.values())|{'SPY','QQQ','^VIX'})
    with ThreadPoolExecutor(5) as pool:
        bench=dict(zip(symbols,pool.map(fetch,symbols)))
        if any(bench[k] is None for k in ['SPY','QQQ','^VIX']):raise ValueError('Missing benchmarks')
        bench['breadth']=pd.concat([bench[k].close.pct_change(4) for k in sorted(set(universe.values())) if bench[k] is not None],axis=1).gt(0).mean(axis=1)
        scanned=[];failed=[];history=[];current=[]
        for s,z in zip(universe,pool.map(fetch,universe)):
            if z is None or bench[universe[s]] is None:failed.append(s);continue
            a,c=features(s,universe[s],z,bench)
            if expected in a.index:
                scanned.append(s)
                if expected in c.index:current.append(c.loc[[expected]])
            else:failed.append(s)
            if not c.empty:
                # Limit correlated training observations per symbol and day
                h=label(z,c.groupby([c.index.normalize(),'setup']).head(1))
                if h is not None and not h.empty:history.append(h)
    print('Coverage',len(scanned),'failed',len(failed),'histories',len(history),flush=True)
    if not scanned or not history:raise ValueError('No complete scans')
    hist=pd.concat(history).sort_index()
    hist['setupCode']=hist.setup.map(NAMES.index)
    dates=hist.index.normalize().unique().sort_values()
    cut=dates[int(.75*len(dates))]
    tr,cal=split(hist,cut)
    test=fit(tr,cal,hist[hist.index>=cut])
    review=dict(first=str(cut.date()),last=str(test.index.max().date()),train=len(tr),cal=len(cal),tested=len(test),
        maxScore=float(test.prob.max()),scorePass=int((test.prob>=.8).sum()),
        brier=float(((test.prob-(test.ret>0).astype(float))**2).mean()),baseline=summary(test),selected=summary(test[test.passed]))
    print('Validation',review,flush=True)
    tr,cal=split(hist,now.normalize())
    candidates=[]
    earnings=json.loads((root/'rankfolio/earnings.json').read_text())
    if current:
        c=pd.concat(current);c['setupCode']=c.setup.map(NAMES.index)
        scored=fit(tr,cal,c).sort_values(['passed','ev','rankScore'],ascending=False)
        for t,r in scored.iterrows():
            e=earnings.get(r.symbol,{})
            clear=bool(e.get('date') and e['date']>str((t+pd.Timedelta(days=2)).date()) and e.get('checked','')>=str((t-pd.Timedelta(days=7)).date()))
            candidates.append(dict(symbol=r.symbol,setup=r.setup,p=float(r.prob),ev=float(r.ev),down=float(r.down),atr=float(r.atr),room=float(r.room),level=float(r.level),eligible=bool(r.passed and clear),earningsClear=clear))
    output=dict(asOf=int(time.time()),bar=int(expected.timestamp()),session=str(session.date()),universe=len(universe),
        close=int(calendar.session_close(session).timestamp()),expiry=int(calendar.session_close(calendar.session_offset(session,4)).timestamp()),
        scanned=sorted(scanned),failed=sorted(failed),training=len(tr),calibration=len(cal),review=review,candidates=candidates)
    Path('independent.json').write_text(json.dumps(output,allow_nan=False))
if __name__=='__main__':main()

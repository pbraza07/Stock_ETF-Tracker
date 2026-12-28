"""Isolated static-publisher historical refresh. Never imports Schwab/routing modules.
The overlay is private to the static release branch and never written to main.
"""
import hashlib
import math
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from datetime import datetime, timezone, timedelta
import pandas as pd
import exchange_calendars as xc

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
FILES=('data/market_snapshot.csv','data/snapshot_metadata.json','data/monthly_returns_10y.csv','data/monthly_returns_full_history.csv','data/rankfolio_sector_scores.csv')
OVER=ROOT/'history-source'
OUT=ROOT/'rankfolio-dist'
META=OVER/'manifest.json'
LEDGERS=('data/top12_recession_history.json','data/top12_max_profit_history.json')

def run(*args,**kw):return subprocess.run(args,cwd=ROOT,check=True,**kw)
def read(path,default=None):
    try:return json.loads(path.read_text())
    except (OSError,ValueError):return default if default is not None else {}
def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value,separators=(',',':'),allow_nan=False))
def calendar(now=None):
    now=now or datetime.now(timezone.utc)
    start=(now-timedelta(days=60)).date().isoformat();end=(now+timedelta(days=60)).date().isoformat()
    return {key:[[str(d.date()),int(r['open'].timestamp()),int(r['close'].timestamp())] for d,r in xc.get_calendar(name).schedule.loc[start:end].iterrows()] for key,name in [('equities','XNYS'),('futures','CMES')]}
def expected(rows,now=None,delay=0):
    now=now or datetime.now(timezone.utc).timestamp()
    return max((d for d,o,c in rows if c+delay<=now),default='')
def newest(path):
    dates=pd.read_csv(path,usecols=['Data As Of'])['Data As Of'].astype(str)
    return max((v for v in dates if len(v)==10 and v[4]=='-' and v[7]=='-'),default='')
def universe():return hashlib.sha256((ROOT/'data/default_universe.csv').read_bytes()).hexdigest()
def stamp(path):return read(path).get('updated_at_et','')
def score_stamp(path):
    try:return str(pd.read_csv(path,usecols=['AsOf'])['AsOf'].iloc[0])
    except (OSError,ValueError,IndexError):return ''
def copy(src,dst):dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(src,dst)
def source_overlay():
    """Only apply an overlay for the identical universe and newer source data."""
    m=read(META)
    if m.get('universe')!=universe() or not all((OVER/f).is_file() for f in FILES):return False
    original=(newest(ROOT/FILES[0]),stamp(ROOT/FILES[1]))
    overlay=(newest(OVER/FILES[0]),stamp(OVER/FILES[1]))
    if overlay<original:return False
    if overlay==original and score_stamp(OVER/FILES[-1])<=score_stamp(ROOT/FILES[-1]):return False
    for f in FILES:copy(OVER/f,ROOT/f)
    return True

def prepare(request,force,auto):
    prior=read(META);source_overlay()
    report=dict(prior.get('report') or {})
    if not force:return
    now=datetime.now(timezone.utc)
    sessions=calendar(now);target=expected(sessions['equities'],now.timestamp())
    before=newest(ROOT/FILES[0]);notes=[];state='completed'
    # a manual intraday request may check the previous session, not claim today's close
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        backup=Path(td)
        for f in (*FILES,*LEDGERS):copy(ROOT/f,backup/f)
        try:
            if before<target:
                # The normal audited snapshot generator, restricted to this checkout.
                run(sys.executable,'scripts/update_snapshot.py',timeout=2700)
                run(sys.executable,'scripts/validate_25y_snapshot.py',timeout=300)
                run(sys.executable,'scripts/validate_25y_monthly.py',timeout=300)
                run(sys.executable,'scripts/verify_annual_returns.py',timeout=900)
                after=newest(ROOT/FILES[0]);actual_expected=expected(calendar()['equities'])
                if after<target or after>actual_expected:raise ValueError('Expected completed session not verified')
                old=pd.read_csv(backup/FILES[0]);new=pd.read_csv(ROOT/FILES[0]);dates=new.set_index('Symbol')['Data As Of'].astype(str)
                original=old.set_index('Symbol')['Data As Of'].astype(str)
                if not set(original.index)<=set(dates.index) or (dates.reindex(original.index)<original).any():raise ValueError('Snapshot lost or regressed instruments')
                notes.append('Snapshot verified through '+after)
            else:notes.append('Latest completed snapshot already available: '+before)
            run(sys.executable,'scripts/update_top12_rankings.py','--local-only',timeout=1200)
            # Keep the regenerated public score table/verified source, not huge private copies of ledgers.
            # Store compact point-in-time observations; static history output merges these with original ledgers.
            observations=prior.get('observations',[])
            snapshot=pd.read_csv(ROOT/FILES[0]);from current_stock_ranks import rank_snapshot
            ranked,_,_=rank_snapshot(snapshot,'Sustained momentum')
            scores=pd.read_csv(ROOT/FILES[-1]);stamp_now=score_stamp(ROOT/FILES[-1])
            def pairs(rows,col):return [[str(s),float(v)] for s,v in zip(rows.Symbol,rows[col]) if pd.notna(v) and math.isfinite(float(v))]
            observations.append({'at':stamp_now,'pairs':[pairs(ranked,'Score'),pairs(scores,'Recession Score'),pairs(scores,'Max Profit Score')]})
            observations=observations[-180:]
            for f in FILES:copy(ROOT/f,OVER/f)
            prior={'universe':universe(),'observations':observations}
            notes.append('Public model rankings recalculated')
        except (OSError,ValueError,RuntimeError,subprocess.SubprocessError,KeyError) as e:
            for f in (*FILES,*LEDGERS):copy(backup/f,ROOT/f)
            state='partial';notes.append('Historical source refresh not verified; retained prior source ('+type(e).__name__+')')
        finally:
            # Never reconstruct or replace the source ledger outside this build.
            for f in LEDGERS:copy(backup/f,ROOT/f)
    report={'requestId':max(int(request or 0),int(report.get('requestId',0))),'autoSession':auto or report.get('autoSession',''),'state':state,'attemptedAt':int(now.timestamp()),'notes':notes,'expectedEquitySession':target}
    prior['report']=report;write(META,prior)

def finalize():
    sessions=calendar();write(OUT/'market-sessions.json',sessions)
    m=read(META);report=m.get('report',{}).copy()
    stamps=read(OUT/'data-updates.json');market=read(OUT/'market.json')
    groups={'snapshotPricesThrough':[(row.get('date')) for row in [*market.get('stocks',{}).values(),*market.get('funds',{}).values()]],'stockHistory':[(row.get('settled') or {}).get('trade') for row in market.get('stocks',{}).values()],'etfHistory':[(row.get('settled') or {}).get('trade') for row in market.get('funds',{}).values()],'futuresHistory':[(row.get('history') or {}).get('trade') for row in market.get('futures',{}).values()]}
    coverage={}
    for key,values in groups.items():
        wanted=expected(sessions['futures' if key=='futuresHistory' else 'equities']);coverage[key]={'expected':wanted,'total':len(values),'current':sum(isinstance(v,str) and v>=wanted for v in values)}
    stamps['historyCoverage']=coverage;write(OUT/'data-updates.json',stamps)
    market['dataUpdates']=stamps;write(OUT/'market.json',market)
    if not report:
        report={'requestId':0,'autoSession':'|'.join(expected(sessions[k],delay=1800) for k in ('equities','futures'))}
    else:
        report['publishedAt']=int(datetime.now(timezone.utc).timestamp());report['coverage']=coverage
        report['state']='partial' if report.get('state')=='partial' or any(v['current']<v['total'] for v in coverage.values()) else 'completed'
    write(OUT/'history-refresh.json',report)

if __name__=='__main__':
    if sys.argv[1]=='prepare':prepare(sys.argv[2],sys.argv[3]=='true',sys.argv[4])
    elif sys.argv[1]=='finalize':finalize()

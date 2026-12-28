"""Private equity OHLCV archive and research endpoints. No order routing."""
import json, time, threading, re
from datetime import datetime, timedelta, time as clock
from zoneinfo import ZoneInfo
from urllib.error import HTTPError
from schwab_card_quotes import (ORIGIN, STOCK, TOKEN, quote_owner, quote_session, reply,
    RENEW_BEFORE_SECONDS, ERRORS, provider, number)
from schwab_market_check import AuthorizationUnavailable, authorized_grant
ET=ZoneInfo('America/New_York')
MS=1000
DAYS=86400
LIMIT=threading.BoundedSemaphore(1)
ARCHIVE_LOCK=threading.Lock()
READY=False
def ensure_store():
    global READY
    if READY:return
    with ARCHIVE_LOCK:
        if READY:return
        from broker_settings import sql
        sql("""CREATE TABLE IF NOT EXISTS rankfolio.research_history(
          owner_id text NOT NULL, symbol text NOT NULL, resolution text NOT NULL,
          refreshed_at bigint NOT NULL, bars jsonb NOT NULL,
          PRIMARY KEY(owner_id,symbol,resolution));""")
        READY=True
def get_grant(owner):
    try:_,token=authorized_grant(owner)
    except AuthorizationUnavailable:
        from order_worker import quote_grant
        _,token=quote_grant(owner)
    return provider(token)
def normalize(payload, resolution, now):
    if not isinstance(payload,dict) or not isinstance(payload.get('candles'),list):raise ValueError('Invalid price history')
    rows={}
    for bar in payload['candles']:
        if not isinstance(bar,dict):continue
        stamp=bar.get('datetime')
        vals=[bar.get(k) for k in ('open','high','low','close','volume')]
        if type(stamp) is not int or not 0<stamp<=now*1000 or not all(number(v) for v in vals):continue
        o,h,l,c,v=vals
        if not 0<l<=min(o,c)<=max(o,c)<=h or v<0:continue
        date=datetime.fromtimestamp(stamp/1000,ET).date()
        if resolution=='5m':
            start=datetime.fromtimestamp(stamp/1000,ET)
            if not clock(9,30)<=start.time()<clock(16) or stamp+300000>now*1000:continue
        else:
            if int(datetime.combine(date,clock(16),ET).timestamp())>now:continue
        rows[stamp//1000]=[stamp//1000,o,h,l,c,v]
    return list(rows[k] for k in sorted(rows))
def fetch_history(get,symbol,resolution,now):
    if resolution=='5m':
        params=dict(periodType='day',frequencyType='minute',frequency=5,startDate=(now-60*DAYS)*1000,endDate=now*1000,needExtendedHoursData='false')
    else:
        params=dict(periodType='year',period=20,frequencyType='daily',frequency=1,needExtendedHoursData='false')
    params['symbol']=symbol.replace('-','/')
    return normalize(get('/marketdata/v1/pricehistory',params),resolution,now)
def archived(owner,symbol,resolution):
    ensure_store()
    from broker_settings import sql
    raw=sql(f"""SELECT json_build_object('at',refreshed_at,'bars',bars)
       FROM rankfolio.research_history WHERE owner_id='{owner}' AND symbol='{symbol}' AND resolution='{resolution}';""")
    return json.loads(raw) if raw else None
def load(owner,symbol,resolution,get=None,force=False):
    if not re.fullmatch('[0-9a-f]{64}',owner) or not STOCK.fullmatch(symbol) or resolution not in ('5m','daily'):raise ValueError('Invalid history key')
    now=int(time.time());old=archived(owner,symbol,resolution)
    ttl=300 if resolution=='5m' else 6*3600
    if old and not force and now-old['at']<ttl:return dict(old,source='Schwab archive',stale=False)
    try:
        rows=fetch_history(get or get_grant(owner),symbol,resolution,now)
        if not rows:raise ValueError('No completed history')
        # Do not splice old split-adjustment regimes into newer data. Preserve longer previous coverage only
        # if provider overlap prices match; otherwise replace with a coherent fresh provider response.
        if old:
            existing={r[0]:r for r in old['bars']};overlap=[r for r in rows if r[0] in existing]
            if overlap and all(abs(r[4]/existing[r[0]][4]-1)<.00001 for r in overlap):
                existing.update({r[0]:r for r in rows});rows=[existing[k] for k in sorted(existing)]
        rows=rows[-(16000 if resolution=='5m' else 6000):]
        from broker_settings import sql
        encoded=json.dumps(rows,allow_nan=False,separators=(',',':'))
        sql(f"""INSERT INTO rankfolio.research_history(owner_id,symbol,resolution,refreshed_at,bars)
          VALUES ('{owner}','{symbol}','{resolution}',{now},'{encoded}'::jsonb)
          ON CONFLICT(owner_id,symbol,resolution) DO UPDATE SET refreshed_at=excluded.refreshed_at,bars=excluded.bars
          WHERE rankfolio.research_history.refreshed_at<=excluded.refreshed_at;""")
        return dict(at=now,bars=rows,source='Schwab history',stale=False)
    except (HTTPError,*ERRORS):
        if old:return dict(old,source='Schwab archive · refresh unavailable',stale=True)
        raise
def day_of(t):return datetime.fromtimestamp(t,ET).date()
def aggregate(rows,frame,now):
    """Only complete bars; conservative period closing times prevent future-bar leakage."""
    if frame=='5M':return [[r[0]+300,*r[1:]] for r in rows]
    groups={}
    for r in rows:
        day=day_of(r[0])
        if frame in ('15M','30M','1H','4H'):
            width={'15M':900,'30M':1800,'1H':3600,'4H':14400}[frame]
            start=int(datetime.combine(day,clock(9,30),ET).timestamp())
            end=int(datetime.combine(day,clock(16),ET).timestamp())
            key=min(start+((r[0]-start)//width+1)*width,end)
            if key<=now:groups.setdefault(key,[]).append(r)
        else:
            if frame=='1D':end=datetime.combine(day,clock(16),ET)
            elif frame=='1W':end=datetime.combine(day+timedelta(days=7-day.weekday()),clock(),ET)
            else:end=datetime.combine((day.replace(day=1)+timedelta(days=32)).replace(day=1),clock(),ET)
            key=int(end.timestamp())
            if key<=now:groups.setdefault(key,[]).append(r)
    output=[]
    for end,rs in sorted(groups.items()):
        if frame in ('15M','30M','1H','4H'):
            width={'15M':900,'30M':1800,'1H':3600,'4H':14400}[frame]
            start=int(datetime.combine(day_of(rs[0][0]),clock(9,30),ET).timestamp())
            expected_start=start+(rs[0][0]-start)//width*width
            if [r[0] for r in rs]!=list(range(expected_start,end,300)):continue
        output.append([end,rs[0][1],max(r[2] for r in rs),min(r[3] for r in rs),rs[-1][4],sum(r[5] for r in rs)])
    return output
def chart(owner,symbol,frame):
    res='5m' if frame in ('5M','15M','30M','1H','4H') else 'daily'
    record=load(owner,symbol,res)
    bars=aggregate(record['bars'],frame,int(time.time()))
    return {**{k:record[k] for k in ('at','source','stale')},'currency':'USD','zone':'America/New_York',
            'candles':[r[:5] for r in bars[-400:]],'coverage':{'first':bars[0][0] if bars else None,'last':bars[-1][0] if bars else None,'count':len(bars)}}
def series(owner,symbol):
    daily=load(owner,symbol,'daily');minutes=load(owner,symbol,'5m')
    rows=daily['bars'];last=day_of(rows[-1][0]);daily_points=[[r[0],r[4]] for r in rows]
    def subset(days,sample=None):
        points=[r for r in daily_points if day_of(r[0])>=last-timedelta(days=days)]
        return list({sample(day_of(r[0])):r for r in points}.values()) if sample else points
    intraday=[[r[0],r[4]] for r in minutes['bars']];latest=day_of(intraday[-1][0]);last_five=set(sorted({day_of(r[0]) for r in intraday})[-5:])
    return {'tz':'America/New_York','currency':'USD','source':'Schwab historical archive','stale':daily['stale'] or minutes['stale'],
        'trade':last.isoformat(),'prev':rows[-2][4] if len(rows)>1 else None,'close':rows[-1][4],
        'series':{'1D':[r for r in intraday if day_of(r[0])==latest], '5D':[r for r in intraday if day_of(r[0]) in last_five],'1W':subset(7),'1M':subset(30),'1Y':subset(366),'5Y':subset(1827,lambda d:d.isocalendar()[:2]),'10Y':subset(3654,lambda d:(d.year,d.month)),'20Y':subset(7306,lambda d:(d.year,d.month))}}

# Keep point-in-time observed spread samples separate from historical OHLCV. Only provider
# real-time observations made BEFORE the relevant close can be used by the exact V3 replay.
def record_spreads(owner,quotes,now):
    if not re.fullmatch('[0-9a-f]{64}',owner):return
    boundary=(now//900+1)*900
    if boundary-now>90:return
    items=[]
    for symbol,row in quotes.items():
        q=row.get('quoteAt');bid=row.get('bid');ask=row.get('ask')
        if not STOCK.fullmatch(symbol) or row.get('realtime') is not True or not all(number(v) for v in (q,bid,ask)) or not 0<bid<=ask or not 0<=now*1000-q<=120000:continue
        spread=100*(ask-bid)/((ask+bid)/2)
        items.append(f"('{owner}','{symbol}',{boundary},{now},{q//1000},{spread})")
    if not items:return
    from broker_settings import sql
    sql("""CREATE TABLE IF NOT EXISTS rankfolio.research_spread(
        owner_id text NOT NULL,symbol text NOT NULL,boundary bigint NOT NULL,
        observed bigint NOT NULL,quote_at bigint NOT NULL,spread double precision NOT NULL,
        PRIMARY KEY(owner_id,symbol,boundary));""")
    sql("""INSERT INTO rankfolio.research_spread(owner_id,symbol,boundary,observed,quote_at,spread) VALUES """+','.join(items)+
        """ ON CONFLICT(owner_id,symbol,boundary) DO UPDATE SET observed=excluded.observed,quote_at=excluded.quote_at,spread=excluded.spread
        WHERE rankfolio.research_spread.observed<=excluded.observed;""")
def spreads(owner,symbol,cutoff):
    from broker_settings import sql
    try:
        raw=sql(f"""SELECT coalesce(json_object_agg(boundary,spread),'{{}}') FROM rankfolio.research_spread
           WHERE owner_id='{owner}' AND symbol='{symbol}' AND boundary>={int(cutoff)}
           AND observed<=boundary AND quote_at<=observed AND boundary-quote_at<=120;""")
        return {int(k):v for k,v in json.loads(raw).items()}
    except ERRORS:return {}

SECTORS={'Communication Services':'XLC','Telecommunications':'XLC','Consumer Cyclical':'XLY','Consumer Discretionary':'XLY','Consumer Defensive':'XLP','Consumer Staples':'XLP','Energy':'XLE','Financial Services':'XLF','Finance':'XLF','Financials':'XLF','Healthcare':'XLV','Health Care':'XLV','Industrials':'XLI','Technology':'XLK','Information Technology':'XLK','Basic Materials':'XLB','Materials':'XLB','Real Estate':'XLRE','Utilities':'XLU'}
BENCHMARKS=frozenset(SECTORS.values())|{'SPY','QQQ'}
JOBS={}
JOB_LOCK=threading.Lock()
def request(handler):
    if handler.headers.get('Origin')!=ORIGIN:return reply(handler,403,{'error':'Origin rejected'})
    auth=handler.headers.get('Authorization','')
    if not auth.startswith('Bearer '):return reply(handler,401,{'error':'Connect Schwab'})
    token=auth[7:]
    try:
        owner=quote_owner(token,int(time.time()))
        if not owner:return reply(handler,401,{'error':'Connect Schwab'})
        length=int(handler.headers.get('Content-Length','0'))
        if not 0<length<=2048:return reply(handler,400,{'error':'Invalid research request'})
        body=json.loads(handler.rfile.read(length))
        if not isinstance(body,dict):return reply(handler,400,{'error':'Invalid request'})
        action=body.get('action'); symbol=body.get('symbol')
        if action=='migration-status':
            with JOB_LOCK:result=dict(JOBS.get((owner,'migration'),{'status':'idle'}))
        elif action=='migration-start':
            with JOB_LOCK:
                job=JOBS.get((owner,'migration'))
                if not job or job['status'] not in ('running','queued'):
                    job=JOBS[(owner,'migration')]={'status':'queued','completed':0,'total':0,'failed':0}
                    threading.Thread(target=migrate,args=(owner,job),daemon=True).start()
                result=dict(job)
        elif action=='backtest-status' and isinstance(symbol,str) and STOCK.fullmatch(symbol):
            with JOB_LOCK:result=dict(JOBS.get((owner,'backtest',symbol),{'status':'idle'}))
        elif action=='backtest-start' and isinstance(symbol,str) and STOCK.fullmatch(symbol) and body.get('sector') in BENCHMARKS and body.get('days') in (10,20,30,60):
            with JOB_LOCK:
                key=(owner,'backtest',symbol)
                if any(k[1]=='backtest' and j['status'] in ('queued','running') for k,j in JOBS.items()):
                    result=dict(JOBS.get(key,{'status':'busy'}))
                else:
                    # Limit cached results and avoid unbounded per-owner memory.
                    for k in list(JOBS):
                        if k[1]=='backtest':JOBS.pop(k)
                    job=JOBS[key]={'status':'queued','symbol':symbol}
                    threading.Thread(target=backtest_job,args=(owner,symbol,body['sector'],body['days'],job),daemon=True).start()
                    result=dict(job)
        elif action == 'technical-grade-replay-audit' and isinstance(symbol,str) and STOCK.fullmatch(symbol):
            from schwab_extended_audit import parse_reference,replay_snapshot
            try:reference,observed=parse_reference(body.get('referenceTime'),body.get('nativeGrades'),int(time.time()))
            except ValueError as exc:return reply(handler,400,{'error':str(exc)})
            if not LIMIT.acquire(blocking=False):return reply(handler,429,{'error':'Historical research busy; retry shortly'})
            try:
                _,access=authorized_grant(owner)
                result=replay_snapshot(provider(access),symbol,reference,observed)
                gaps={k:r.get("referenceGap") for k,r in result["frames"].items()}
                print(f"Schwab historical parity audit: {result['comparisonCount']}/8 reference grades compared; {result['withinOnePointCount']}/8 within one point; reference {reference}; gaps {json.dumps(gaps)}; read-only",flush=True)
            finally:LIMIT.release()
        elif action == 'technical-grade-extended-audit' and isinstance(symbol,str) and STOCK.fullmatch(symbol):
            # One explicitly requested market-data GET, never used for scoring or orders.
            if not LIMIT.acquire(blocking=False):return reply(handler,429,{'error':'Historical research busy; retry shortly'})
            try:
                from schwab_extended_audit import extended_snapshot
                _,access=authorized_grant(owner)
                result=extended_snapshot(provider(access),symbol,int(time.time()))
                count=sum(bool(r and r.get("score") is not None) for r in result["frames"].values())
                print(f"Schwab extended-history audit: {count}/5 intraday research grades; read-only",flush=True)
            finally:LIMIT.release()
        elif action == 'technical-grade-preview' and isinstance(symbol,str) and STOCK.fullmatch(symbol):
            # Authenticated read-only shadow. Existing trading and scanner paths are untouched.
            if not LIMIT.acquire(blocking=False):return reply(handler,429,{'error':'Historical research busy; retry shortly'})
            try:
                from schwab_technical_grades import snapshot
                # Let the existing connection manager handle token refresh; never refresh from the grade panel.
                _,access=authorized_grant(owner)
                result=snapshot(provider(access),symbol,int(time.time()),compare_tos=True)
                ready=sum(frame.get("status")=="ready" for frame in result["frames"].values())
                print(f"Schwab TOS comparison completed: {ready}/8 frames ready; read-only",flush=True)
                audit=result.get("intradayAudit",{})
                clock_ready=sum(1 for frame in ("1H","4H")
                    if ((audit.get(frame,{}).get("clockAligned") or {}).get("samples") or [{}])[-1].get("status")=="ready")
                print(f"Schwab TOS candle audit: {len(audit)}/5 intraday frames; {clock_ready}/2 chart-clock candidates ready; read-only",flush=True)
            finally:LIMIT.release()
        elif action in ('chart','series') and isinstance(symbol,str) and STOCK.fullmatch(symbol):
            if not LIMIT.acquire(blocking=False):return reply(handler,429,{'error':'Historical research busy; retry shortly'})
            try:
                if action=='series':result=series(owner,symbol)
                elif body.get('frame') in ('5M','15M','30M','1H','4H','1D','1W','1M'):result=chart(owner,symbol,body['frame'])
                else:return reply(handler,400,{'error':'Invalid chart timeframe'})
            finally:LIMIT.release()
        else:return reply(handler,400,{'error':'Invalid research request'})
        now=int(time.time());match=TOKEN.fullmatch(token)
        renewal=quote_session(match[1],now) if int(match[2])-now<=RENEW_BEFORE_SECONDS else None
        return reply(handler,200,result,renewed_session=renewal)
    except AuthorizationUnavailable:return reply(handler,409,{'error':'Renew Schwab authorization'})
    except (HTTPError,*ERRORS):return reply(handler,503,{'error':'Schwab research data unavailable'})

def migrate(owner,job):
    """Resumable backfill: archive rows persist; restart skips recently cached records."""
    try:
        from order_worker import read
        from urllib.request import Request
        catalog=read(Request('https://rankfolio.onrender.com/market.json'))
        symbols=sorted({s for s in set(catalog.get('stocks',{}))|set(catalog.get('funds',{}))|BENCHMARKS if STOCK.fullmatch(s)})
        # The built-in stock and ETF universe, not the unbounded external ETF search catalog.
        with JOB_LOCK:job.update(status='running',total=len(symbols)*2)
        for symbol in symbols:
            for res in ('daily','5m'):
                try:
                    with LIMIT:
                        result=load(owner,symbol,res)
                    if result['stale']:raise ValueError('stale archive')
                except AuthorizationUnavailable:
                    with JOB_LOCK:job.update(status='authorization required')
                    return
                except (HTTPError,*ERRORS):
                    with JOB_LOCK:job['failed']+=1
                with JOB_LOCK:job.update(completed=job['completed']+1,symbol=symbol)
                time.sleep(8) # low-priority provider requests; live trading keeps its separate path
        with JOB_LOCK:job['status']='complete'
    except (HTTPError,*ERRORS):
        with JOB_LOCK:job['status']='unavailable'

def backtest_job(owner,symbol,sector,days,job):
    try:
        from v3_backtest import replay
        with JOB_LOCK:job['status']='running'
        with LIMIT:
            intraday=load(owner,symbol,'5m');daily=load(owner,symbol,'daily')
            benchmarks={s:load(owner,s,'daily') for s in sorted({'SPY','QQQ',sector})}
        result=replay(intraday['bars'],daily['bars'],{s:r['bars'] for s,r in benchmarks.items()},spreads(owner,symbol,time.time()-days*DAYS),days,int(time.time()))
        result['staleArchive']=intraday['stale'] or daily['stale'] or any(r['stale'] for r in benchmarks.values())
        with JOB_LOCK:job.update(status='complete',result=result)
    except AuthorizationUnavailable:
        with JOB_LOCK:job['status']='authorization required'
    except (HTTPError,*ERRORS):
        with JOB_LOCK:job['status']='unavailable'


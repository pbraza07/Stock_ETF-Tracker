"""Sector-relative research grades. No trading or order dependencies."""
import hashlib
import json
import math
import re
import time
from threading import BoundedSemaphore, Thread
from urllib.request import Request
from schwab_card_quotes import ORIGIN, STOCK, quote_owner, reply, ERRORS

VERSION='FIG-1'
MIN_PEERS=5
MAX_INPUT_AGE=7*86400000
MIN_COVERAGE=80
LOCK=BoundedSemaphore(1)
GROUPS={
 'Profitability':(('operatingMarginTTM',8),('netProfitMarginTTM',7),('returnOnEquity',7),('returnOnAssets',7),('grossMarginTTM',6)),
 'Valuation':(('peRatio',10),('pbRatio',8),('pegRatio',7)),
 'Financial health':(('totalDebtToEquity',10),('currentRatio',10)),
 'Market risk & liquidity':(('beta',4),('marketCap',2),('avg10DaysVolume',2),('avg3MonthsVolume',2)),
 'Earnings':(('eps',5),),
 'Dividends':(('dividendYield',3),('dividendAmount',2))
}
LOWER={'peRatio','pbRatio','pegRatio','totalDebtToEquity','beta','dividendAmount'}
CORE={'netProfitMarginTTM','returnOnEquity','currentRatio','totalDebtToEquity','eps','peRatio'}

def number(v):
    return type(v) in (int,float) and math.isfinite(v)

def unsupported(sector):
    return not sector or sector.lower() in ('unknown','unclassified') or bool(re.search(r'financ|real estate|reit',sector,re.I))

def label(score):
    if score is None:return 'Insufficient data'
    return next(name for threshold,name in ((90,'A+'),(80,'A'),(70,'B'),(60,'C'),(45,'D'),(0,'F')) if score>=threshold)

def percentile(value,peers,lower=False):
    if len(peers)<MIN_PEERS:return None
    below=sum(v<value for v in peers);equal=sum(v==value for v in peers)
    rank=100*(below+.5*equal)/len(peers)
    return 100-rank if lower else rank

def inputs(stock,record,now):
    values={};raw=record.get('fields') or {};times=record.get('fieldTimes') or {}
    for key,value in raw.items():
        stamp=times.get(key)
        if number(value) and number(stamp) and 0<=now-stamp<=MAX_INPUT_AGE:values[key]=value
    if 'totalDebtToEquity' not in values and 'debtToEquity' in values:values['totalDebtToEquity']=values['debtToEquity']
    if 'netProfitMarginTTM' not in values and 'netProfitMargin' in values:values['netProfitMarginTTM']=values['netProfitMargin']
    eps=values.get('eps');price=stock.get('price')
    out={}
    for key in ('operatingMarginTTM','netProfitMarginTTM','returnOnEquity','returnOnAssets','grossMarginTTM'):
        if key in values:out[key]=values[key]
    for key in ('peRatio','pbRatio','pegRatio','marketCap'):
        if values.get(key,0)>0:out[key]=values[key]
    for key in ('totalDebtToEquity','currentRatio'):
        if key in values and values[key]>=0:out[key]=values[key]
    if 'beta' in values:out['beta']=abs(values['beta'])
    if number(price) and price>0:
        for key in ('avg10DaysVolume','avg3MonthsVolume'):
            if values.get(key,0)>0:out[key]=values[key]*price
    if eps is not None:out['eps']=100 if eps>0 else 0
    # Negative earnings make P/E meaningless; explicitly penalize the earnings
    # evidence rather than inventing a price/earnings ratio.
    if eps is not None and eps<=0:out['peRatio']=-1
    div=stock.get('dividend') or {}
    yield_pct=values.get('dividendYield')
    nonpayer=yield_pct==0 and div.get('status')=='none'
    if not nonpayer and yield_pct is not None and yield_pct>=0:
        out['dividendYield']=yield_pct
    # DividendAmount is evaluated with a separately published trailing annual
    # cash figure, not by treating a single payment as annualized.
    annual=div.get('trailingCash')
    if not nonpayer and 'dividendAmount' in values and number(annual) and annual>=0 and eps is not None and eps>0:
        out['dividendAmount']=annual/eps
    warnings=[]
    if eps is not None and eps<=0:warnings.append('Non-positive earnings; P/E not meaningful.')
    if 'totalDebtToEquity' in values and values['totalDebtToEquity']<0:warnings.append('Negative debt/equity ratio; equity base needs review.')
    if 'pbRatio' in values and values['pbRatio']<=0:warnings.append('Non-positive price/book; book equity needs review.')
    if out.get('dividendAmount',0)>1:warnings.append('Trailing dividend exceeds reported earnings per share.')
    return out,nonpayer,warnings

def calculate(stocks,records,now):
    prepared={s:inputs(stock,records.get(s,{}),now) for s,stock in stocks.items()}
    peers={}
    for s,stock in stocks.items():
        sector=stock.get('sector') or ''
        if unsupported(sector):continue
        for key,v in prepared[s][0].items():
            if key=='peRatio' and v<0:continue
            peers.setdefault((sector,key),[]).append(v)
    result={}
    for s,stock in stocks.items():
        sector=stock.get('sector') or '';record=records.get(s,{})
        if unsupported(sector):
            result[s]={'symbol':s,'sector':sector,'score':None,'provisional':None,'grade':'Sector model unavailable',
                       'coverage':0,'groups':[],'checks':[],'warnings':['Banking, REIT and unclassified companies require specialized verified metrics.'],'asOf':record.get('checkedAt'),'peerCount':0}
            continue
        values,nonpayer,warnings=prepared[s];groups=[];checks=[];total=earned=available=0;core=set()
        sector_count=sum(x.get('sector')==sector for x in stocks.values())
        for group,metrics in GROUPS.items():
            weight=points=covered=0
            for key,w in metrics:
                if group=='Dividends' and nonpayer:
                    checks.append(dict(key=key,weight=w,score=None,state='Not applicable',peerCount=0));continue
                weight+=w;total+=w
                value=values.get(key);comparison=peers.get((sector,key),[])
                score=None
                if value is not None:
                    if key=='eps':score=value
                    elif key=='peRatio' and value<0:score=0
                    elif key=='dividendAmount' and value>1:score=0
                    elif key=='dividendYield' and values.get('dividendAmount',0)>1:score=0
                    else:score=percentile(value,comparison,key in LOWER)
                if score is not None:
                    covered+=w;available+=w;points+=w*score/100;earned+=w*score/100
                    if key in CORE:core.add(key)
                state='Scored' if score is not None else ('Insufficient peers' if value is not None else 'Unavailable or stale')
                checks.append(dict(key=key,weight=w,score=round(score,1) if score is not None else None,state=state,peerCount=len(comparison)))
            groups.append(dict(name=group,weight=weight,coverage=round(100*covered/weight) if weight else None,
                               score=round(100*points/covered) if covered else None))
        coverage=100*available/total if total else 0
        provisional=round(100*earned/available) if available else None
        definitive=coverage>=MIN_COVERAGE and core==CORE
        score=provisional if definitive else None
        if not definitive and available:warnings.append('Definitive grade requires at least 80% weighted coverage and all core checks.')
        if nonpayer:warnings.append('Dividend criteria are not applicable; other weights are normalized.')
        result[s]=dict(symbol=s,sector=sector,score=score,provisional=provisional,grade=label(score),
            coverage=round(coverage),groups=groups,checks=checks,warnings=warnings,asOf=record.get('checkedAt'),peerCount=sector_count)
    return result

def read_book(owner):
    from broker_settings import sql
    from schwab_quote_cache import checked_owner
    owner=checked_owner(owner)
    raw=sql(f"SELECT coalesce((SELECT payload FROM rankfolio.fundamental_grade_book WHERE owner_id='{owner}'),'{{}}'::jsonb);")
    return json.loads(raw or '{}')

def save_book(owner,book,marks):
    from broker_settings import sql
    from schwab_quote_cache import checked_owner
    owner=checked_owner(owner);stamp=book['updatedAt'];bucket=stamp//1800000
    encoded=json.dumps(book,allow_nan=False,separators=(',',':')).encode().hex()
    history=[dict(symbol=s,score=r['score'],coverage=r['coverage'],price=marks.get(s,{}).get('price'),priceAt=marks.get(s,{}).get('at')) for s,r in book['grades'].items() if r['score'] is not None]
    rows=json.dumps(history,allow_nan=False,separators=(',',':')).encode().hex()
    # Grade observations and reference prices are recorded together, never used
    # to infer actual trades. One observation per half-hour avoids spam.
    sql(f"""BEGIN;
        INSERT INTO rankfolio.fundamental_grade_book(owner_id,updated_ms,payload)
        VALUES('{owner}',{stamp},convert_from(decode('{encoded}','hex'),'UTF8')::jsonb)
        ON CONFLICT(owner_id) DO UPDATE SET updated_ms=excluded.updated_ms,payload=excluded.payload
        WHERE excluded.updated_ms>=fundamental_grade_book.updated_ms;
        INSERT INTO rankfolio.fundamental_grade_history(owner_id,symbol,bucket,observed_ms,score,coverage,reference_price,price_ms)
        SELECT '{owner}',j->>'symbol',{bucket},{stamp},(j->>'score')::int,(j->>'coverage')::int,
          (j->>'price')::numeric,(j->>'priceAt')::bigint
        FROM jsonb_array_elements(convert_from(decode('{rows}','hex'),'UTF8')::jsonb) j
        ON CONFLICT(owner_id,symbol,bucket) DO NOTHING;
        COMMIT;""")

def bind_alert_device(owner,device,enabled):
    from broker_settings import sql
    from schwab_quote_cache import checked_owner
    from push_registry import db
    owner=checked_owner(owner)
    if not isinstance(device,dict) or not isinstance(enabled,bool):raise ValueError('Invalid notification registration')
    endpoint,auth=device.get('endpoint'),device.get('auth')
    if not isinstance(endpoint,str) or not isinstance(auth,str) or len(endpoint)>3000 or len(auth)>100:raise ValueError('Invalid notification registration')
    ident=hashlib.sha256((endpoint+auth).encode()).hexdigest()
    with db() as con:
        registered=con.execute('select enabled from devices where id=?',(ident,)).fetchone()
    if not registered or (enabled and not registered[0]):return {'bound':False}
    stamp=int(time.time()*1000)
    sql(f"""INSERT INTO rankfolio.fundamental_grade_alert_device(owner_id,device_id,enabled,bound_ms)
      VALUES('{owner}','{ident}',{str(enabled).lower()},{stamp})
      ON CONFLICT(device_id) DO UPDATE SET owner_id=excluded.owner_id,enabled=excluded.enabled,
      bound_ms=CASE WHEN fundamental_grade_alert_device.owner_id=excluded.owner_id AND fundamental_grade_alert_device.enabled=excluded.enabled
      THEN fundamental_grade_alert_device.bound_ms ELSE excluded.bound_ms END;""")
    return {'bound':enabled}

ALERT_LOCK=BoundedSemaphore(1)
def try_grade_alerts(owner,book):
    if not ALERT_LOCK.acquire(blocking=False):return
    try:
        from broker_settings import sql
        from schwab_quote_cache import checked_owner
        from push_registry import db,deliver
        owner=checked_owner(owner)
        bindings=json.loads(sql(f"""SELECT coalesce(json_agg(x),'[]'::json) FROM
          (SELECT device_id,bound_ms FROM rankfolio.fundamental_grade_alert_device
          WHERE owner_id='{owner}' AND enabled) x;""") or '[]')
        now=int(time.time()*1000)
        for binding in bindings:
            ident=binding['device_id']
            with db() as con:
                row=con.execute('select value,enabled from devices where id=?',(ident,)).fetchone()
            if not row or not row[1]:continue
            batches={}
            for c in book.get('changes',[]):
                if c['at']>=binding['bound_ms'] and 0<=now-c['at']<=86400000:
                    batches.setdefault(c['at'],[]).append(c)
            for at,changes in batches.items():
                body=' · '.join(f"{c['symbol']} {c['fromScore']} → {c['toScore']}" for c in changes[:4])
                if len(changes)>4:body+=f' · +{len(changes)-4} more'
                deliver(ident,json.loads(row[0]),dict(id=f'fundamental-grade/{VERSION}/{at}',symbol=changes[0]['symbol'],title='RankFolio · Fundamental grade changes',body=body))
    except Exception as error:
        print('RankFolio FIG alert retry:',type(error).__name__,flush=True)
    finally:ALERT_LOCK.release()

def rebuild(owner,catalog):
    from schwab_fundamentals import read_cache
    from schwab_quote_cache import read_cache as read_quotes
    if not LOCK.acquire(blocking=False):return read_book(owner)
    try:
        stocks=catalog['stocks'];now=int(time.time()*1000)
        records=read_cache(owner,list(stocks))
        grades=calculate(stocks,records,now)
        old=read_book(owner);prior=old.get('grades',{});changes=[]
        for s,g in grades.items():
            before=prior.get(s,{}).get('score');after=g['score']
            if number(before) and number(after) and abs(after-before)>=10:
                changes.append(dict(symbol=s,fromScore=before,toScore=after,at=now,delta=after-before))
        # Preserve a rolling change log for device-local notifications/history.
        changes=(changes+old.get('changes',[]))[:200]
        marks={}
        for i in range(0,len(stocks),50):
            for s,q in read_quotes(owner,list(stocks)[i:i+50]).items():
                price,at=q.get('price'),q.get('at')
                if number(price) and price>0 and type(at) is int and 0<=now-at<=86400000:
                    marks[s]={'price':price,'at':at}
        book=dict(version=VERSION,updatedAt=now,grades=grades,changes=changes)
        save_book(owner,book,marks)
        print(f'RankFolio FIG graded {sum(r["score"] is not None for r in grades.values())}/{len(grades)} definitive stocks',flush=True)
        Thread(target=try_grade_alerts,args=(owner,book),daemon=True).start()
        return book
    finally:LOCK.release()

def history(owner,symbol):
    from broker_settings import sql
    from schwab_quote_cache import checked_owner
    owner=checked_owner(owner)
    if not STOCK.fullmatch(symbol):raise ValueError('Invalid symbol')
    return json.loads(sql(f"""SELECT coalesce(json_agg(x ORDER BY x.observed_ms),'[]'::json)
      FROM (SELECT observed_ms,score,coverage,reference_price,price_ms FROM rankfolio.fundamental_grade_history
      WHERE owner_id='{owner}' AND symbol='{symbol}' ORDER BY observed_ms DESC LIMIT 500) x;"""))

def forward_study(owner):
    from broker_settings import sql
    from schwab_quote_cache import checked_owner
    owner=checked_owner(owner)
    # One initial daily observation per ticker; subsequent marks at or after
    # 30 days (up to 7 additional days) give observed price-only changes.
    raw=sql(f"""WITH initial AS (
      SELECT DISTINCT ON (symbol,observed_ms/86400000) symbol,observed_ms,score,reference_price,price_ms
      FROM rankfolio.fundamental_grade_history WHERE owner_id='{owner}' AND reference_price>0 AND price_ms>0
      ORDER BY symbol,observed_ms/86400000,observed_ms
    ), outcomes AS (
      SELECT i.*,later.reference_price AS exit_price,later.price_ms AS exit_ms, dd.drawdown
      FROM initial i JOIN LATERAL (
        SELECT h.reference_price,h.price_ms FROM rankfolio.fundamental_grade_history h
        WHERE h.owner_id='{owner}' AND h.symbol=i.symbol AND h.reference_price>0
        AND h.price_ms>=i.observed_ms+2592000000 AND h.price_ms<=i.observed_ms+3196800000
        ORDER BY h.price_ms LIMIT 1
      ) later ON true LEFT JOIN LATERAL (
        SELECT min(100*(price/peak-1)) AS drawdown FROM (
          SELECT h.reference_price AS price,
            greatest(i.reference_price,max(h.reference_price) OVER (ORDER BY h.price_ms,h.observed_ms)) AS peak
          FROM rankfolio.fundamental_grade_history h WHERE h.owner_id='{owner}' AND h.symbol=i.symbol
          AND h.reference_price>0 AND h.price_ms>i.observed_ms AND h.price_ms<=later.price_ms
        ) marks
      ) dd ON true
    ) SELECT coalesce(json_agg(x),'[]'::json) FROM (
      SELECT CASE WHEN score>=90 THEN 'A+' WHEN score>=80 THEN 'A' WHEN score>=70 THEN 'B' WHEN score>=60 THEN 'C' WHEN score>=45 THEN 'D' ELSE 'F' END grade,
       count(*) samples,round(avg(100*(exit_price/reference_price-1)),2) average_return,
       round(avg(drawdown),2) average_sampled_drawdown
      FROM outcomes GROUP BY 1) x;""")
    return json.loads(raw or '[]')

def request(handler):
    if handler.headers.get('Origin')!=ORIGIN:return reply(handler,403,{'error':'Quote origin rejected'})
    token=handler.headers.get('Authorization','')
    if not token.startswith('Bearer '):return reply(handler,401,{'error':'Connect Schwab'})
    try:
        owner=quote_owner(token[7:],int(time.time()))
        if not owner:return reply(handler,401,{'error':'Connect Schwab'})
        length=int(handler.headers.get('Content-Length','0'))
        if not 0<length<=4096:return reply(handler,400,{'error':'Invalid grade request'})
        req=json.loads(handler.rfile.read(length))
        if not isinstance(req,dict):return reply(handler,400,{'error':'Invalid grade request'})
        action=req.get('action','snapshot')
        if action=='bind':
            try:return reply(handler,200,bind_alert_device(owner,req.get('device'),req.get('enabled')))
            except ValueError:return reply(handler,400,{'error':'Invalid notification registration'})
        if action=='history':
            symbol=req.get('symbol')
            if not isinstance(symbol,str) or not STOCK.fullmatch(symbol):return reply(handler,400,{'error':'Invalid symbol'})
            return reply(handler,200,{'history':history(owner,symbol)})
        if action=='study':return reply(handler,200,{'groups':forward_study(owner)})
        if action not in ('snapshot','refresh'):return reply(handler,400,{'error':'Invalid grade request'})
        book=read_book(owner)
        if action=='refresh' and (not book or int(time.time()*1000)-book.get('updatedAt',0)>=30000) or not book:
            from order_worker import read
            book=rebuild(owner,read(Request('https://rankfolio.onrender.com/market.json')))
        if action=='snapshot' and req.get('since')==book.get('updatedAt'):
            return reply(handler,200,{'unchanged':True,'updatedAt':book.get('updatedAt')})
        return reply(handler,200,book)
    except ERRORS:return reply(handler,503,{'error':'Fundamental grades unavailable'})

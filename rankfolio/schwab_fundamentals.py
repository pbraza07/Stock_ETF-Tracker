"""Read-only instrument fundamentals, independently cached from fast market quotes."""
import json
import math
import time
from threading import BoundedSemaphore
from urllib.error import HTTPError
from urllib.request import Request

from schwab_card_quotes import (ORIGIN, STOCK, TOKEN, RENEW_BEFORE_SECONDS,
    quote_owner, quote_session, authorized_grant, AuthorizationUnavailable,
    provider, reply, ERRORS, FUNDAMENTAL_FIELDS)

BATCH=25
INTERVAL_MS=6*60*60*1000
LIMIT=BoundedSemaphore(1)
ALIASES={'eps':('epsTTM','eps'),
         'avg10DaysVolume':('avg10DaysVolume','vol10DayAvg'),
         'avg3MonthsVolume':('avg3MonthVolume','avg3MonthsVolume','vol3MonthAvg')}

def numeric(value):
    return type(value) in (int,float) and math.isfinite(value)

def normalize(f):
    if not isinstance(f,dict):return {}
    result={}
    for key in FUNDAMENTAL_FIELDS:
        for name in ALIASES.get(key,(key,)):
            value=f.get(name)
            if numeric(value):
                result[key]=value
                break
    return result

def instrument_fundamentals(get,symbols):
    aliases={s.replace('-','/'):s for s in symbols}
    payload=get('/marketdata/v1/instruments',{'symbol':','.join(aliases),'projection':'fundamental'})
    if not isinstance(payload,dict):raise ValueError('Instrument response invalid')
    instruments=payload.get('instruments')
    if not isinstance(instruments,list):raise ValueError('Instrument response invalid')
    result={}
    for item in instruments:
        if not isinstance(item,dict):continue
        key=item.get('symbol')
        if not isinstance(key,str) or key not in aliases:continue
        f=normalize(item.get('fundamental'))
        if f:result[aliases[key]]=f
    return result

def read_cache(owner,symbols):
    from broker_settings import sql
    from schwab_quote_cache import checked_owner
    owner=checked_owner(owner)
    symbols=sorted({s for s in symbols if STOCK.fullmatch(s)})
    if not symbols:return {}
    wanted=','.join("'"+s+"'" for s in symbols)
    return json.loads(sql(f"""SELECT coalesce(json_object_agg(symbol,jsonb_build_object('fields',fields,
       'fieldTimes',field_times,'checkedAt',checked_ms)), '{{}}'::json)
       FROM rankfolio.schwab_fundamental_cache WHERE owner_id='{owner}' AND symbol IN ({wanted});"""))

def write_cache(owner,values,stamp):
    from broker_settings import sql
    from schwab_quote_cache import checked_owner
    owner=checked_owner(owner)
    if type(stamp) is not int or stamp<=0:raise ValueError('Invalid timestamp')
    entries=[dict(symbol=s,fields=f,fieldTimes={k:stamp for k in f})
             for s,f in values.items() if STOCK.fullmatch(s) and f and all(numeric(v) for v in f.values())]
    if not entries:return
    encoded=json.dumps(entries,allow_nan=False,separators=(',',':')).encode().hex()
    sql(f"""INSERT INTO rankfolio.schwab_fundamental_cache(owner_id,symbol,fields,field_times,checked_ms)
        SELECT '{owner}',j->>'symbol',j->'fields',j->'fieldTimes',{stamp}
        FROM jsonb_array_elements(convert_from(decode('{encoded}','hex'),'UTF8')::jsonb) j
        ON CONFLICT(owner_id,symbol) DO UPDATE SET
        fields=schwab_fundamental_cache.fields || excluded.fields,
        field_times=schwab_fundamental_cache.field_times || excluded.field_times,
        checked_ms=excluded.checked_ms
        WHERE excluded.checked_ms>=schwab_fundamental_cache.checked_ms;""")

def refresh_batch(owner,symbols,get):
    fields=instrument_fundamentals(get,symbols)
    stamp=int(time.time()*1000)
    write_cache(owner,fields,stamp)
    records=read_cache(owner,symbols)
    return dict(records=records,received=list(fields),checkedAt=stamp)

def request(handler):
    if handler.headers.get('Origin')!=ORIGIN:return reply(handler,403,{'error':'Quote origin rejected'})
    token=handler.headers.get('Authorization','')
    if not token.startswith('Bearer '):return reply(handler,401,{'error':'Connect Schwab'})
    token=token[7:]
    try:
        owner=quote_owner(token,int(time.time()))
        if not owner:return reply(handler,401,{'error':'Connect Schwab'})
        length=int(handler.headers.get('Content-Length','0'))
        if not 0<length<=2048:return reply(handler,400,{'error':'Invalid fundamentals request'})
        symbols=json.loads(handler.rfile.read(length))
        if not isinstance(symbols,list) or not 1<=len(symbols)<=BATCH or any(not isinstance(s,str) or not STOCK.fullmatch(s) for s in symbols):
            return reply(handler,400,{'error':'Invalid stock symbols'})
        if not LIMIT.acquire(blocking=False):return reply(handler,429,{'error':'Fundamentals refresh busy; retry shortly'})
        try:
            try:_,access_token=authorized_grant(owner)
            except AuthorizationUnavailable:
                from order_worker import quote_grant
                _,access_token=quote_grant(owner)
            result=refresh_batch(owner,sorted(set(symbols)),provider(access_token))
        finally:LIMIT.release()
        match=TOKEN.fullmatch(token);now=int(time.time())
        renewal=quote_session(match[1],now) if int(match[2])-now<=RENEW_BEFORE_SECONDS else None
        return reply(handler,200,result,renewed_session=renewal)
    except AuthorizationUnavailable:return reply(handler,409,{'error':'Renew Schwab authorization'})
    except HTTPError as error:
        status=error.code;error.close()
        return reply(handler,503,{'error':'Schwab fundamentals returned HTTP '+str(status)})
    except ERRORS:return reply(handler,503,{'error':'Schwab fundamentals unavailable'})

def run():
    from order_worker import read,rows,quote_grant
    print('Schwab instrument fundamentals refresh started',flush=True)
    while True:
        try:
            catalog=read(Request('https://rankfolio.onrender.com/market.json'))
            symbols=sorted(s for s in catalog['stocks'] if isinstance(s,str) and STOCK.fullmatch(s))
            owners=rows("""SELECT owner_id FROM rankfolio.broker_connection b
              WHERE NOT reconnect_required AND EXISTS (SELECT 1 FROM rankfolio.remembered_device d
              WHERE d.owner_id=b.owner_id AND d.expires_at>now())""")
            for record in owners:
                owner=record['owner_id']
                previous=read_cache(owner,symbols)
                now=int(time.time()*1000)
                due=[s for s in symbols if now-previous.get(s,{}).get('checkedAt',0)>=INTERVAL_MS]
                if not due:
                    from fundamental_intelligence import read_book,rebuild,try_grade_alerts
                    book=read_book(owner)
                    if not book or now-book.get('updatedAt',0)>=INTERVAL_MS:rebuild(owner,catalog)
                    else:try_grade_alerts(owner,book)
                    continue
                _,token=quote_grant(owner)
                get=provider(token)
                received=0
                for i in range(0,len(due),BATCH):
                    if not LIMIT.acquire(blocking=False):break
                    try:received+=len(refresh_batch(owner,due[i:i+BATCH],get)['received'])
                    finally:LIMIT.release()
                    time.sleep(.5)
                print(f'Schwab instrument fundamentals validated {received}/{len(due)} stocks',flush=True)
                from fundamental_intelligence import rebuild
                book=rebuild(owner,catalog)
                if book:
                    print(f'RankFolio FIG graded {sum(r["score"] is not None for r in book["grades"].values())}/{len(book["grades"])} definitive stocks',flush=True)
        except Exception as error:
            print('Schwab instrument fundamentals retry:',type(error).__name__,flush=True)
        time.sleep(900)

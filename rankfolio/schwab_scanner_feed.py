"""Read-only, machine-authenticated Schwab history feed for scanner validation.
No routing methods, refresh-token exchange, account data response or database writes.
"""
import json
import re
import time
import hashlib
from threading import Lock, BoundedSemaphore
from urllib.error import HTTPError
from schwab_technical_grades import normalize, day_of, sessions_for_day
from schwab_card_quotes import STOCK, provider
from schwab_market_check import authorized_grant, AuthorizationUnavailable

AUTH_LOCK = Lock()
AUTH_CACHE = {}
LIMIT = BoundedSemaphore(6)
PACING = Lock()
NEXT_GET = 0.0
COOLDOWN = 0.0

def verify(handler):
    from push_registry import crypto
    value=handler.headers.get('Authorization','')
    if not value.startswith('Bearer ') or len(value)>16000:
        return False
    token=value[7:]
    fingerprint=hashlib.sha256(token.encode()).digest()
    now=time.monotonic()
    with AUTH_LOCK:
        for key in list(AUTH_CACHE):
            if AUTH_CACHE[key]<=now:del AUTH_CACHE[key]
        if fingerprint in AUTH_CACHE:return True
        try:crypto('worker',{'token':token})
        except Exception:return False
        # Cache only verification, never raw JWT or Schwab credentials.
        try:
            from base64 import urlsafe_b64decode
            raw=token.split('.')[1];claims=json.loads(urlsafe_b64decode(raw+'='*(-len(raw)%4)))
            ttl=min(45,claims['exp']-time.time())
            if ttl<=0:return False
        except (ValueError,KeyError,TypeError,IndexError):return False
        if len(AUTH_CACHE)>=32:AUTH_CACHE.clear()
        AUTH_CACHE[fingerprint]=now+ttl
        return True

def owner_id():
    from broker_settings import sql
    # Fail closed if the workspace ever contains multiple brokerage grants;
    # do not choose an arbitrary account or send an owner identifier to GitHub.
    raw=sql("""SELECT coalesce(json_agg(owner_id),'[]') FROM rankfolio.broker_connection
        WHERE NOT reconnect_required;""")
    owners=json.loads(raw)
    if len(owners)!=1 or not re.fullmatch('[0-9a-f]{64}',owners[0]):
        raise AuthorizationUnavailable('Unambiguous scanner authorization required')
    return owners[0]

def get_history(get,params):
    global NEXT_GET, COOLDOWN
    with PACING:
        now=time.monotonic()
        if now<COOLDOWN:raise ValueError('Historical provider cooling down')
        time.sleep(max(0,NEXT_GET-now))
        NEXT_GET=time.monotonic()+1.5  # At most 40 scanner price-history requests/minute.
        try:return get('/marketdata/v1/pricehistory',params)
        except HTTPError as exc:
            if exc.code==429:COOLDOWN=time.monotonic()+120
            raise

def clean(payload,now):
    valid=normalize(payload,now)
    out={}
    for bar in payload['candles']:
        stamp=bar.get('datetime',0)
        if type(stamp) is int and stamp//1000 in valid:
            h,l,c,v=valid[stamp//1000]
            o=bar.get('open')
            if isinstance(o,(int,float)) and l<=o<=h:
                out[stamp//1000]=[stamp//1000,o,h,l,c,v]
    return [out[k] for k in sorted(out)]

def archived_daily(owner,symbol,now):
    from broker_settings import sql
    # Existing private archive; no DDL, updates or writes from scanner.
    raw=sql(f"""SELECT bars::text FROM rankfolio.research_history
       WHERE owner_id='{owner}' AND symbol='{symbol}' AND resolution='daily';""")
    if not raw:return None
    rows=json.loads(raw)
    if not rows:return None
    sessions=sessions_for_day(day_of(now))
    expected=max((d for d,(start,end) in sessions.items() if end<=now),default=None)
    if day_of(rows[-1][0])!=expected:return None
    return rows

def bundle(owner,symbol,kind,now):
    if kind=='wide':
        _,access=authorized_grant(owner)
        wide=clean(get_history(provider(access),dict(symbol=symbol.replace('-','/'),periodType='day',
             frequencyType='minute',frequency=30,startDate=(now-270*86400)*1000,endDate=now*1000,
             needExtendedHoursData='false')),now)
        return dict(provider='Schwab',symbol=symbol,asOf=now,wide=wide)
    daily=archived_daily(owner,symbol,now)
    if daily is None or kind in ('full','extended-full'):
        # Full validation uses exactly the requests proven by the Schwab preview.
        # Production should reuse validated daily archive or incremental cache.
        _,access=authorized_grant(owner)
        get=provider(access)
    alias=symbol.replace('-','/')
    if daily is None:
        daily=clean(get_history(get,dict(symbol=alias,periodType='year',period=20,
            frequencyType='daily',frequency=1,needExtendedHoursData='false')),now)
    data=dict(provider='Schwab',symbol=symbol,asOf=now,daily=daily)
    if kind in ('full','extended-full'):
        data['sourceMode']='extended-5m' if kind=='extended-full' else 'regular-5m'
        data['minute']=clean(get_history(get,dict(symbol=alias,periodType='day',frequencyType='minute',
             frequency=5,startDate=(now-240*86400)*1000,endDate=now*1000,needExtendedHoursData='true' if kind=='extended-full' else 'false')),now)
    return data

def request(handler):
    if not verify(handler):return handler.send_json(403,{'error':'Scanner identity rejected'})
    try:
        n=int(handler.headers.get('Content-Length','0'))
        if not 0<n<=1024:return handler.send_json(400,{'error':'Invalid request'})
        body=json.loads(handler.rfile.read(n))
        symbol=body.get('symbol');kind=body.get('kind')
        if not isinstance(symbol,str) or not STOCK.fullmatch(symbol) or kind not in ('full','daily','wide','extended-full'):
            return handler.send_json(400,{'error':'Invalid input request'})
    except (ValueError,TypeError,AttributeError):
        return handler.send_json(400,{'error':'Invalid request'})
    if not LIMIT.acquire(blocking=False):return handler.send_json(503,{'error':'Scanner feed busy'})
    try:
        start=int(time.time())
        return handler.send_json(200,bundle(owner_id(),symbol,kind,start))
    except AuthorizationUnavailable:return handler.send_json(409,{'error':'Schwab authorization unavailable'})
    except HTTPError as exc:
        return handler.send_json(429 if exc.code==429 else 503,{'error':'Schwab input unavailable'})
    except Exception:return handler.send_json(503,{'error':'Schwab input unavailable'})
    finally:LIMIT.release()

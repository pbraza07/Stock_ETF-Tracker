"""Private, bounded read-only option-chain research; no order endpoints."""
import json
import math
import time
from datetime import datetime, timedelta
from threading import Lock, BoundedSemaphore
from urllib.error import HTTPError
from collections import OrderedDict

from schwab_card_quotes import (ORIGIN, TOKEN, STOCK, ERRORS, RENEW_BEFORE_SECONDS,
    quote_owner, quote_session, authorized_grant, AuthorizationUnavailable,
    provider, reply, number)

HORIZONS = (7, 14, 30, 45, 60)
CACHE = OrderedDict()
LOCK = Lock()
LIMIT = BoundedSemaphore(2)
TTL = 45
MAX_CACHE = 64
LAST = OrderedDict()

def safe_num(value, lo=None, hi=None):
    return value if number(value) and (lo is None or value >= lo) and (hi is None or value <= hi) else None

def timestamp(value, now):
    return value if type(value) is int and 0 < value <= now+5000 else None

def contracts(payload, symbol, horizon, now):
    """Normalize provider data, only standard 100-share non-index contracts."""
    if not isinstance(payload, dict) or payload.get('status')!='SUCCESS':
        raise ValueError('Option chain unavailable')
    if payload.get('isIndex') is True:
        raise ValueError('Index options are not supported')
    u = payload.get('underlying') or {}
    spot = safe_num(u.get('last'), .000001) or safe_num(payload.get('underlyingPrice'), .000001)
    underlying_at = timestamp(u.get('quoteTime'), now) or timestamp(u.get('quoteTimeInLong'), now)
    delay = payload.get('isDelayed')
    rows = []
    seen = set()
    for kind,key in (('CALL','callExpDateMap'),('PUT','putExpDateMap')):
        for expiration, strikes in (payload.get(key) or {}).items():
            try:
                expiry, _ = expiration.split(':',1)
                datetime.strptime(expiry, '%Y-%m-%d')
            except (ValueError, AttributeError):
                continue
            if not isinstance(strikes,dict):
                continue
            for _, items in strikes.items():
                if not isinstance(items,list): continue
                for item in items:
                    if not isinstance(item,dict):continue
                    strike = safe_num(item.get('strikePrice'), .000001)
                    dte = safe_num(item.get('daysToExpiration'), 1, horizon)
                    bid = safe_num(item.get('bid'), 0)
                    ask = safe_num(item.get('ask'), 0)
                    contract = item.get('symbol')
                    if (item.get('putCall') != kind or item.get('nonStandard') is not False or
                        item.get('mini') is True or item.get('multiplier') != 100 or
                        item.get('settlementType') in ('C','CASH') or
                        strike is None or dte is None or int(dte)!=dte or
                        not isinstance(contract,str) or not 1<=len(contract)<=40 or contract in seen):
                        continue
                    if bid is not None and ask is not None and ask < bid:bid=ask=None
                    seen.add(contract)
                    rows.append(dict(kind=kind, symbol=contract, expiry=expiry, dte=int(dte),
                        strike=strike, bid=bid, ask=ask, mark=safe_num(item.get('mark'),0),
                        last=safe_num(item.get('last'),0), bidSize=safe_num(item.get('bidSize'),0),
                        askSize=safe_num(item.get('askSize'),0), volume=safe_num(item.get('totalVolume'),0),
                        openInterest=safe_num(item.get('openInterest'),0), iv=safe_num(item.get('volatility'),.000001,1000),
                        delta=safe_num(item.get('delta'),-1,1), gamma=safe_num(item.get('gamma'),0),
                        theta=safe_num(item.get('theta')), vega=safe_num(item.get('vega'),0),
                        rho=safe_num(item.get('rho')), intrinsic=safe_num(item.get('intrinsicValue'),0),
                        extrinsic=safe_num(item.get('timeValue'),0), theoretical=safe_num(item.get('theoreticalOptionValue'),0),
                        at=timestamp(item.get('quoteTimeInLong'),now) or timestamp(item.get('quoteTime'),now),
                        multiplier=100))
    rows.sort(key=lambda x:(x['dte'],abs(x['strike']-spot) if spot else x['strike'],x['kind']))
    # Both sides retained, limit server response size for free instance.
    rows = [row for kind in ('CALL','PUT') for row in [r for r in rows if r['kind']==kind][:240]]
    return dict(symbol=symbol, retrievedAt=now, underlying=spot, underlyingAt=underlying_at,
                realtime=(not delay) if type(delay) is bool else None,
                interestRate=safe_num(payload.get('interestRate'),-10,30),
                horizon=horizon, contracts=rows)

def get_chain(get, symbol, horizon):
    # Date range is calendar days in US Eastern exchange timezone.
    from zoneinfo import ZoneInfo
    today = datetime.now(ZoneInfo('America/New_York')).date()
    payload=get('/marketdata/v1/chains', {
        'symbol':symbol.replace('-','/'), 'contractType':'ALL','strikeCount':12,
        'includeUnderlyingQuote':'true','strategy':'SINGLE',
        'range':'OTM','fromDate':today.isoformat(),'toDate':(today+timedelta(days=horizon)).isoformat()})
    return contracts(payload, symbol, horizon, int(time.time()*1000))

def request_options(handler):
    if handler.headers.get('Origin')!=ORIGIN:
        return reply(handler,403,{'error':'Quote origin rejected'})
    token=handler.headers.get('Authorization','')
    if not token.startswith('Bearer '):
        return reply(handler,401,{'error':'Connect Schwab prices'})
    token=token[7:]
    try:
        owner=quote_owner(token,int(time.time()))
        if not owner:return reply(handler,401,{'error':'Connect Schwab prices'})
        length=int(handler.headers.get('Content-Length','0'))
        if not 0<length<=512:return reply(handler,400,{'error':'Invalid options request'})
        req=json.loads(handler.rfile.read(length))
        if not isinstance(req,dict):return reply(handler,400,{'error':'Invalid options request'})
        symbol,horizon=req.get('symbol'),req.get('horizon')
        refresh=req.get('refresh',False)
        if type(refresh) is not bool:return reply(handler,400,{'error':'Invalid refresh request'})
        if not isinstance(symbol,str) or not STOCK.fullmatch(symbol) or type(horizon) is not int or horizon not in HORIZONS:
            return reply(handler,400,{'error':'Invalid symbol or expiration window'})
        key=(owner,symbol,horizon)
        now=time.monotonic()
        with LOCK:
            cached=CACHE.get(key)
            blocked=False
            if cached and now-cached[0]<TTL and not refresh:
                result=cached[1]
            else:
                result=None
                last=LAST.get(owner)
                blocked=last is not None and now-last<5
                if not blocked:
                    LAST[owner]=now
                    LAST.move_to_end(owner)
                    while len(LAST)>MAX_CACHE: LAST.popitem(last=False)
        if blocked:return reply(handler,429,{'error':'Wait a few seconds before refreshing options'})
        if result is None:
            if not LIMIT.acquire(blocking=False):
                return reply(handler,429,{'error':'Option research busy; retry shortly'})
            try:
                try: _,access_token=authorized_grant(owner)
                except AuthorizationUnavailable:
                    from order_worker import quote_grant
                    _,access_token=quote_grant(owner)
                result=get_chain(provider(access_token),symbol,horizon)
                with LOCK:
                    CACHE[key]=(time.monotonic(),result)
                    CACHE.move_to_end(key)
                    while len(CACHE)>MAX_CACHE:CACHE.popitem(last=False)
            finally:LIMIT.release()
        match=TOKEN.fullmatch(token); current=int(time.time())
        renewal=quote_session(match[1],current) if int(match[2])-current<=RENEW_BEFORE_SECONDS else None
        return reply(handler,200,result,renewed_session=renewal)
    except AuthorizationUnavailable:return reply(handler,409,{'error':'Renew Schwab authorization'})
    except HTTPError as error:
        status=error.code;error.close()
        return reply(handler,503,{'error':'Schwab option chain returned HTTP '+str(status)})
    except ERRORS:
        return reply(handler,503,{'error':'Schwab option chain unavailable for this symbol'})

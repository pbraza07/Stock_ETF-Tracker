"""Authenticated, explicitly enabled read-only scanner bridge.
Never selects a brokerage account implicitly. Never sends an order, persists a
signal, refreshes a grant, or writes a database row. Disabled by default.
"""
import json
import os
import re
import threading
import time
from collections import deque
from urllib.error import HTTPError
from progressive_schwab import research_universe, snapshot
from progressive_history_cache import cached_daily

OWNER = re.compile(r'[a-f0-9]{64}')
SYMBOL = re.compile(r'[A-Z][A-Z0-9.-]{0,14}')
LIMIT = threading.Lock()
CALLS = deque()
BLOCKED_UNTIL = 0.0
# Intentionally modest; higher throughput requires measured shared API capacity.
GETS_PER_MINUTE = 6

class BudgetExhausted(Exception): pass

def bounded(get, *, monotonic=time.monotonic, limit=GETS_PER_MINUTE):
    def read(path, params):
        global BLOCKED_UNTIL
        if path != '/marketdata/v1/pricehistory':
            raise ValueError('Non-marketdata request blocked')
        now=monotonic()
        if now < BLOCKED_UNTIL: raise BudgetExhausted()
        while CALLS and CALLS[0] <= now-60: CALLS.popleft()
        if len(CALLS) >= limit: raise BudgetExhausted()
        CALLS.append(now)
        try: return get(path, params)
        except HTTPError as exc:
            if exc.code == 429 or exc.code >= 500:
                BLOCKED_UNTIL=now+60
            raise
    return read

def request(handler, *, verify=None, grant=None, provider_factory=None, environ=None, clock=time.time, binding=None):
    """Reuses existing GitHub OIDC validation, and reads only the pinned grant."""
    env = os.environ if environ is None else environ
    started=time.monotonic()
    metrics={'providerCalls':0,'dailyCacheHits':0}
    phase='configuration'
    def reply(status,payload):
        # An HTTP response must be sent at most once. A disconnected client
        # is not an upstream provider failure and cannot receive another reply.
        delivered=False
        try:
            result=handler.send_json(status,payload)
            delivered=True
            return result
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):
            return None
        finally:
            print('Progressive bridge telemetry: '+json.dumps(dict(
                status=status,delivered=delivered,phase=phase,
                elapsedMs=round((time.monotonic()-started)*1000),**metrics)),flush=True)
    # Explicit off is an emergency stop. Without explicit override, only an
    # authenticated owner authorization can activate read-only access.
    flag=env.get('RF_PROGRESSIVE_SCANNER_SHADOW')
    if flag=='0' or (environ is not None and binding is None and flag!='1'):
        return reply(503, {'error':'Progressive scanner shadow disabled','routingEligible':False})
    # Raise only after the operator has verified shared quota/headroom.
    raw_budget=env.get('RF_SCANNER_HISTORY_GETS_PER_MINUTE','6')
    if not re.fullmatch(r'(?:[6-9]|1[0-2])',raw_budget):
        return reply(503, {'error':'Invalid shadow request budget','routingEligible':False})
    budget=int(raw_budget)
    owner=env.get('RF_SCANNER_MARKET_OWNER','')
    if flag=='1' and not OWNER.fullmatch(owner) and environ is not None and binding is None:
        return reply(503, {'error':'Market-data grant not explicitly configured','routingEligible':False})
    phase='identity'
    auth=handler.headers.get('Authorization','')
    if not auth.startswith('Bearer ') or len(auth)>20000:
        return reply(401, {'error':'Scanner authorization required','routingEligible':False})
    if verify is None:
        import push_registry as push
        verify=lambda token: push.crypto('worker', {'token':token})
    try: verify(auth[7:])
    except Exception: return reply(403, {'error':'Scanner authorization rejected','routingEligible':False})
    phase='payload'
    try:
        length=int(handler.headers.get('Content-Length','0'))
        if not 0<length<=512: raise ValueError('size')
        obj=json.loads(handler.rfile.read(length))
        if not isinstance(obj,dict) or set(obj)!={'symbol'} or not isinstance(obj['symbol'],str) or not SYMBOL.fullmatch(obj['symbol']): raise ValueError('payload')
        symbol=obj['symbol']
        if symbol not in research_universe(): raise ValueError('outside validated universe')
    except (ValueError,TypeError,KeyError): return reply(400, {'error':'Invalid scanner symbol','routingEligible':False})
    phase='budget-lock'
    if not LIMIT.acquire(blocking=False):
        return reply(429,{'error':'Shadow validation busy','routingEligible':False})
    try:
        phase='binding'
        if flag!='1' or not OWNER.fullmatch(owner):
            if binding is None:
                from broker_settings import sql
                from progressive_bridge_settings import current_owner
                binding=lambda:current_owner(sql)
            owner=binding()
            if not isinstance(owner,str) or not OWNER.fullmatch(owner):
                return reply(503, {'error':'Authorize scanner market data in Progressive Settings','routingEligible':False})
        if grant is None:
            from schwab_market_check import authorized_grant
            grant=authorized_grant
        if provider_factory is None:
            from schwab_card_quotes import provider
            provider_factory=provider
        phase='grant'
        _,access=grant(owner) # Existing grant only, no refresh.
        cutoff=int(clock())
        provider_get=provider_factory(access)
        def counted(path,params):
            metrics['providerCalls']+=1
            return provider_get(path,params)
        def hit():
            metrics['dailyCacheHits']+=1
        phase='history'
        get=cached_daily(bounded(counted,limit=budget),owner,cutoff,on_hit=hit)
        result=snapshot(get,symbol,cutoff,clock=clock)
        if result.get('routingEligible') is not False or result.get('publishedGradesChanged') is not False:
            raise ValueError('Invalid shadow result')
    except BudgetExhausted: return reply(429, {'error':'Shadow request budget exhausted','routingEligible':False})
    except HTTPError as exc:
        return reply(429 if exc.code==429 else 503,{'error':'Schwab market history unavailable','routingEligible':False})
    except Exception: return reply(503,{'error':'Shadow validation unavailable','routingEligible':False})
    finally: LIMIT.release()
    # Write the computed response outside the upstream-error try/except.
    phase='complete'
    return reply(200,result)

"""Short-lived, read-only Schwab quotes for a connected RankFolio browser."""
import hmac
import json
import re
import subprocess
import time
from urllib.error import HTTPError

from broker_settings import PATH as SETTINGS, digest, identity, sql
from schwab_live_view import number, provider
from schwab_market_check import AuthorizationUnavailable, authorized_grant

ORIGIN = 'https://rankfolio.onrender.com'
CONNECT = '/api/schwab/card-connect'
QUOTES = '/api/schwab/card-quotes'
SESSION_SECONDS = 30 * 86400
RENEW_BEFORE_SECONDS = 7 * 86400
STOCK = re.compile(r'[A-Z][A-Z0-9.\-]{0,14}')
FUTURES = frozenset(('/ES', '/YM', '/NQ'))
TOKEN = re.compile(r'([a-f0-9]{64})\.([0-9]{1,12})\.([a-f0-9]{64})')
ERRORS = (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError, subprocess.SubprocessError)


def quote_session(key, now):
    value = f'{key}.{now+SESSION_SECONDS}'
    return value+'.'+digest('stock-card-quotes',value)


def quote_owner(token, now):
    match = TOKEN.fullmatch(token)
    if not match:
        return None
    key, expiry, signature = match.groups()
    if int(expiry) <= now or not hmac.compare_digest(signature,digest('stock-card-quotes',key+'.'+expiry)):
        return None
    return sql(f"""SELECT owner_id FROM rankfolio.remembered_device
        WHERE token_hash='{key}' AND expires_at>now();""") or None


def connect(handler, *, automatic=False):
    try:
        session = identity(handler)
    except ERRORS:
        if not automatic:
            return reply(handler,503,{'error':'Could not check the Schwab device connection.'})
        session = None
    destination = ORIGIN+'/#schwab-card-unavailable=1' if automatic else SETTINGS
    if session:
        _, cookie, key = session
        destination = ORIGIN+'/#schwab-card-session='+quote_session(key,int(time.time()))
    handler.send_response(303)
    handler.send_header('Location',destination)
    if session:
        handler.send_header('Set-Cookie',cookie)
    handler.send_header('Cache-Control','private, no-store')
    handler.send_header('Referrer-Policy','no-referrer')
    handler.end_headers()


def reply(handler, status, payload=None, *, renewed_session=None):
    body = json.dumps(payload,allow_nan=False).encode() if payload is not None else b''
    handler.send_response(status)
    if handler.headers.get('Origin') == ORIGIN:
        handler.send_header('Access-Control-Allow-Origin',ORIGIN)
        handler.send_header('Access-Control-Allow-Methods','POST, OPTIONS')
        handler.send_header('Access-Control-Allow-Headers','Authorization, Content-Type')
        handler.send_header('Access-Control-Expose-Headers','X-RankFolio-Quote-Session')
    if renewed_session:
        handler.send_header('X-RankFolio-Quote-Session',renewed_session)
    handler.send_header('Vary','Origin')
    handler.send_header('Cache-Control','private, no-store')
    handler.send_header('Content-Type','application/json')
    handler.send_header('Content-Length',str(len(body)))
    handler.end_headers()
    if body:
        handler.wfile.write(body)


# Only expose an allowlisted set of market fields, never tokens or account data.
MARKET_FIELDS = {
    'bid':'bidPrice', 'ask':'askPrice', 'bidSize':'bidSize', 'askSize':'askSize',
    'volume':'totalVolume', 'open':'openPrice', 'previous':'closePrice',
    'high':'highPrice', 'low':'lowPrice', 'mark':'mark', 'lastSize':'lastSize',
    'week52High':'52WeekHigh', 'week52Low':'52WeekLow', 'openInterest':'openInterest',
    'tick':'tick', 'tickAmount':'tickAmount',
}
FUNDAMENTAL_FIELDS = ('marketCap', 'peRatio', 'pegRatio', 'pbRatio', 'eps', 'beta',
                      'dividendYield', 'dividendAmount', 'avg10DaysVolume',
                      'avg3MonthsVolume', 'returnOnEquity', 'returnOnAssets',
                      'grossMargin', 'netProfitMargin', 'debtToEquity', 'currentRatio',
                      'grossMarginTTM', 'netProfitMarginTTM', 'operatingMarginTTM',
                      'totalDebtToCapital', 'totalDebtToEquity','interestCoverage', 'quickRatio',
                      'prRatio','pcfRatio','returnOnInvestment')


def market_fields(quote):
    result = {label: quote[key] for label, key in MARKET_FIELDS.items()
              if number(quote.get(key))}
    status = quote.get('securityStatus')
    if isinstance(status, str) and len(status) <= 64:
        result['securityStatus'] = status
    return result


def card_equity_quotes(get, aliases):
    if not aliases:
        return {}
    payload = get('/marketdata/v1/quotes', {
        'symbols': ','.join(aliases), 'fields': 'quote,fundamental'})
    output = {}
    now = time.time()*1000
    for key, ticker in aliases.items():
        data = payload.get(key) or {}
        quote = data.get('quote') or {}
        fundamental = data.get('fundamental') or {}
        price, change, stamp = (quote.get(k) for k in ('lastPrice', 'netPercentChange', 'quoteTime'))
        realtime = data.get('realtime')
        output[ticker] = dict(
            price=price if number(price) and price > 0 else None,
            change=change if number(change) else None,
            at=stamp if type(stamp) is int and 0 < stamp <= now+5000 else None,
            realtime=realtime if type(realtime) is bool else None,
            market=market_fields(quote),
            fundamentals={key: fundamental[key] for key in FUNDAMENTAL_FIELDS if number(fundamental.get(key))})
    return output


def future_quotes(get, symbols):
    """Read the provider's active futures quotes, never a public fallback."""
    payload = get('/marketdata/v1/quotes', {
        'symbols': ','.join(sorted(symbols)), 'fields': 'quote,reference'})
    output = {}
    now = time.time()*1000
    for root in symbols:
        # Schwab may key a root request by its resolved contract.
        contract_pattern = re.compile(re.escape(root)+r'[FGHJKMNQUVXZ][0-9]{2,4}')
        data = payload.get(root)
        resolved_key = root
        if not isinstance(data, dict):
            candidates = [(key, value) for key, value in payload.items()
                          if contract_pattern.fullmatch(key) and isinstance(value, dict)]
            if len(candidates) == 1:
                resolved_key, data = candidates[0]
            else:
                data = {}
        quote = data.get('quote') or {}
        reference = data.get('reference') or {}
        def positive(field):
            value = quote.get(field)
            return value if number(value) and value > 0 else None
        price, previous = positive('lastPrice'), positive('closePrice')
        low, high = positive('lowPrice'), positive('highPrice')
        if low is not None and high is not None and low > high:
            low = high = None
        stamp = next((value for value in (quote.get('quoteTime'), quote.get('tradeTime'))
                      if type(value) is int and 0 < value <= now+5000), None)
        symbol = data.get('symbol')
        if not isinstance(symbol, str) or not contract_pattern.fullmatch(symbol):
            symbol = reference.get('futureActiveSymbol')
        if not isinstance(symbol, str) or not contract_pattern.fullmatch(symbol):
            symbol = resolved_key
        realtime = data.get('realtime')
        output[root] = dict(price=price, previous=previous, low=low, high=high,
                            change=100*(price/previous-1) if price and previous else None,
                            at=stamp, realtime=realtime if type(realtime) is bool else None,
                            contract=symbol, market=market_fields(quote))
    return output


def snapshot(handler, *, cache_only=False):
    if handler.headers.get('Origin') != ORIGIN:
        return reply(handler,403,{'error':'Quote origin rejected'})
    authorization = handler.headers.get('Authorization','')
    if not authorization.startswith('Bearer '):
        return reply(handler,401,{'error':'Connect Schwab stock prices'})
    try:
        owner = quote_owner(authorization[7:],int(time.time()))
        if not owner:
            return reply(handler,401,{'error':'Connect Schwab stock prices'})
        length = int(handler.headers.get('Content-Length','0'))
        if not 0 < length <= 2048:
            return reply(handler,400,{'error':'Invalid quote request'})
        symbols = json.loads(handler.rfile.read(length))
        if (not isinstance(symbols,list) or not 1<=len(symbols)<=50 or
                any(not isinstance(item,str) or (item not in FUTURES and not STOCK.fullmatch(item)) for item in symbols)):
            return reply(handler,400,{'error':'Invalid stock symbols'})
        if cache_only:
            from schwab_quote_cache import read_cache
            return reply(handler,200,read_cache(owner,symbols))
        try:
            _, access_token = authorized_grant(owner)
        except AuthorizationUnavailable:
            # Use the same serialized refresh path as the order worker, without placing orders.
            from order_worker import quote_grant
            _, access_token = quote_grant(owner)
        get = provider(access_token)
        future_symbols = set(symbols) & FUTURES
        aliases = {symbol.replace('-','/'):symbol for symbol in sorted(set(symbols)-FUTURES)}
        result = card_equity_quotes(get,aliases)
        if future_symbols:
            try:
                result.update(future_quotes(get,future_symbols))
            except HTTPError as error:
                error.close()
                result.update({root: {'error':'Schwab futures quotes unavailable'} for root in future_symbols})
            except ERRORS:
                result.update({root: {'error':'Schwab futures quotes unavailable'} for root in future_symbols})
        try:
            from schwab_quote_cache import write
            write(owner,result,requested=True)
        except Exception as error:
            print('Schwab quote cache write deferred:',type(error).__name__,flush=True)
        match = TOKEN.fullmatch(authorization[7:])
        now = int(time.time())
        renewal = quote_session(match[1],now) if int(match[2])-now <= RENEW_BEFORE_SECONDS else None
        return reply(handler,200,result,renewed_session=renewal)
    except AuthorizationUnavailable:
        return reply(handler,409,{'error':'Renew Schwab authorization'})
    except HTTPError as error:
        code = error.code
        error.close()
        return reply(handler,503,{'error':f'Schwab quote request returned HTTP {code}'})
    except ERRORS:
        return reply(handler,503,{'error':'Schwab quotes are unavailable'})

"""Short-lived, read-only Schwab quotes for a connected RankFolio browser."""
import hmac
import json
import re
import subprocess
import time
from urllib.error import HTTPError

from broker_settings import PATH as SETTINGS, digest, identity, sql
from schwab_live_view import provider, quotes
from schwab_market_check import AuthorizationUnavailable, authorized_grant

ORIGIN = 'https://rankfolio.onrender.com'
CONNECT = '/api/schwab/card-connect'
QUOTES = '/api/schwab/card-quotes'
SESSION_SECONDS = 12 * 3600
STOCK = re.compile(r'[A-Z][A-Z0-9.\-]{0,14}')
TOKEN = re.compile(r'([a-f0-9]{64})\.([0-9]{1,12})\.([a-f0-9]{64})')
ERRORS = (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError)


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


def connect(handler):
    try:
        session = identity(handler)
    except ERRORS:
        return reply(handler,503,{'error':'Could not check the Schwab device connection.'})
    destination = SETTINGS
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


def reply(handler, status, payload=None):
    body = json.dumps(payload,allow_nan=False).encode() if payload is not None else b''
    handler.send_response(status)
    if handler.headers.get('Origin') == ORIGIN:
        handler.send_header('Access-Control-Allow-Origin',ORIGIN)
        handler.send_header('Access-Control-Allow-Methods','POST, OPTIONS')
        handler.send_header('Access-Control-Allow-Headers','Authorization, Content-Type')
    handler.send_header('Vary','Origin')
    handler.send_header('Cache-Control','private, no-store')
    handler.send_header('Content-Type','application/json')
    handler.send_header('Content-Length',str(len(body)))
    handler.end_headers()
    if body:
        handler.wfile.write(body)


def snapshot(handler):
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
                any(not isinstance(item,str) or not STOCK.fullmatch(item) for item in symbols)):
            return reply(handler,400,{'error':'Invalid stock symbols'})
        _, access_token = authorized_grant(owner)
        aliases = {symbol.replace('-','/'):symbol for symbol in sorted(set(symbols))}
        return reply(handler,200,quotes(provider(access_token),aliases))
    except AuthorizationUnavailable:
        return reply(handler,409,{'error':'Renew Schwab authorization'})
    except HTTPError as error:
        code = error.code
        error.close()
        return reply(handler,503,{'error':f'Schwab quote request returned HTTP {code}'})
    except ERRORS:
        return reply(handler,503,{'error':'Schwab quotes are unavailable'})

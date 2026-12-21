"""Private Schwab quotes and price-bar replay for published modeled trades."""
import json
import re
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time as clock
from functools import lru_cache
from math import isfinite
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request

from broker_settings import PATH as SETTINGS_PATH, identity
from schwab_market_check import (BASE, EASTERN, AuthorizationUnavailable, account_details,
                                 authorized_grant, tracked_symbols)

PATH = '/api/schwab/live-data'
LEDGER = ('https://raw.githubusercontent.com/pbraza07/Stock_ETF-Tracker/'
          'refs/heads/rankfolio-signals/entry-performance.json')
ERRORS = (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError)
MAX_REPLAY_DAYS = 60
FETCH_POOL = ThreadPoolExecutor(max_workers=6)
POLL_LIMIT = threading.BoundedSemaphore(2)
SYMBOL = re.compile(r'[A-Z][A-Z0-9.\-]{0,14}')


def number(value):
    return type(value) in (int, float) and isfinite(value)


@lru_cache(maxsize=2)
def sources(bucket):
    from order_worker import read

    aliases = tracked_symbols(read)
    ledger = read(Request(LEDGER))
    return aliases, ledger


def provider(token):
    from order_worker import read

    def get(path, fields):
        return read(Request(BASE + path + '?' + urlencode(fields),
                            headers={'Authorization': 'Bearer ' + token, 'Accept': 'application/json'}))
    return get


def quotes(get, aliases):
    keys = list(aliases)
    futures = [FETCH_POOL.submit(get, '/marketdata/v1/quotes',
                                {'symbols': ','.join(keys[i:i+50]), 'fields': 'quote'})
               for i in range(0, len(keys), 50)]
    merged = {}
    for future in futures:
        merged.update(future.result())
    output = {}
    for key, ticker in aliases.items():
        data = merged.get(key) or {}
        quote = data.get('quote') or {}
        stamp, price, change = (quote.get(field) for field in ('quoteTime','lastPrice','netPercentChange'))
        output[ticker] = dict(price=price if number(price) and price>0 else None,
                              change=change if number(change) else None,
                              at=stamp if type(stamp) is int and 0<stamp<=time.time()*1000+5000 else None,
                              realtime=data.get('realtime') is True)
    return output


def start_cursor(row):
    return row.get('markAt') or row['entryAt']


def valid_bars(payload, now):
    result = {}
    for row in payload.get('candles') or []:
        millis = row.get('datetime')
        if type(millis) is not int or millis <= 0 or millis % 300000 or millis + 300000 > now:
            continue
        stamp = datetime.fromtimestamp(millis/1000,EASTERN)
        if stamp.weekday() >= 5 or not clock(9,30) <= stamp.time() < clock(16):
            continue
        prices = [row.get(k) for k in ('open','high','low','close')]
        if not all(number(v) and v > 0 for v in prices):
            continue
        opening, high, low, closing = prices
        if low <= min(opening,closing) <= max(opening,closing) <= high:
            result[millis//1000] = (opening,high,closing)
    return sorted(result.items())


def model(row, bars, *, partial=False):
    entry, target = row['entryPrice'], row['profitExitPrice']
    cursor = start_cursor(row)
    latest = None
    output = dict(symbol=row['symbol'], cohort=row['cohort'], entry=entry, target=target,
                  entryAt=row['entryAt'], markAt=None, markPrice=None, exitAt=None, exitPrice=None,
                  partial=partial)
    for stamp,(opening,high,closing) in bars:
        if stamp < cursor:
            continue
        latest = stamp + 300, closing
        if high >= target:
            output.update(exitAt=stamp if opening>=target else stamp+300, exitPrice=max(opening,target))
            break
    if latest:
        output.update(markAt=latest[0],markPrice=latest[1])
    return output


def trades(get, records, now, aliases):
    candidates = [r for r in records if r.get('status')=='open' and
                  isinstance(r.get('symbol'), str) and SYMBOL.fullmatch(r['symbol']) and
                  r.get('cohort') in ('live','v1-live','comparison') and
                  all(number(r.get(k)) and r[k]>0 for k in ('entryPrice','entryAt','profitExitPrice')) and
                  r['profitExitPrice'] > r['entryPrice']]
    groups = {}
    for row in candidates:
        groups.setdefault(row['symbol'], []).append(row)
    inverse = {ticker:key for key,ticker in aliases.items()}
    floor = now - MAX_REPLAY_DAYS * 86400 * 1000

    def check(symbol, rows):
        oldest = int(min(start_cursor(row) for row in rows) * 1000)
        try:
            payload = get('/marketdata/v1/pricehistory',
                          {'symbol':inverse.get(symbol,symbol.replace('-','/')),
                           'periodType':'day','frequencyType':'minute','frequency':5,
                           'startDate':max(floor,oldest),'endDate':now,'needExtendedHoursData':'false'})
            bars = valid_bars(payload,now)
        except ERRORS:
            return [dict(model(row,[]),unavailable=True) for row in rows]
        return [model(row,bars,partial=start_cursor(row)*1000<floor) for row in rows]

    futures = [FETCH_POOL.submit(check,symbol,rows) for symbol,rows in sorted(groups.items())]
    return [row for future in futures for row in future.result()]


def broker_activity(get, account_hash, token):
    from order_worker import read

    try:
        account, orders = account_details(get,account_hash,token,read)
        positions = [dict(symbol=p['instrument']['symbol'], long=p.get('longQuantity'),
                          short=p.get('shortQuantity')) for p in account.get('positions') or []]
        history = [dict(enteredAt=order.get('enteredTime'), status=order.get('status'),
                        filled=order.get('filledQuantity'), legs=[
            dict(symbol=leg['instrument'].get('symbol'), side=leg.get('instruction'), quantity=leg.get('quantity'))
            for leg in order.get('orderLegCollection') or []])
            for order in orders]
        return dict(positions=positions, orders=history)
    except ERRORS:
        return None


def payload_for(owner):
    account_hash, token = authorized_grant(owner)
    aliases, ledger = sources(int(time.time()//60))
    api = provider(token)
    now = int(time.time()*1000)
    market = quotes(api, aliases)
    activity = FETCH_POOL.submit(broker_activity,api,account_hash,token)
    modeled = trades(api, ledger['rows'],now,aliases)
    return dict(retrievedAt=now,ledgerAt=ledger['updatedAt'],quotes=market,trades=modeled,
                activity=activity.result())


def respond(handler, status, content, content_type):
    handler.send_response(status)
    handler.send_header('Content-Type',content_type)
    handler.send_header('Cache-Control','private, no-store')
    handler.send_header('Referrer-Policy','no-referrer')
    handler.send_header('X-Content-Type-Options','nosniff')
    handler.send_header('Content-Security-Policy',"default-src 'none'; connect-src 'self'; "
                        "script-src 'self'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
    handler.send_header('Content-Length',str(len(content)))
    handler.end_headers()
    handler.wfile.write(content)


def send_json(handler, status, value):
    return respond(handler,status,json.dumps(value,allow_nan=False).encode(),'application/json')


def handle(handler):
    try:
        session = identity(handler,renew=handler.path==PATH)
    except ERRORS:
        return send_json(handler,503,{'error':'The RankFolio session could not be checked.'})
    if not session:
        if handler.path==PATH:
            return respond(handler,401,(f'<p>Open this page from your connected device.</p>'
                            f'<a href="{SETTINGS_PATH}">Back to trading settings</a>').encode(),'text/html; charset=utf-8')
        return send_json(handler,401,{'error':'Open this page from your connected device.'})
    if handler.path==PATH:
        content = Path(__file__).with_name('schwab_live_view.html').read_bytes()
        return respond(handler,200,content,'text/html; charset=utf-8')
    if handler.path==PATH+'/script.js':
        content = Path(__file__).with_name('schwab_live_view.js').read_bytes()
        return respond(handler,200,content,'text/javascript; charset=utf-8')
    if not POLL_LIMIT.acquire(blocking=False):
        return send_json(handler,429,{'error':'A Schwab refresh is already in progress. RankFolio will retry.'})
    try:
        return send_json(handler,200,payload_for(session[0]))
    except AuthorizationUnavailable as error:
        return send_json(handler,409,{'error':str(error)})
    except HTTPError as error:
        status = error.code
        error.close()
        return send_json(handler,503,{'error':f'Schwab data refresh returned HTTP {status}.'})
    except ERRORS:
        return send_json(handler,503,{'error':'Schwab data is unavailable. Check your connection in Trading settings.'})
    finally:
        POLL_LIMIT.release()

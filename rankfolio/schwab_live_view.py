"""Private Schwab quotes and price-bar replay for published modeled trades."""
import json
from order_results import executions,completed,transactions,reconcile_history
import re
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta,timezone,datetime, time as clock
from functools import lru_cache
from math import isfinite
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qs,urlsplit,quote,urlencode
from urllib.request import Request

from broker_settings import PATH as SETTINGS_PATH, identity, sql
from ath_guard import signal_allowed
from routing_profit import high_target, COST_PER_SIDE, one_percent_profit_plan, profit_exit_plan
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


def daily_history(payload):
    result = {}
    for bar in payload.get('candles') or []:
        stamp = bar.get('datetime')
        values = [bar.get(key) for key in ('high','low','close')]
        if type(stamp) is int and stamp > 0 and all(number(value) and value > 0 for value in values):
            high, low, close = values
            if low <= close <= high:
                day = datetime.fromtimestamp(stamp/1000,EASTERN).date()
                result[day] = (day,high,low,close)
    return sorted(result.values())


def net_return(entry, price):
    return 100 * (price * (1-COST_PER_SIDE) / (entry * (1+COST_PER_SIDE)) - 1)


def model(row, bars, daily, *, partial=False):
    entered = row['entryAt']
    output = dict(signalId=row.get('id'), symbol=row['symbol'], cohort=row['cohort'], publishedAt=row['publishedAt'],
                  entry=None, entryAt=None, target=None, strategy=None, markAt=None,
                  markPrice=None, exitAt=None, exitPrice=None, netReturn=None, partial=partial)
    prices = dict(bars)
    if entered not in prices or entered <= row['publishedAt']:
        return dict(output, reason='entry-bar')
    entry = prices[entered][0]
    if row.get('athGuard') and not signal_allowed(row,entry,entered,
            {'v1-paper':'V1','v2-paper':'V2','v3-paper':'V3','v4-paper':'V4','v1-live':'V1','live':'V2','comparison':'V2'}.get(row['cohort'],'V2')):
        return dict(output,reason='All-time-high entry requires technical grade above 85',blocked=True)
    output.update(entry=entry, entryAt=entered)
    if row['cohort'] in ('v1-paper','v2-paper','v3-paper','v4-paper'):
        observed=[(stamp,prices[1]) for stamp,prices in bars if stamp>=entered]
        if observed:
            peak_at,peak=max(observed,key=lambda item:item[1])
            output.update(peakReturn=net_return(entry,peak),
                peakDate=datetime.fromtimestamp(peak_at,EASTERN).date().isoformat())
    rule = row.get('profitStrategy')
    if rule == 'daily':
        entry_day = datetime.fromtimestamp(entered,EASTERN).date()
        if daily is None or sum(0 < (entry_day-bar[0]).days <= 365 for bar in daily) < 15:
            return dict(output, reason='daily-history')
        plan = profit_exit_plan(entry,entered,row['invalidation'],daily,daily_only=True,
            near_high=row.get('cohort') in ('live','v1-live') or
            (row.get('cohort') in ('v1-paper','v2-paper','v3-paper') and row.get('nearHighExit') is True)) or {}
        if plan.get('profitExitPrice') is None:
            plan = one_percent_profit_plan(entry)
    elif rule == 'yearHigh' and row.get('cohort') in ('live','v1-live'):
        plan = dict(profitStrategy='yearHigh',profitExitPrice=high_target(entry))
    elif rule == 'onePercent' or rule == 'yearHigh':
        plan = one_percent_profit_plan(entry)
    else:
        # Older rows can carry an exit price from a rule no longer used.
        target = row.get('profitExitPrice')
        if not number(target) or net_return(entry,target) <= 0:
            return dict(output, reason='legacy-target')
        plan = {'profitExitPrice':target, 'profitStrategy':'published'}
    target = plan['profitExitPrice']
    if plan.get('priorYearHigh'):output['priorYearHigh']=plan['priorYearHigh']
    output.update(target=target,strategy=plan['profitStrategy'])
    previous = None
    for stamp,(opening,high,closing) in bars:
        if stamp < entered:
            continue
        if previous is not None:
            before = datetime.fromtimestamp(previous,EASTERN)
            after = datetime.fromtimestamp(stamp,EASTERN)
            same_day_gap = before.date() == after.date() and stamp != previous+300
            next_session_gap = before.date() != after.date() and after.time()!=clock(9,30)
            if same_day_gap or next_session_gap:
                return dict(output,reason='bar-gap')
        previous = stamp
        if high >= target:
            price = max(opening,target)
            return dict(output,exitAt=stamp if opening>=target else stamp+300,
                        exitPrice=price,netReturn=net_return(entry,price))
        output.update(markAt=stamp+300,markPrice=closing,netReturn=net_return(entry,closing))
    return output


def trades(get, records, now, aliases):
    recent = now/1000 - 3*86400
    candidates = [r for r in records if (r.get('status')=='open' or
                  (r.get('status')=='target' and (r.get('exitAt') or 0)>=recent)) and
                  isinstance(r.get('symbol'), str) and SYMBOL.fullmatch(r['symbol']) and
                  r.get('cohort') in ('live','v1-live','comparison','v1-paper','v2-paper','v3-paper','v4-paper') and
                  all(number(r.get(k)) and r[k]>0 for k in ('publishedAt','entryAt')) and
                  (r.get('cohort') in ('v1-paper','v2-paper') or
                   (number(r.get('profitExitPrice')) and r['profitExitPrice']>0))]
    groups = {}
    for row in candidates:
        groups.setdefault(row['symbol'], []).append(row)
    inverse = {ticker:key for key,ticker in aliases.items()}
    floor = now - MAX_REPLAY_DAYS * 86400 * 1000

    def check(symbol, rows):
        oldest = int(min(row['entryAt'] for row in rows) * 1000)
        key = inverse.get(symbol,symbol.replace('-','/'))
        try:
            payload = get('/marketdata/v1/pricehistory',
                          {'symbol':key,'periodType':'day','frequencyType':'minute','frequency':5,
                           'startDate':max(floor,oldest),'endDate':now,'needExtendedHoursData':'false'})
            bars = valid_bars(payload,now)
        except ERRORS:
            return [dict(model(row,[],None),unavailable=True) for row in rows]
        daily = None
        if any(row.get('profitStrategy')=='daily' for row in rows):
            try:
                payload = get('/marketdata/v1/pricehistory',
                              {'symbol':key,'periodType':'year','frequencyType':'daily','frequency':1,
                               'startDate':oldest-370*86400*1000,'endDate':now,'needExtendedHoursData':'false'})
                daily = daily_history(payload)
            except ERRORS:
                pass
        return [model(row,bars,daily,partial=row['entryAt']*1000<floor) for row in rows]

    futures = [FETCH_POOL.submit(check,symbol,rows) for symbol,rows in sorted(groups.items())]
    return [row for future in futures for row in future.result()]


STRATEGIES={'three-frame-v1':'V1','six-frame-v1':'V2','six-frame-v2':'V2',
            'v3-composite-1':'V3','v4-precision-1':'V4','adaptive-bracket-1':'V4.1'}

def order_sources(owner):
    # Both sides share the original reservation's owner, symbol and signal.
    raw=sql(f"""SELECT coalesce(json_agg(r),'[]') FROM (
        SELECT i.broker_order_id AS oid, b.broker_order_id AS entry_id, i.side, i.symbol, i.reserved_at AS reserved,
            coalesce(b.exit_signal->>'entryRules', b.exit_signal->>'rule',
                     b.exit_signal->>'strategyVersion', b.exit_signal->>'cohort',
                     (SELECT min(r.cohort) FROM rankfolio.routing_signal r
                       WHERE r.signal_id=b.signal_id AND r.payload->>'symbol'=b.symbol
                       AND coalesce(r.payload->>'ownerId',b.owner_id)=b.owner_id
                       HAVING count(*)=1)) AS origin,
            CASE WHEN i.side='BUY' AND b.exit_signal->>'rule'='adaptive-bracket-1'
                 THEN b.exit_signal->>'closeOrder' END AS closing
        FROM rankfolio.routing_intent i JOIN rankfolio.routing_intent b
          ON b.owner_id=i.owner_id AND b.signal_id=i.signal_id AND b.symbol=i.symbol AND b.side='BUY'
        WHERE i.owner_id='{owner}' AND i.broker_order_id IS NOT NULL
    ) r;""")
    sources={}
    legacy={'v1-live':'V1','live':'V2','v3-live':'V3','v4-live':'V4'}
    for r in json.loads(raw):
        origin=r.get('origin')
        version=STRATEGIES.get(origin) or legacy.get(origin) or (origin if origin in STRATEGIES.values() else None)
        entry=str(r.get('entry_id') or (r['oid'] if r['side']=='BUY' else ''))
        sources[str(r['oid'])]=(version,r['side'],r['symbol'],entry,r.get('reserved'))
        if r.get('closing'):sources[str(r['closing'])]=(version,'SELL',r['symbol'],entry,r.get('reserved'))
    return sources

def described_orders(orders,sources):
    # Schwab can include a child both separately and inside its parent's OCO.
    flat={}
    def visit(order,parent=None):
        oid=str(order.get('orderId') or '')
        src=sources.get(oid)
        legs=order.get('orderLegCollection') or []
        if not src and parent and parent[0]=='V4.1':
            src=(parent[0],'SELL',parent[2],parent[3] if len(parent)>3 else '')
        if src and legs and not all(
            leg.get('instruction')==src[1] and leg.get('instrument',{}).get('symbol')==src[2]
            for leg in legs):
            src=None
        children=order.get('childOrderStrategies') or []
        if legs or not children:
            key=oid or id(order)
            if key not in flat or (src and not flat[key][1]):flat[key]=(order,src)
        for child in children:visit(child,src)
        for child in order.get('replacedByOrderCollection') or []:
            if not isinstance(child,dict):continue
            cid=str(child.get('orderId') or '')
            if src and cid and cid!=oid and cid not in sources:
                sources[cid]=src
                if cid in flat or child.get('orderLegCollection'):
                    visit(flat[cid][0] if cid in flat else child)
    for order in orders:visit(order)
    for order,src in flat.values():
        action=('Open' if src[1]=='BUY' else 'Close') if src else None
        version=src[0] if src else None
        desc=' / '.join(' '.join(str(v) for v in (leg.get('instruction'),leg.get('quantity'),
            leg.get('instrument',{}).get('symbol')) if v is not None) for leg in order.get('orderLegCollection') or [])
        if src:desc=f"{version or 'Strategy unknown'} · {action} · {desc}"
        yield order,dict(orderId=str(order.get('orderId') or ''),strategy=version,
                         description=desc,rankfolio=bool(src),entryOrderId=src[3] if src and len(src)>3 else None)


def history_rows(orders,sources_by_id):
    return [dict(enteredAt=order.get('enteredTime'), status=order.get('status'),
                    **info,
                    filled=order.get('filledQuantity'), remaining=order.get('remainingQuantity'),
                    type=order.get('orderType'), limit=order.get('price'), stop=order.get('stopPrice'),
                    closedAt=order.get('closeTime'), duration=order.get('duration'),
                    fills=executions(order), legs=[
        dict(symbol=leg['instrument'].get('symbol'), side=leg.get('instruction'), quantity=leg.get('quantity'))
        for leg in order.get('orderLegCollection') or []])
        for order,info in described_orders(orders,sources_by_id)]


def statement(owner,path):
    args=parse_qs(urlsplit(path).query,max_num_fields=2)
    now=datetime.now(EASTERN)
    current=now.strftime('%Y-%m')
    first=sql(f"""SELECT to_char(min(reserved_at) AT TIME ZONE 'America/New_York','YYYY-MM')
        FROM rankfolio.routing_intent WHERE owner_id='{owner}' AND side='BUY' AND broker_order_id IS NOT NULL;""") or current
    month=args.get('month',[current])[0]
    if not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])',month) or not first<=month<=current:
        raise ValueError('Invalid statement month')
    start=datetime.strptime(month,'%Y-%m').replace(tzinfo=EASTERN)
    until=min(now,(start+timedelta(days=32)).replace(day=1))
    # Include earlier entries, then group by the final execution, never order submission.
    since=max(start-timedelta(days=26),datetime.strptime(first,'%Y-%m').replace(tzinfo=EASTERN))
    account_hash,token=authorized_grant(owner)
    get=provider(token)
    fmt=lambda d:d.astimezone(timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z')
    base='/trader/v1/accounts/'+quote(account_hash,safe='')+'/orders'
    sources=order_sources(owner)
    orders=get(base,dict(fromEnteredTime=fmt(since),toEnteredTime=fmt(until),maxResults=1000))
    if not isinstance(orders,list):raise ValueError('Order history unavailable')
    limited=len(orders)>=1000
    history=history_rows(orders,sources)
    known={o['orderId'] for o in history if o['orderId']}
    # Retrieve exact known broker IDs missing from Schwab's list response, including
    # older entries whose corresponding exit was returned in this period.
    missing={o['entryOrderId'] for o in history if o.get('entryOrderId') and o['fills']
             and o['entryOrderId'] not in known}
    for oid,src in sources.items():
        if oid in known:continue
        try:
            reserved=datetime.fromisoformat(src[4].replace('Z','+00:00'))
            if since<=reserved<until:missing.add(oid)
        except (IndexError,AttributeError,ValueError,TypeError):
            pass
    tx={}
    try:tx=transactions(get,account_hash,since,until)
    except ERRORS:limited=True
    # Transactions can reveal an order not returned in the list. Only read orders
    # for symbols with a linked RankFolio entry, never submit or modify orders.
    symbols={src[2] for src in sources.values()}
    for oid,items in tx.items():
        if oid in known:continue
        if any(i.get('instrument',{}).get('symbol') in symbols
               for t in items for i in t.get('transferItems',[])):missing.add(oid)
    # An unlinked sale may close an older entry not in the list window. Retrieve
    # the exact original entry IDs from RankFolio's account-scoped reservations.
    unlinked_symbols={o['legs'][0]['symbol'] for o in history if len(o['legs'])==1
        and o['legs'][0]['side']=='SELL' and o['fills'] and not o.get('entryOrderId')}
    for oid,src in sources.items():
        if oid not in known and src[1]=='BUY' and src[2] in unlinked_symbols:
            missing.add(oid)
    ids=sorted(oid for oid in missing if oid.isdigit())
    if len(ids)>40:limited=True
    # Limit direct reads and parallelism; the normal router has its own worker.
    def fetch_order(oid):
        try:
            older=get(base+'/'+oid,{})
            return older if str(older.get('orderId'))==oid else None
        except ERRORS:return None
    with ThreadPoolExecutor(max_workers=2) as pool:
        for older in pool.map(fetch_order,ids[:40]):
            if older:orders.append(older)
            else:limited=True
    if missing:history=history_rows(orders,sources)
    pending=reconcile_history(history,tx)
    done=[r for r in completed(history,tx)
          if start<=datetime.fromisoformat(r['exitFill'].replace('Z','+00:00'))<until]
    return dict(first=first,current=current,month=month,completed=done,pending=pending,limited=limited)


def broker_activity(get, account_hash, token, owner):
    from order_worker import read

    try:
        account, orders = account_details(get,account_hash,token,read)
        positions = [dict(symbol=p['instrument']['symbol'], long=p.get('longQuantity'),
                          short=p.get('shortQuantity'),
                          averagePrice=p.get('averagePrice'), marketValue=p.get('marketValue'),
                          openProfit=p.get('longOpenProfitLoss'), dayProfit=p.get('currentDayProfitLoss'),
                          dayProfitPercent=p.get('currentDayProfitLossPercentage'),
                          maintenance=p.get('maintenanceRequirement')) for p in account.get('positions') or []]
        balances = account.get('currentBalances') or {}
        balances = {key: balances[key] for key in ('liquidationValue','equity','cashBalance',
                    'cashAvailableForTrading','settledCash','buyingPower','availableFunds',
                    'maintenanceRequirement','marginBalance') if number(balances.get(key))}
        try:
            sources_by_id=order_sources(owner)
        except ERRORS:
            sources_by_id={}
        history = history_rows(orders,sources_by_id)
        tx={}
        if any(o['entryOrderId'] and o['fills'] for o in history):
            try:tx=transactions(get,account_hash)
            except ERRORS:pass
        pending=reconcile_history(history,tx)
        return dict(positions=positions, orders=history, completed=completed(history,tx), pending=pending, balances=balances)
    except ERRORS:
        return None


def payload_for(owner):
    account_hash, token = authorized_grant(owner)
    aliases, ledger = sources(int(time.time()//60))
    api = provider(token)
    now = int(time.time()*1000)
    market = quotes(api, aliases)
    activity = FETCH_POOL.submit(broker_activity,api,account_hash,token,owner)
    modeled = trades(api, ledger['rows'],now,aliases)
    from v3_forward import paper_report
    modeled.extend(paper_report(owner))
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
        if handler.path.startswith(PATH+'/statement?'):
            return send_json(handler,200,statement(session[0],handler.path))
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



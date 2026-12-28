"""Poll confirmed scanner entries and reconcile durable Schwab reservations."""
import base64
import json
import os
import subprocess
import threading
import time
from datetime import datetime, timezone
from decimal import Decimal
from functools import lru_cache
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener

from broker_settings import digest, seal, sql
from routing_inbox import READY
from routing_profit import EASTERN, one_percent_profit_plan, profit_exit_plan
from routing_submission import submit_selected_entry
from ath_guard import entry_gate
from v2_risk import cash_only, filled_cost, entry_quantity
from schwab_orders import EquityOrders, NoRedirect, account_http_detail, limit_order, read_linked_account

transport = build_opener(NoRedirect())
FINAL = {'FILLED','CANCELED','EXPIRED','REJECTED'}


def read(request):
    with transport.open(request,timeout=12) as response:
        return json.load(response)


def rows(query):
    return json.loads(sql("SELECT coalesce(json_agg(q),'[]') FROM ("+query+") q;"))


def unpack(cipher):
    script = """const c=require('crypto'),b=Buffer.from(require('fs').readFileSync(0,'utf8'),'hex');
if(b[0]!==1)throw Error('version');
const d=c.createDecipheriv('aes-256-gcm',Buffer.from(process.env.RF_BROKER_STORAGE_KEY,'hex'),b.subarray(1,13));
d.setAuthTag(b.subarray(13,29));process.stdout.write(Buffer.concat([d.update(b.subarray(29)),d.final()]));"""
    return json.loads(subprocess.run(['node','-e',script],input=cipher,text=True,capture_output=True,
                                     check=True,timeout=5).stdout)


TOKEN_REFRESH_LOCK = threading.Lock()


def current_grant_config(owner):
    if not isinstance(owner,str) or len(owner)!=64 or any(c not in '0123456789abcdef' for c in owner):
        raise ValueError('Invalid credential owner')
    records = rows(f"""SELECT owner_id,encode(encrypted_account_hash,'hex') account,
        encode(encrypted_credentials,'hex') cipher FROM rankfolio.broker_connection
        WHERE owner_id='{owner}' AND NOT reconnect_required""")
    return records[0] if records else None


def broker_for(config):
    # Quote requests and the routing thread share this process. Read the latest grant
    # under the same lock before exchanging a refresh token.
    with TOKEN_REFRESH_LOCK:
        latest = current_grant_config(config['owner_id'])
        if not latest:
            raise ValueError('Schwab authorization unavailable')
        return _broker_for(latest)


def quote_grant(owner):
    from schwab_market_check import AuthorizationUnavailable
    with TOKEN_REFRESH_LOCK:
        config = current_grant_config(owner)
        if not config:
            raise AuthorizationUnavailable('Renew Schwab authorization')
        try:
            broker = _broker_for(config)
        except HTTPError as error:
            if error.code in (400,401):
                error.close()
                raise AuthorizationUnavailable('Renew Schwab authorization') from None
            raise
        return broker.account_hash, broker.access_token


def _broker_for(config):
    account = unpack(config['account'])
    owner = digest('account',account)
    if owner != config['owner_id']:
        raise ValueError('Account mismatch')
    cipher = config['cipher']
    grant = unpack(cipher)
    if time.time()+90 >= grant['received_at']+int(grant['expires_in']):
        auth = os.environ['SCHWAB_CLIENT_ID']+':'+os.environ['SCHWAB_CLIENT_SECRET']
        request = Request('https://api.schwabapi.com/v1/oauth/token',
            data=urlencode(dict(grant_type='refresh_token',refresh_token=grant['refresh_token'])).encode(),
            headers={'Authorization':'Basic '+base64.b64encode(auth.encode()).decode()})
        try:
            update = read(request)
        except HTTPError as error:
            if error.code in (400, 401):
                try:
                    reason = json.loads(error.read(8192)).get('error')
                except (ValueError, AttributeError, OSError):
                    reason = None
                known = ('invalid_grant','invalid_client','invalid_request','unauthorized_client',
                         'unsupported_grant_type','invalid_scope')
                print(f"Schwab refresh rejected ({reason if reason in known else 'unspecified'}). Reconnect required.",
                      flush=True)
                sql(f"""UPDATE rankfolio.broker_connection SET reconnect_required=true
                        WHERE owner_id='{owner}' AND encrypted_credentials=decode('{cipher}','hex');""")
                try:
                    sql(f"UPDATE rankfolio.broker_connection SET reconnect_at=coalesce(reconnect_at,now()) WHERE owner_id='{owner}' AND reconnect_required AND encrypted_credentials=decode('{cipher}','hex');")
                except (OSError,subprocess.SubprocessError):pass
            raise
        update.setdefault('refresh_token',grant['refresh_token'])
        if not update['access_token'] or not update['expires_in']:
            raise ValueError('Incomplete token refresh')
        update['received_at'] = int(time.time())
        new_cipher=seal(update)
        if not sql(f"""UPDATE rankfolio.broker_connection SET encrypted_credentials=decode('{new_cipher}','hex')
                   WHERE owner_id='{owner}' AND encrypted_credentials=decode('{cipher}','hex') RETURNING 1;"""):
            raise RuntimeError('Authorization changed')
        # Optional status telemetry: a metadata failure cannot invalidate a freshly saved token.
        try:
            expiry=update['received_at']+int(update['expires_in'])
            sql(f"UPDATE rankfolio.broker_connection SET access_expires_at=to_timestamp({expiry}),last_token_refresh_at=now() WHERE owner_id='{owner}' AND encrypted_credentials=decode('{new_cipher}','hex');")
        except (OSError,ValueError,subprocess.SubprocessError):pass
        grant = update
    return EquityOrders(account,grant['access_token'])


def account_state(broker):
    _, account = read_linked_account(broker.access_token,account_hash=broker.account_hash,read=read)
    return account


def position(account,symbol):
    return sum(p['longQuantity']-p['shortQuantity'] for p in account.get('positions',[])
               if p['instrument']['symbol']==symbol)


def target(chart,signal,price,stamp):
    try:
        bars = chart(signal['symbol'],'1d','2y',int(time.time()//3600))
        series = bars['indicators']['quote'][0]
        daily = [(datetime.fromtimestamp(t,EASTERN).date(),h,l,c) for t,h,l,c in
                 zip(bars['timestamp'],series['high'],series['low'],series['close']) if h and l and c]
        plan = profit_exit_plan(float(price),stamp,signal['invalidation'],daily,daily_only=True,
            near_high=signal.get('entryRules') in ('three-frame-v1','six-frame-v1','six-frame-v2','v3-composite-1'))
    except (OSError, KeyError, TypeError, ValueError, IndexError):
        plan = None
    if not plan or plan.get('profitExitPrice') is None:
        plan = one_percent_profit_plan(float(price))
    return plan['profitExitPrice']


def reconcile(i,broker,chart,enabled):
    ident = int(i['id'])
    if not i['broker_order_id']:
        matches = broker.recovery_candidates(i,now=datetime.now(timezone.utc))
        print(f'Reservation {ident} requires review ({len(matches)} candidates)',flush=True)
        return
    order = broker.read(i['broker_order_id'])
    leg, = order['orderLegCollection']
    if (leg['instrument']['symbol'],leg['instruction'],leg['quantity'])!=(i['symbol'],i['side'],i['quantity']):
        raise ValueError('Unexpected order leg')
    qty = Decimal(str(order['filledQuantity']))
    if qty<0 or qty>i['quantity'] or qty!=int(qty):
        raise ValueError('Unexpected fill quantity')
    status = order['status']
    snapshot=dict(status=status,filled=int(qty))
    if i['side']=='BUY':
        cost=filled_cost(order,qty)
        if cost is not None:snapshot['filledCost']=str(cost)
    data = json.dumps(snapshot).encode().hex()
    sql(f"UPDATE rankfolio.routing_intent SET broker_snapshot=convert_from(decode('{data}','hex'),'UTF8')::jsonb WHERE id={ident};")
    if status not in FINAL:
        return
    if i['side']=='SELL':
        if qty:
            from sale_guard import record_sale
            record_sale(i,[order])
        if qty==i['quantity']:
            sql(f"""UPDATE rankfolio.routing_intent SET terminal_at=now() WHERE terminal_at IS NULL AND
                   (owner_id,signal_id)=(SELECT owner_id,signal_id FROM rankfolio.routing_intent WHERE id={ident});""")
        return
    if not qty:
        sql(f'UPDATE rankfolio.routing_intent SET terminal_at=now() WHERE id={ident};')
        return
    if not enabled or not i['exit_signal']:
        return
    executions = [e for a in order['orderActivityCollection'] if a['activityType']=='EXECUTION' for e in a['executionLegs']]
    if sum(e['quantity'] for e in executions)!=qty:
        raise ValueError('Incomplete executions')
    avg = sum(Decimal(str(e['price']))*Decimal(str(e['quantity'])) for e in executions)/qty
    stamp = min(datetime.fromisoformat(e['time'].replace('Z','+00:00')).timestamp() for e in executions)
    price = i['exit_signal'].get('reservedProfitExitPrice')
    # A market fill can exceed the quote used to qualify the entry.
    minimum = avg * Decimal('1.0005') / Decimal('0.9995')
    if (i['exit_signal'].get('buyOrderType') == 'MARKET' and
            (avg > Decimal(str(i['limit_price'])) or
             (i['exit_signal'].get('entryRules') in ('three-frame-v1','six-frame-v1','six-frame-v2','v3-composite-1')
              and avg != Decimal(str(i['limit_price']))))):
        price = target(chart,i['exit_signal'],avg,stamp)
    elif price is None:
        price = target(chart,i['exit_signal'],avg,stamp)
    if price is None or Decimal(str(price)) <= minimum:
        print(f'Filled buy reservation {ident} needs a qualifying profit exit',flush=True)
        return
    if position(account_state(broker),i['symbol'])<qty:
        return
    price = Decimal(limit_order(i['symbol'],'SELL',int(qty),price)['price'])
    sell = sql(f"""INSERT INTO rankfolio.routing_intent(owner_id,signal_id,symbol,side,quantity,limit_price)
            SELECT i.owner_id,signal_id,symbol,'SELL',{qty},{price} FROM rankfolio.routing_intent i
            JOIN rankfolio.trading_settings s USING(owner_id) WHERE i.id={ident} AND i.terminal_at IS NULL
            AND s.enabled_at IS NOT NULL ON CONFLICT DO NOTHING RETURNING id;""")
    if sell:
        oid = int(broker.submit(i['symbol'],'SELL',int(qty),price))
        sql(f"UPDATE rankfolio.routing_intent SET broker_order_id='{oid}' WHERE id={int(sell)};")


@lru_cache(maxsize=1)
def categories(hour):
    return {k:v.get('sector') for k,v in read('https://rankfolio.onrender.com/market.json')['stocks'].items()}


def cycle(c,broker,chart):
    owner = c['owner_id']
    working = rows(f"SELECT * FROM rankfolio.routing_intent WHERE owner_id='{owner}' AND terminal_at IS NULL ORDER BY id DESC")
    for i in working:
        if i['signal_id'].startswith('v41/'):
            from adaptive_live import manage,record
            try:manage(i,broker,int(time.time()))
            except Exception:
                record(i,'Check Schwab - reconciliation failed')
            continue
        reconcile(i,broker,chart,c['enabled_at'])
    if c.get('enabled_at') and c.get('v41_live_enabled_at'):
        from adaptive_live import enter
        try:enter(c,broker,chart,working)
        except Exception as error:print('V4.1 entry failed:',type(error).__name__,flush=True)
    if not c['enabled_at'] or (not c['versions'] and not c.get('v3_live_enabled_at') and not c.get('v4_live_enabled_at')):
        return
    signals = rows(f"""SELECT i.cohort, i.payload FROM rankfolio.routing_signal i JOIN rankfolio.trading_settings s
            ON s.owner_id='{owner}' WHERE ((CASE i.cohort WHEN 'v1-live' THEN 'V1' WHEN 'live' THEN 'V2' END) = ANY(s.versions)
            OR (i.cohort='v4-live' AND s.v4_live_enabled_at IS NOT NULL
                AND i.payload->>'ownerId'=s.owner_id AND i.payload->>'entryRules'='v4-precision-1'
                AND i.published_at>s.v4_live_enabled_at AND i.published_at>now()-interval '3 minutes'
                AND to_timestamp((i.payload->>'detected')::bigint)>now()-interval '3 minutes')
            OR (i.cohort='v3-live' AND s.v3_live_enabled_at IS NOT NULL
                AND i.payload->>'ownerId'=s.owner_id AND i.payload->>'entryRules'='v3-composite-1'
                AND i.published_at>s.v3_live_enabled_at AND i.published_at>now()-interval '3 minutes'))
            AND i.published_at>s.enabled_at
            AND published_at BETWEEN now()-interval '15 minutes' AND now() ORDER BY i.published_at, CASE i.cohort WHEN 'v1-live' THEN 1 WHEN 'live' THEN 2 WHEN 'v3-live' THEN 3 ELSE 4 END, i.signal_id""")
    active_symbols = {order['symbol'] for order in working}
    remaining = None
    cash_remaining = None
    portfolio_enabled=c.get('portfolio_risk_enabled') is not False
    for row in signals:
        signal = row['payload']
        symbol = signal['symbol']
        if symbol in active_symbols:
            continue
        sector = signal.get('sector')
        if symbol not in c['symbols']:
            sector = sector or categories(int(time.time()//3600)).get(symbol)
            if sector not in c['sectors']:
                continue
        now = int(time.time())
        meta = chart(symbol,'1m','1d',now//15)['meta']
        regular = meta['currentTradingPeriod']['regular']
        if not (regular['start']<=now<regular['end'] and 0<=now-meta['regularMarketTime']<=90):
            continue
        if row['cohort']=='v4-live':
            from v4_schwab import current_ask
            from schwab_live_view import provider
            get=provider(broker.access_token)
            ask=current_ask(get,symbol,signal)
            if not ask or ask>signal['reference']:continue
            price=Decimal(str(ask))
        elif row['cohort']=='v3-live':
            from v3_forward import quote_score
            from schwab_live_view import provider
            key=symbol.replace('-','/')
            get=provider(broker.access_token)
            quote=get('/marketdata/v1/quotes',{'symbols':key,'fields':'quote'}).get(key) or {}
            verified=quote_score(quote,time.time(),signal['baseScore'])
            if not verified or verified[0]<75:
                continue
            price=Decimal(limit_order(symbol,'BUY',1,verified[1])['price'])
        else:
            price = Decimal(limit_order(symbol,'BUY',1,meta['regularMarketPrice'])['price'])
        if portfolio_enabled:
            # The final fresh Schwab ask sets the executable price and size below.
            qty=1
        else:
            qty = entry_quantity(c,price,False)
        account = account_state(broker)
        balances = account['currentBalances']
        cash = Decimal(str(balances.get('buyingPower',balances.get('cashAvailableForTrading',0))))
        remaining = cash if remaining is None else min(remaining,cash)
        available_cash=cash_only(balances)
        cash_remaining=available_cash if cash_remaining is None else min(cash_remaining,available_cash)
        if qty<1 or price*qty>remaining or position(account,symbol):
            continue
        exit_price = signal['profitExitPrice'] if row['cohort']=='v4-live' else target(chart,signal,price,now)
        if exit_price is None:
            continue
        if row['cohort']=='v3-live':
            # Recheck the current quote immediately before the atomic reservation.
            quote=get('/marketdata/v1/quotes',{'symbols':key,'fields':'quote'}).get(key) or {}
            verified=quote_score(quote,time.time(),signal['baseScore'])
            if not verified or verified[0]<75 or Decimal(str(verified[1]))>price:
                continue
        if row['cohort']=='v4-live':
            ask=current_ask(get,symbol,signal)
            if not ask or Decimal(str(ask))>price:continue
        # Independent last-mile check using a fresh Schwab quote, not the
        # scanner's trigger price. Never changes existing orders or exits.
        from schwab_live_view import provider
        from v3_forward import quote_score
        key=symbol.replace('-','/')
        data=provider(broker.access_token)('/marketdata/v1/quotes',{'symbols':key,'fields':'quote'}).get(key) or {}
        stamp=time.time()
        verified=quote_score(data,stamp,0)
        version={'v1-live':'V1','live':'V2','v3-live':'V3','v4-live':'V4'}[row['cohort']]
        if (not verified or not entry_gate(chart,symbol,max(float(price),verified[1],data['quote']['lastPrice']),stamp,signal,version)
                or time.time()-verified[2]/1000>120):
            print(f'RankFolio ATH guard blocked {symbol} {version}: record-high grade or quote verification',flush=True)
            continue
        if portfolio_enabled:
            # A market buy cannot guarantee the maximum committed dollar amount.
            # Use a marketable DAY limit at the verified ask, never above it.
            # Keep the V3/V4 entry-price qualification; never chase above it.
            if row['cohort'] in ('v3-live','v4-live') and Decimal(str(verified[1]))>price:continue
            price=Decimal(limit_order(symbol,'BUY',1,verified[1])['price'])
            qty=entry_quantity(c,price,True)
            if qty<1 or price*qty>min(cash_remaining,remaining):
                print('Portfolio entry blocked: insufficient verified cash or per-trade allowance',flush=True)
                continue
            exit_price=signal['profitExitPrice'] if row['cohort']=='v4-live' else target(chart,signal,price,int(stamp))
            if exit_price is None or Decimal(str(exit_price))<=price:continue
        if submit_selected_entry(owner,signal['id'],row['cohort'],symbol,sector,qty,price,broker,exit_price,ath_verified=True,portfolio_enabled=portfolio_enabled,portfolio_cash=available_cash if portfolio_enabled else None):
            remaining -= price*qty
            cash_remaining -= price*qty
            active_symbols.add(symbol)


def run(chart):
    print('Scanner order worker started',flush=True)
    while True:
        READY.clear()
        try:
            configs = rows("""SELECT s.*,b.owner_id,encode(encrypted_account_hash,'hex') account,
                encode(encrypted_credentials,'hex') cipher,
                (b.last_account_read IS NULL OR b.last_account_read < now()-interval '5 minutes') verify_account
                FROM rankfolio.broker_connection b
                LEFT JOIN rankfolio.trading_settings s USING(owner_id) WHERE NOT reconnect_required
                AND (enabled_at IS NOT NULL OR EXISTS(SELECT 1 FROM rankfolio.routing_intent i
                    WHERE i.owner_id=b.owner_id AND terminal_at IS NULL))""")
            for config in configs:
                try:
                    broker = broker_for(config)
                    if config['verify_account']:
                        account_state(broker)
                        sql(f"""UPDATE rankfolio.broker_connection SET last_account_read=now()
                                WHERE owner_id='{config['owner_id']}' AND NOT reconnect_required;""")
                    cycle(config,broker,chart)
                except HTTPError as error:
                    endpoint = urlsplit(error.url)
                    service = {
                        'api.schwabapi.com': 'Schwab',
                        'rankfolio.onrender.com': 'RankFolio catalog',
                        'query1.finance.yahoo.com': 'Yahoo Finance',
                    }.get(endpoint.hostname, 'external service')
                    if endpoint.path == '/v1/oauth/token':
                        service = 'Schwab token refresh'
                    detail = (account_http_detail(error)
                              if endpoint.hostname == 'api.schwabapi.com' and '/accounts' in endpoint.path
                              else f'{service} HTTP {error.code}')
                    print(f'Account routing cycle failed: {detail}',flush=True)
                except Exception as error:
                    print(f'Account routing cycle failed: {type(error).__name__}',flush=True)
        except Exception as error:
            print(f'Worker polling failed: {type(error).__name__}',flush=True)
        READY.wait(30)




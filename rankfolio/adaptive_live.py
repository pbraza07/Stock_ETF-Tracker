"""V4.1 is independently opt-in. Its orders never use the legacy single-leg exit."""
import json, re, time
from datetime import datetime
from decimal import Decimal
from urllib.request import Request
from broker_settings import sql
from sale_guard import allow_entry, record_sale
from routing_profit import EASTERN
from schwab_orders import limit_order
from v2_risk import cash_only, entry_quantity, reservation_clause, owner_lock
from adaptive_paper import eligible, prices, FEED, adaptive_entry_gate
from schwab_live_view import provider
from order_worker import account_state, position, categories, read

FINAL={'FILLED','CANCELED','EXPIRED','REJECTED'}
RULE='adaptive-bracket-1'

def bracket(symbol,qty,price,vol):
    if not 0<vol<1 or price<1:raise ValueError('Invalid risk inputs')
    buy=limit_order(symbol,'BUY',qty,price)
    limit=Decimal(buy['price'])
    risk=max(Decimal('.01'),round(limit*Decimal(str(min(.025,max(.006,vol*.75)))),2))
    target=limit_order(symbol,'SELL',qty,limit+2*risk)
    trail=limit_order(symbol,'SELL',qty,limit)
    del trail['price']
    trail.update(orderType='TRAILING_STOP',stopPriceLinkBasis='BID',
                 stopPriceLinkType='VALUE',stopPriceOffset=float(risk),stopType='STANDARD')
    buy.update(orderStrategyType='TRIGGER',childOrderStrategies=[
        dict(orderStrategyType='OCO',childOrderStrategies=[target,trail])])
    return buy

def submit(broker,body):
    request=Request(broker.url,data=json.dumps(body).encode(),method='POST',
        headers={**broker.headers,'Content-Type':'application/json'})
    with broker.open(request,timeout=12) as response:
        loc=response.headers.get('Location','')
        if response.status==201 and re.fullmatch(re.escape(broker.url)+r'/[0-9]+',loc):
            return loc.rsplit('/',1)[1]
    raise RuntimeError('Unknown order acceptance. Do not retry')

def cancel(broker,oid):
    if not str(oid).isdigit():raise ValueError('Missing ID')
    with broker.open(Request(broker.url+'/'+str(oid),headers=broker.headers,method='DELETE'),timeout=10) as r:
        if r.status not in (200,202,204):raise RuntimeError('Cancel unconfirmed')

def check(order,symbol,side,qty):
    leg,=order['orderLegCollection']
    n=order['filledQuantity']
    if (leg['instrument']['symbol']!=symbol or leg['instruction']!=side or
        leg['quantity']!=qty or not 0<=n<=qty or int(n)!=n or
        (order['status']=='FILLED' and n!=qty)):
        raise ValueError('Unexpected fill')
    return int(n)

def record(i,status,done=False):
    sql(f"""UPDATE rankfolio.routing_intent SET broker_snapshot=jsonb_build_object('status','{status}'::text),
        terminal_at={'now()' if done else 'NULL'} WHERE id={int(i['id'])} AND terminal_at IS NULL;""")

def manage(i,broker,now):
    symbol=i['symbol'];qty=i['quantity'];plan=i['exit_signal']
    if not i['broker_order_id']:return record(i,'Check Schwab - order ID missing')
    order=broker.read(i['broker_order_id'])
    filled=check(order,symbol,'BUY',qty)
    due=now>=plan['close']-300
    if order['status'] not in FINAL:
        if filled or due or now>plan['expires']:
            if order.get('cancelable'):cancel(broker,i['broker_order_id'])
            return record(i,'Entry cancellation pending')
        return record(i,'Entry pending')
    if not filled:return record(i,'No fill',True)
    groups=order.get('childOrderStrategies',[])
    if len(groups)!=1 or groups[0].get('orderStrategyType')!='OCO':
        return record(i,'Check Schwab - missing exit group')
    group=groups[0]
    legs=group.get('childOrderStrategies',[])
    if len(legs)!=2 or {x['orderType'] for x in legs}!={'LIMIT','TRAILING_STOP'}:
        return record(i,'Check Schwab - missing exit leg')
    sold=sum(check(x,symbol,'SELL',qty) for x in legs)
    if sold:record_sale(i,legs)
    if sold>filled:raise ValueError('Excess fill')
    pending=[x for x in legs if x['status'] not in FINAL]
    if pending:
        if now>=plan['close']:return record(i,'Check Schwab - session ended with pending exits')
        if due or filled<qty or sold or any(x['status'] in FINAL for x in legs):
            if group.get('cancelable') and group.get('orderId'):
                cancel(broker,group['orderId'])
            else:
                for x in pending:
                    if x.get('cancelable'):
                        cancel(broker,x['orderId'])
                        break
            return record(i,'Waiting for linked exits to settle')
        return record(i,'Linked exits working' if all(x['status']=='WORKING' for x in legs) else 'Verify linked exits')
    left=filled-sold
    if not left:return record(i,'Closed',True)
    # Only sell residual shares after both exits are terminal; never sell overnight on stale state.
    oid=plan.get('closeOrder')
    if oid:
        closing=broker.read(oid)
        count=check(closing,symbol,'SELL',plan['closeQty'])
        if count:record_sale(i,[closing])
        if closing['status'] in FINAL:
            return record(i,'Closed' if count==left else 'Check Schwab - residual shares',count==left)
        return record(i,'Closing order pending')
    if plan.get('closing'):return record(i,'Check Schwab - uncertain close')
    if now>=plan['close'] or position(account_state(broker),symbol)!=left:
        return record(i,'Check Schwab - position or session changed')
    # Also flatten a partial buy or rejected protection while the session is open.
    sell=limit_order(symbol,'SELL',left,1)
    sell.pop('price')
    sell.update(orderType='MARKET',duration='DAY')
    ident=int(i['id'])
    if not sql(f"""UPDATE rankfolio.routing_intent SET exit_signal=exit_signal||
        jsonb_build_object('closing',true,'closeQty',{left})
        WHERE id={ident} AND terminal_at IS NULL AND NOT (exit_signal ? 'closing') RETURNING id;"""):return
    oid=submit(broker,sell)
    sql(f"""UPDATE rankfolio.routing_intent SET exit_signal=exit_signal||
        jsonb_build_object('closeOrder','{oid}'::text) WHERE id={ident};""")

def enter(c,broker,chart,working):
    now=int(time.time())
    if not c.get('enabled_at') or not c.get('v41_live_enabled_at'):return
    if now%900>=120:return
    session=chart('SPY','1m','1d',now//60)['meta']['currentTradingPeriod']['regular']
    if not session['start']+900<=now<session['end']-900:return
    feed=read(FEED+'?slot='+str(now//900))
    if not eligible(feed,session,now):return
    owner=c['owner_id']
    portfolio_enabled=c.get('portfolio_risk_enabled') is not False
    if not re.fullmatch('[0-9a-f]{64}',owner):raise ValueError('Owner')
    day=datetime.fromtimestamp(now,EASTERN).date().isoformat()
    active={i['symbol'] for i in working}
    if any(i['side']=='BUY' and (not i['broker_order_id'] or
           (i['signal_id'].startswith('v41/') and (i.get('broker_snapshot') or {}).get('status')!='Linked exits working'))
           for i in working):return
    for item in feed['latest']['picks'][:10]:
        s=item['symbol']
        if (s in active or not re.fullmatch('[A-Z][A-Z0-9.]{0,12}',s)
            or item['probability']<55 or item['expected']<.30 or item['weight']<=0):continue
        sector=categories(now//3600).get(s)
        if s not in c['symbols'] and sector not in c['sectors']:continue
        account=account_state(broker)
        if position(account,s):continue
        if not allow_entry(owner,s,broker):continue
        data=provider(broker.access_token)('/marketdata/v1/quotes',dict(symbols=s,fields='quote')).get(s,{})
        pair=prices(data,time.time())
        if not pair:continue
        bid,ask=pair
        if ask<1 or (ask-bid)/ask>.0025 or data['quote'].get('netChange',0)<=0 or data['quote']['lastPrice']<bid:continue
        if not adaptive_entry_gate(chart,s,max(ask,data['quote']['lastPrice']),time.time()):
            print(f'RankFolio ATH guard blocked {s} V4.1',flush=True);continue
        price=Decimal(limit_order(s,'BUY',1,ask)['price'])
        qty=entry_quantity(c,price,portfolio_enabled)
        bal=account['currentBalances']
        cash=cash_only(bal) if portfolio_enabled else Decimal(str(bal.get('cashAvailableForTrading',0)))
        if qty<1 or price*qty>cash:continue
        body=bracket(s,qty,price,item['dailyVol'])
        start=now//900*900
        if not start<=time.time()<start+120:return
        payload=json.dumps(dict(rule=RULE,close=int(session['end']),expires=start+180,
            sector=sector,order=body,buyOrderType='LIMIT')).encode().hex()
        # Same unique active-symbol index as V1-V4. Recheck settings inside reservation.
        risk_clause=reservation_clause("cfg",qty,price,portfolio_enabled,cash)
        rid=sql(f"""{owner_lock(owner)} WITH cfg AS (SELECT * FROM rankfolio.trading_settings WHERE owner_id='{owner}' FOR UPDATE),
            p AS (SELECT convert_from(decode('{payload}','hex'),'UTF8')::jsonb AS plan)
            INSERT INTO rankfolio.routing_intent(owner_id,signal_id,symbol,side,quantity,limit_price,exit_signal)
            SELECT cfg.owner_id,'v41/{day}/{s}','{s}','BUY',{qty},{price},plan FROM cfg
            JOIN rankfolio.broker_connection b USING(owner_id) CROSS JOIN p
            WHERE NOT EXISTS (SELECT 1 FROM rankfolio.sale_days sd WHERE sd.owner_id=cfg.owner_id AND sd.ticker=translate('{s}','-/','..') AND sd.sold_on=(now() AT TIME ZONE 'America/New_York')::date)
            AND (now() AT TIME ZONE 'America/New_York')::date='{day}' AND NOT b.reconnect_required AND cfg.enabled_at<to_timestamp({start})
            AND cfg.v41_live_enabled_at<to_timestamp({start})
            AND now() BETWEEN to_timestamp({start}) AND to_timestamp({start+120})
            AND ('{s}'=ANY(cfg.symbols) OR plan->>'sector'=ANY(cfg.sectors))
            {risk_clause}
            ON CONFLICT DO NOTHING RETURNING id; COMMIT;""")
        if not rid:continue
        oid=submit(broker,body)
        sql(f"UPDATE rankfolio.routing_intent SET broker_order_id='{oid}' WHERE id={int(rid)};")
        return


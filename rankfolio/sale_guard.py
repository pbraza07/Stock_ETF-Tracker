"""Read-only Schwab verification and durable per-account equity sale days."""
from datetime import datetime,timezone,timedelta
import re,time
from math import isfinite
from urllib.parse import urlencode
from urllib.request import Request
from routing_profit import EASTERN
from broker_settings import sql


def key(s):
    return s.upper().replace('/','.').replace('-','.')


def eastern_date(stamp):
    dt=datetime.fromisoformat(stamp.replace('Z','+00:00'))
    if dt.tzinfo is None:raise ValueError('Missing fill timezone')
    return dt.astimezone(EASTERN).date()


def fills_today(order,day):
    sold=set()
    legs=[x for x in order.get('orderLegCollection') or [] if x.get('instruction') in ('SELL','SELL_TO_CLOSE')
          and x['instrument'].get('assetType','EQUITY')=='EQUITY']
    if legs:
        executions=[x for a in order.get('orderActivityCollection') or [] if a.get('activityType')=='EXECUTION'
                    for x in a.get('executionLegs') or [] if (x.get('quantity') or 0)>0 and (x.get('price') or 0)>0]
        qty=order.get('filledQuantity') or 0
        if any(eastern_date(x['time'])==day for x in executions) or (
            (qty>sum(x['quantity'] for x in executions) or (not executions and order.get('status')=='FILLED'))
            and (not order.get('closeTime') or eastern_date(order['closeTime'])==day)):
            sold.update(key(x['instrument']['symbol']) for x in legs)
    for field in ('childOrderStrategies','replacedByOrderCollection'):
        for child in order.get(field) or []:sold.update(fills_today(child,day))
    return sold


def broker_sales(broker,now):
    from order_worker import read
    start=now.replace(hour=0,minute=0,second=0,microsecond=0)
    fmt=lambda x:x.astimezone(timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z')
    def fetch(url,params,cap):
        data=read(Request(url+'?'+urlencode(params),headers=broker.headers))
        if not isinstance(data,list) or len(data)>=cap:raise ValueError('Incomplete Schwab history')
        return data
    sold=set()
    # Transactions cover standing sell orders submitted before today.
    trades=fetch(broker.url.rsplit('/',1)[0]+'/transactions',
                 dict(startDate=fmt(start),endDate=fmt(now),types='TRADE'),3000)
    for trade in trades:
        if trade.get('status') in ('CANCELED','CANCELLED','INVALID'):continue
        if eastern_date(trade['time'])!=now.date():continue
        for item in trade['transferItems']:
            instrument=item['instrument']
            if instrument.get('assetType')!='EQUITY':continue
            amount=float(item['amount'])
            if not isfinite(amount):raise ValueError('Invalid shares')
            if amount<0 or item.get('positionEffect')=='CLOSING':
                sold.add(key(instrument['symbol']))
    # Include older standing orders as fills can precede transaction posting.
    orders=fetch(broker.url,dict(fromEnteredTime=fmt(start-timedelta(days=30)),toEnteredTime=fmt(now),maxResults=1000),1000)
    for order in orders:sold.update(fills_today(order,now.date()))
    return sold


def allow_entry(owner,symbol,broker):
    if not re.fullmatch('[a-f0-9]{64}',owner) or not re.fullmatch('[A-Z0-9.]{1,15}',key(symbol)):return False
    try:
        now=datetime.fromtimestamp(time.time(),EASTERN)
        day=now.date().isoformat()
        if sql(f"SELECT 1 FROM rankfolio.sale_days WHERE owner_id='{owner}' AND ticker='{key(symbol)}' AND sold_on='{day}';"):
            return False
        sold=broker_sales(broker,now)
        if sold:
            values=','.join(f"('{owner}','{s}','{day}')" for s in sorted(sold) if re.fullmatch('[A-Z0-9.]{1,15}',s))
            if values:sql('INSERT INTO rankfolio.sale_days(owner_id,ticker,sold_on) VALUES '+values+' ON CONFLICT DO NOTHING;')
        return key(symbol) not in sold and datetime.fromtimestamp(time.time(),EASTERN).date()==now.date()
    except Exception as error:
        print('Buy paused: Schwab sell history unavailable',type(error).__name__,flush=True)
        return False


def record_sale(intent,orders):
    # Persist before freeing the symbol reservation, including standing and nested orders.
    day=datetime.now(EASTERN).date()
    if any(key(intent['symbol']) in fills_today(x,day) for x in orders):
        sql(f"""INSERT INTO rankfolio.sale_days(owner_id,ticker,sold_on)
            SELECT owner_id,translate(symbol,'-/','..'),'{day}' FROM rankfolio.routing_intent
            WHERE id={int(intent['id'])} ON CONFLICT DO NOTHING;""")

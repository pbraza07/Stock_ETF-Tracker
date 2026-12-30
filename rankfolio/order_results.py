"""Read-only accounting for linked long equity round trips."""
from datetime import datetime,timezone,timedelta
from decimal import Decimal,InvalidOperation,ROUND_HALF_UP
from urllib.parse import quote


def stamp(value):
    dt=datetime.fromisoformat(value.replace('Z','+00:00'))
    if dt.tzinfo is None:raise ValueError('Missing timezone')
    return dt.timestamp()


def dec(v):
    n=Decimal(str(v))
    if not n.is_finite():raise ValueError('Invalid amount')
    return n


def executions(order):
    rows=[]
    for a in order.get('orderActivityCollection') or []:
        if a.get('activityType')!='EXECUTION':continue
        for leg in a.get('executionLegs') or []:
            try:
                if dec(leg['price'])<=0 or dec(leg['quantity'])<=0:continue
                stamp(leg['time'])
                rows.append(dict(at=leg['time'],price=leg['price'],quantity=leg['quantity'],legId=leg.get('legId')))
            except (KeyError,TypeError,ValueError,AttributeError,InvalidOperation):continue
    return sorted(rows,key=lambda f:stamp(f['at']))


def transactions(get,account_hash,start=None,end=None):
    end=end or datetime.now(timezone.utc)
    fmt=lambda d:d.isoformat(timespec='seconds').replace('+00:00','Z')
    rows=get('/trader/v1/accounts/'+quote(account_hash,safe='')+'/transactions',
        dict(startDate=fmt(start or end-timedelta(days=7)),endDate=fmt(end),types='TRADE'))
    result={}
    for t in rows:
        if t.get('type')=='TRADE' and t.get('status')=='VALID' and t.get('orderId'):
            result.setdefault(str(t['orderId']),[]).append(t)
    return result


def cash(orders,tx):
    total=Decimal(0)
    seen=set()
    for o in orders:
        side=o['legs'][0]['side']
        quantity=amount=Decimal(0)
        for t in tx.get(o['orderId'],[]):
            uid=t['activityId']
            if not uid or uid in seen:return None
            seen.add(uid)
            items=[i for i in t['transferItems'] if i['instrument'].get('assetType')=='EQUITY']
            if len(items)!=1 or items[0]['instrument']['symbol']!=o['legs'][0]['symbol']:return None
            n=abs(dec(items[0]['amount']))
            quantity+=n
            amount+=n*dec(items[0]['price'])
            net=dec(t['netAmount'])
            if (side=='BUY' and net>=0) or (side=='SELL' and net<=0):return None
            total+=net
        if quantity!=dec(o['filled']) or abs(amount-value(o))>Decimal('.01'):return None
    return total


def value(o):
    return sum(dec(f['price'])*dec(f['quantity']) for f in o['fills'])


def dollars(n):
    return float(n.quantize(Decimal('.01'),rounding=ROUND_HALF_UP))


def summarize(group,tx):
    buys=[o for o in group if o['legs'][0]['side']=='BUY' and o['fills']]
    if not buys:return
    entry=min((f['at'] for o in buys for f in o['fills']),key=stamp)
    for o in group:o['entryFill']=entry
    active=[]
    for o in group:
        if dec(o['filled'])!=sum(dec(f['quantity']) for f in o['fills']):return
        if o['fills']:
            if not o['orderId'] or o['status'] not in ('FILLED','CANCELED','REPLACED','EXPIRED'):return
            active.append(o)
    sells=[o for o in active if o['legs'][0]['side']=='SELL']
    targets=[f['at'] for o in sells for f in o['fills'] if o['type']=='LIMIT' and not o.get('inferredExit')
             and o.get('limit') and dec(f['price'])>=dec(o['limit'])>0]
    if targets:
        for o in active:o['targetFill']=min(targets,key=stamp)
    qty=sum(dec(o['filled']) for o in buys)
    if not sells or qty!=sum(dec(o['filled']) for o in sells):return
    if any(o['status'] not in ('FILLED','CANCELED','REPLACED','EXPIRED','REJECTED') for o in group if o['legs'][0]['side']=='BUY'):return
    fills=[(o,f) for o in sells for f in o['fills']]
    if min(stamp(f['at']) for _,f in fills)<max(stamp(f['at']) for o in buys for f in o['fills']):return
    closed=max((f['at'] for _,f in fills),key=stamp)
    cost=sum(map(value,buys))
    proceeds=sum(map(value,sells))
    gross=proceeds-cost
    try:
        net=cash(active,tx)
        net_cost=-cash(buys,tx) if net is not None else None
    except (ValueError,InvalidOperation,KeyError,TypeError,AttributeError):
        net=net_cost=None
    details=dict(entryFill=entry,targetFill=min(targets,key=stamp) if targets else None,
                 exitFill=closed,gross=dollars(gross),net=dollars(net) if net is not None else None,
                 grossCost=dollars(cost),netCost=dollars(net_cost) if net_cost is not None and net_cost>0 else None,
                 grossPct=float(100*gross/cost) if cost>0 else None,
                 netPct=float(100*net/net_cost) if net_cost is not None and net_cost>0 else None)
    for o in active:o.update(details)
    return dict(**details,symbol=buys[0]['legs'][0]['symbol'],strategy=buys[0]['strategy'],
                reconciledManual=any(o.get('inferredExit') for o in sells),shares=float(qty),entryPrice=float(cost/qty),exitPrice=float(proceeds/qty),
                buyIds=[o['orderId'] for o in buys],sellIds=[o['orderId'] for o in sells])


def reconcile_history(history,tx):
    """Report-only attribution: never write routing state or submit orders.

    Recover missing manual exits only when the complete observed symbol history
    has one outstanding linked entry, exact quantities, and verified Schwab
    cash transactions. Ambiguous or partial positions remain visible as pending.
    """
    groups={}
    for o in history:
        if len(o.get('legs',[]))!=1 or not o.get('entryOrderId'):continue
        groups.setdefault((o['entryOrderId'],o['legs'][0]['symbol']),[]).append(o)
    pending=[]
    final=('FILLED','CANCELED','REPLACED','EXPIRED','REJECTED')
    for (entry,symbol),group in groups.items():
        buys=[o for o in group if o['legs'][0]['side']=='BUY' and o.get('fills')]
        if not buys:continue
        try:
            if any(o.get('status') not in final or dec(o['filled'])!=sum(dec(f['quantity']) for f in o['fills']) for o in buys):
                raise ValueError('Entry fills incomplete')
            quantity=sum(dec(o['filled']) for o in buys)
            linked=[o for o in group if o['legs'][0]['side']=='SELL' and o.get('fills')]
            remaining=quantity-sum(dec(o['filled']) for o in linked)
            if remaining==0:
                if not summarize(group,tx):
                    pending.append(dict(symbol=symbol,entryOrderId=entry,reason='Closing fills need verification'))
                continue
            if remaining<0:
                pending.append(dict(symbol=symbol,entryOrderId=entry,reason='Sell quantity exceeds linked entry'))
                continue
            latest=max(stamp(f['at']) for o in buys for f in o['fills'])
            # Other executed purchases make a manual sale's lot ambiguous.
            other_buys=[o for o in history if len(o.get('legs',[]))==1 and
                o['legs'][0]['symbol']==symbol and o['legs'][0]['side']=='BUY' and
                o.get('fills') and o not in buys]
            candidates=[o for o in history if len(o.get('legs',[]))==1 and
                o['legs'][0]['symbol']==symbol and o['legs'][0]['side']=='SELL' and
                not o.get('entryOrderId') and o.get('fills') and
                min(stamp(f['at']) for f in o['fills'])>=latest]
            if candidates and not other_buys and all(o.get('status') in final for o in candidates):
                if sum(dec(o['filled']) for o in candidates)==remaining and all(
                    dec(o['filled'])==sum(dec(f['quantity']) for f in o['fills']) for o in candidates):
                    entire=buys+linked+candidates
                    if cash(entire,tx) is not None:
                        for o in candidates:
                            o.update(entryOrderId=entry,strategy=buys[0]['strategy'],rankfolio=True,
                                inferredExit=True,description=f"{buys[0]['strategy'] or 'Unknown'} · Reconciled manual exit · {symbol}")
                        continue
            if candidates:
                pending.append(dict(symbol=symbol,entryOrderId=entry,reason='Unlinked sell execution; attribution or quantity needs verification'))
            elif linked:
                pending.append(dict(symbol=symbol,entryOrderId=entry,reason='Partial close or missing sell execution'))
            else:
                pending.append(dict(symbol=symbol,entryOrderId=entry,reason='Open or closing execution not yet matched'))
        except (ValueError,InvalidOperation,KeyError,TypeError,AttributeError):
            pending.append(dict(symbol=symbol,entryOrderId=entry,reason='Execution details need verification'))
    return pending


def completed(history,tx):
    groups={}
    for o in history:
        if len(o['legs'])!=1:continue
        leg=o['legs'][0]
        if leg['side']=='BUY' and o['fills']:o['entryFill']=o['fills'][0]['at']
        if o.get('entryOrderId'):
            groups.setdefault((o['entryOrderId'],leg['symbol']),[]).append(o)
    results=[]
    for group in groups.values():
        try:row=summarize(group,tx)
        except (ValueError,InvalidOperation,KeyError,TypeError,AttributeError):continue
        if row:results.append(row)
    return sorted(results,key=lambda r:stamp(r['exitFill']),reverse=True)



"""Private V4.1 dry run. No broker submit method or live inbox writes."""
import json, re, time
from datetime import datetime
from decimal import Decimal
from broker_settings import sql
from order_worker import read, rows, quote_grant
from routing_profit import EASTERN
from schwab_live_view import provider
from schwab_orders import market_buy_order, limit_order
from v3_forward import quote_score, encoded, FEED as SCORE_FEED
from ath_guard import prior_high,permitted,current_grade

FEED='https://raw.githubusercontent.com/pbraza07/Stock_ETF-Tracker/rankfolio-adaptive/adaptive.json'

def eligible(feed,session,now):
    window=feed.get('window',{})
    return (feed.get('missing')==[] and feed.get('last')==feed['latest']['date']
            and window.get('start')==session['start'] and window.get('end')==session['end']
            and 0<=now-feed['asOf']<5*86400
            and session['start']+900<=now<session['end']-900)

def prices(data,now):
    q=quote_score(data,now,0)
    if not q or not 0<=now-q[2]/1000<=30:return
    return data['quote']['bidPrice'],q[1]

def adaptive_entry_gate(chart,symbol,price,now):
    day=datetime.fromtimestamp(now,EASTERN).date()
    high=prior_high(chart,symbol,day)
    if permitted(price,high,None):return True
    try:
        readings=read(SCORE_FEED+'?minute='+str(int(now//60))).get(symbol,{})
        return permitted(price,high,current_grade(readings,now))
    except (OSError,KeyError,TypeError,ValueError):return False

def advance(state,cfg,session,feed,catalog,quotes,now,entry_guard=None):
    if not session['start']<=now<session['end']:return
    slot=now//900
    day=datetime.fromtimestamp(now,EASTERN).date().isoformat()
    positions=state.setdefault('positions',{})
    if state.get('day')!=day:state.update(day=day,entered=[],watch=[],slot=-1)
    fresh={}
    for key,data in quotes.items():
        pair=prices(data,now)
        if pair:fresh[key.replace('/','-')]=pair
    for s,p in list(positions.items()):
        if s not in fresh:continue
        bid=fresh[s][0]
        p.update(mark=bid,marked=now)
        p['stop']=max(p['stop'],round(bid-p['risk'],4))
        cause='target' if bid>=p['target'] else 'trailing stop' if bid<=p['stop'] else 'session exit' if now>=session['end']-300 or p['day']!=day else None
        if cause:
            pnl=(bid*.999-p['entry']*1.001)*p['qty']
            state['realized']=round(state.get('realized',0)+pnl,4)
            state['closed']=state.get('closed',0)+1
            state['wins']=state.get('wins',0)+int(pnl>0)
            state['recent']=([dict(symbol=s,entry=p['entry'],quantity=p['qty'],exit=bid,reason=cause,
                net=round(pnl,2),at=now)]+state.get('recent',[]))[:30]
            state['entered'].append(s)
            del positions[s]
    state['checked']=now
    if state['slot']==slot or not cfg['paper']:return
    if not eligible(feed,session,now):
        state.update(slot=slot,status='Waiting for a current session and eligible entry window',watch=[])
        return
    picks=feed['latest']['picks']
    state.update(slot=slot,scan=now,status='Paper scan complete',watch=[])
    for candidate in picks[:10]:
        s=candidate['symbol']
        if not re.fullmatch('[A-Z][A-Z0-9.-]{0,12}',s):continue
        def record(reason):
            state['watch'].append(dict(symbol=s,reason=reason))
        if s.replace('-','.') in cfg.get('sold_today',[]):
            record('Sold today');continue
        if s in positions or s in state['entered']:
            record('Already tracked today');continue
        if s not in cfg['symbols'] and catalog.get(s,{}).get('sector') not in cfg['sectors']:
            record('Outside filters');continue
        if s not in fresh:
            record('Missing or delayed quote');continue
        bid,ask=fresh[s]
        raw=quotes[s.replace('-','/')]['quote']
        if (ask-bid)/ask>.0025 or raw.get('netChange',0)<=0 or raw['lastPrice']<bid:
            record('Spread or momentum');continue
        if entry_guard is None or not entry_guard(s,max(ask,raw['lastPrice']),now):
            record('All-time-high technical grade not verified above 85');continue
        qty=cfg['shares'] if cfg['sizing_mode']=='shares' else int(Decimal(str(cfg['dollars']))//Decimal(str(ask)))
        if qty<1 or len(positions)>=10:
            record('Sizing or capacity');continue
        risk=ask*min(.025,max(.006,candidate['dailyVol']*.75))
        buy=market_buy_order(s,qty)
        sell=limit_order(s,'SELL',qty,ask+2*risk)
        positions[s]=dict(entry=ask,qty=qty,day=day,at=now,target=float(sell['price']),
            stop=round(ask-risk,4),risk=risk,mark=bid,marked=now,buy=buy,profit=sell)
        state['entered'].append(s)
        record('Simulated at ask')

def tick(cfg,session,feed,catalog,now,chart):
    owner=cfg['owner_id']
    if not re.fullmatch('[a-f0-9]{64}',owner):return
    state=cfg['state']
    symbols=set(state.get('positions',{}))
    due=cfg['paper'] and state.get('slot')!=now//900
    if due and eligible(feed,session,now):
        symbols.update(x['symbol'] for x in feed['latest']['picks'][:10] if re.fullmatch('[A-Z][A-Z0-9.-]{0,12}',x['symbol']))
    if not symbols and not due:return
    quotes={}
    if symbols:
        _,token=quote_grant(owner)
        quotes=provider(token)('/marketdata/v1/quotes',dict(symbols=','.join(sorted(x.replace('-','/') for x in symbols)),fields='quote'))
    now=int(time.time())
    if now//900!=cfg['bucket']:return
    advance(state,cfg,session,feed,catalog,quotes,now,lambda s,p,t:adaptive_entry_gate(chart,s,p,t))
    # Optimistic revision check prevents concurrent workers overwriting a fill.
    payload=encoded(state)
    revision=int(cfg['revision'])
    sql(f"""INSERT INTO rankfolio.adaptive_book AS book(owner_id,revision,state)
        SELECT owner_id,{revision+1},convert_from(decode('{payload}','hex'),'UTF8')::jsonb
        FROM rankfolio.trading_settings WHERE owner_id='{owner}' AND v41_sim={bool(cfg['paper'])}
        ON CONFLICT(owner_id) DO UPDATE SET state=excluded.state,revision=excluded.revision
        WHERE book.revision={revision};""")

def run(chart):
    cache=-1
    while True:
        try:
            now=int(time.time())
            local=datetime.fromtimestamp(now,EASTERN)
            if local.weekday()<5 and 9<=local.hour<16:
                configs=rows("""SELECT s.owner_id,s.sizing_mode,s.shares,s.dollars,s.sectors,s.symbols,
                    ARRAY(SELECT ticker FROM rankfolio.paper_sales_today ps WHERE ps.owner_id=s.owner_id) sold_today,
                    s.v41_sim paper,coalesce(a.state,'{}'::jsonb) state,coalesce(a.revision,0) revision
                    FROM rankfolio.trading_settings s JOIN rankfolio.broker_connection b USING(owner_id)
                    LEFT JOIN rankfolio.adaptive_book a USING(owner_id)
                    WHERE NOT b.reconnect_required AND (s.v41_sim OR a.state->'positions'<>'{}'::jsonb)""")
                if configs:
                    session=chart('SPY','1m','1d',now//60)['meta']['currentTradingPeriod']['regular']
                    if session['start']<=now<session['end']:
                        if cache!=now//900:
                            feed={};catalog={}
                            try:
                                catalog=read('https://rankfolio.onrender.com/market.json')['stocks']
                                feed=read(FEED+'?slot='+str(now//900))
                            except Exception:print('V4.1 research unavailable',flush=True)
                            cache=now//900
                        for cfg in configs:
                            try:tick(dict(cfg,bucket=now//900),session,feed,catalog,now,chart)
                            except Exception as exc:print('V4.1 paper scan:',type(exc).__name__,flush=True)
        except Exception as exc:print('V4.1 worker:',type(exc).__name__,flush=True)
        time.sleep(60)


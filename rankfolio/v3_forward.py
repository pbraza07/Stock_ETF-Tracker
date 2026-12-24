"""Owner-scoped forward V3: closed technical bars plus fresh Schwab liquidity.
Paper and real-money opt-ins are independent. Never submits brokerage orders here.
"""
import json
import math
import time
from urllib.request import Request

from broker_settings import sql
from order_worker import rows, read, quote_grant
from routing_inbox import READY
from ath_guard import current_grade, evidence, permitted
from schwab_live_view import number, provider, trades, SYMBOL

FEED = 'https://raw.githubusercontent.com/pbraza07/Stock_ETF-Tracker/refs/heads/rankfolio-signals/scorecards.json'
WEIGHTS = {'1H':25,'1D':25,'30M':20,'15M':15,'1W':10,'1Mo':5}
RULE = 'v3-composite-1'
THRESHOLD = 75


def encoded(value):
    return json.dumps(value,allow_nan=False).encode().hex()


def clamp(v):
    return max(0,min(100,v))


def base_score(readings,now):
    try:
        context=readings['15M']['entry']
        bar=context['time']
        if not (type(bar) is int and bar % 900 == 0 and 0 <= now-bar < 900
                and readings['15M']['time']==bar and now<context['expires']):
            return None
        for frame in WEIGHTS:
            r=readings[frame]
            if not (number(r['score']) and 0<=r['score']<=100 and
                    context['expected'][frame]<=r['time']<=now):
                return None
        technical=sum(readings[f]['score']*w/100 for f,w in WEIGHTS.items())
        volume=readings['15M']['components']['Relative volume']
        a=context['entryChecks']
        benchmarks=set(('SPY','QQQ',a['sectorETF']))
        if not a['sectorETF'] or not all(type(a['market'][s]) is bool for s in benchmarks):
            return None
        direction=100*sum(a['market'][s] for s in benchmarks)/len(benchmarks)
        atr,room=a['atrPct'],a['roomPct']
        if not (number(volume) and 0<=volume<=100 and all(number(x) and x>=0 for x in (atr,room))):
            return None
        range_score=(clamp(100*atr)+clamp(100*room))/2
        level=context['level']
        if not number(level) or level<=0:
            return None
        return bar,.4*technical+.2*volume+.15*direction+.15*range_score,level
    except (TypeError,KeyError,ValueError):
        return None


def quote_score(data, now, base):
    q=data.get('quote') or {}
    bid,ask,stamp=q.get('bidPrice'),q.get('askPrice'),q.get('quoteTime')
    if not (data.get('realtime') is True and all(number(x) for x in (bid,ask,stamp))
            and bid>0 and ask>=bid and -5<=now-stamp/1000<=120
            and number(q.get('lastPrice')) and q['lastPrice']>0):
        return None
    spread=100*(ask-bid)/((ask+bid)/2)
    score=math.floor(base+.1*clamp(100*(1-spread/.25))+.5)
    return score,ask,int(stamp)


def stage(owner, candidates):
    """Atomically check opt-ins, advance each mode's state, and publish only a new crossing."""
    if not candidates:
        return
    payload=encoded(candidates)
    result=sql(f"""WITH cfg AS MATERIALIZED (
        SELECT s.* FROM rankfolio.trading_settings s JOIN rankfolio.broker_connection b USING(owner_id)
        WHERE owner_id='{owner}' AND NOT b.reconnect_required FOR UPDATE OF s
    ), inputs AS (
        SELECT c.owner_id, x AS j, x->>'symbol' AS symbol, m.mode, m.epoch,
               (x->>'barAt')::bigint AS bar, (x->>'score')::int>=75 AS above
        FROM cfg c CROSS JOIN jsonb_array_elements(convert_from(decode('{payload}','hex'),'UTF8')::jsonb) x
        CROSS JOIN LATERAL (VALUES ('paper',c.v3_sim_enabled_at),
           ('live',CASE WHEN c.enabled_at IS NOT NULL AND c.v3_live_enabled_at IS NOT NULL
              AND (x->>'symbol'=ANY(c.symbols) OR x->>'sector'=ANY(c.sectors))
             THEN greatest(c.enabled_at,c.v3_live_enabled_at) END)) m(mode,epoch)
        WHERE m.epoch IS NOT NULL AND to_timestamp((x->>'barAt')::bigint)>m.epoch
          AND to_timestamp((x->>'publishedAt')::bigint)>now()-interval '90 seconds'
    ), fresh AS (
        SELECT i.*, (old.enabled_at IS DISTINCT FROM i.epoch OR NOT coalesce(old.above,false)) AS crossed
        FROM inputs i LEFT JOIN rankfolio.v3_forward_state old USING(owner_id,symbol,mode)
        WHERE old.bar_at IS NULL OR old.bar_at<i.bar OR old.enabled_at IS DISTINCT FROM i.epoch
    ), advanced AS (
        INSERT INTO rankfolio.v3_forward_state(owner_id,symbol,mode,enabled_at,bar_at,above)
        SELECT owner_id,symbol,mode,epoch,bar,above FROM fresh
        ON CONFLICT(owner_id,symbol,mode) DO UPDATE SET enabled_at=excluded.enabled_at,
            bar_at=excluded.bar_at,above=excluded.above RETURNING owner_id,symbol,mode
    ), events AS (
        SELECT f.*, 'v3-'||f.mode||'/'||f.owner_id||'/'||f.symbol||'/'||f.bar AS id
        FROM fresh f JOIN advanced a USING(owner_id,symbol,mode) WHERE f.above AND f.crossed
    ), paper AS (
        INSERT INTO rankfolio.v3_paper_signal(owner_id,signal_id,symbol,payload)
        SELECT owner_id,id,symbol,j||jsonb_build_object('id',id,'cohort','v3-paper','status','open')
        FROM events WHERE mode='paper' AND NOT EXISTS(SELECT 1 FROM rankfolio.paper_sales_today ps WHERE ps.owner_id=events.owner_id AND ps.ticker=translate(events.symbol,'-/','..')) ON CONFLICT DO NOTHING RETURNING 1
    ), live AS (
        INSERT INTO rankfolio.routing_signal(cohort,signal_id,published_at,payload)
        SELECT 'v3-live',id,to_timestamp((j->>'publishedAt')::bigint),
           j||jsonb_build_object('id',id,'cohort','v3-live','ownerId',owner_id)
        FROM events WHERE mode='live' ON CONFLICT DO NOTHING RETURNING 1
    ) SELECT count(*) FROM live;""")
    if int(result or 0):
        READY.set()


def replay(owner,get,now,aliases):
    records=rows(f"""SELECT payload FROM rankfolio.v3_paper_signal
        WHERE owner_id='{owner}' AND closed_at IS NULL ORDER BY signal_id""")
    modeled=trades(get,[r['payload'] for r in records],int(now*1000),aliases)
    for result in modeled:
        if not result.get('signalId') or result.get('unavailable'):
            continue
        data=encoded(result)
        sid=encoded(result['signalId'])
        sql(f"""UPDATE rankfolio.v3_paper_signal SET outcome=convert_from(decode('{data}','hex'),'UTF8')::jsonb,
            closed_at=CASE WHEN {( 'TRUE' if result.get('exitAt') or result.get('blocked') else 'FALSE')} THEN now() ELSE NULL END
            WHERE owner_id='{owner}' AND signal_id=(convert_from(decode('{sid}','hex'),'UTF8')::jsonb #>> '{{}}')
              AND closed_at IS NULL;""")


def paper_report(owner):
    return [r['result'] for r in rows(f"""SELECT coalesce(outcome,jsonb_build_object(
        'symbol',symbol,'cohort','v3-paper','publishedAt',(payload->>'publishedAt')::bigint,
        'signalId',signal_id)) AS result FROM rankfolio.v3_paper_signal
        WHERE owner_id='{owner}' AND (closed_at IS NULL OR (outcome->>'exitAt')::bigint>=extract(epoch FROM now()-interval '3 days'))
        ORDER BY (payload->>'publishedAt')::bigint DESC""")]


def scan(owner,get,readings,catalog,now,regular,chart=None):
    if chart is None:
        from quotes import chart
    candidates=[]
    eligible=[]
    for symbol,reading in readings.items():
        if not SYMBOL.fullmatch(symbol) or symbol not in catalog:
            continue
        base=base_score(reading,now)
        if base is not None and regular['start']<base[0]<regular['end']:
            eligible.append((symbol,base))
    for start in range(0,len(eligible),50):
        batch=eligible[start:start+50]
        keys={sym.replace('-','/'):sym for sym,_ in batch}
        quotes=get('/marketdata/v1/quotes',{'symbols':','.join(keys),'fields':'quote'})
        for symbol,(bar,base,level) in batch:
            stamp=int(time.time())
            if not (regular['start']<=stamp<regular['end']-600 and 0<=stamp-bar<900):
                continue
            verified=quote_score(quotes.get(symbol.replace('-','/')) or {},stamp,base)
            if not verified:
                continue
            score,ask,qt=verified
            context=readings[symbol]['15M']['entry']
            high=(context.get('athGuard') or {}).get('priorHigh')
            guard=evidence(chart,symbol,stamp,current_grade(readings[symbol],stamp),ask,high)
            if not permitted(ask,guard['priorHigh'],guard['technicalGrade']):
                # Advance below threshold so a later qualifying bar can cross.
                score=0
            candidates.append(dict(athGuard=guard,symbol=symbol,sector=catalog[symbol].get('sector'),barAt=bar,
                baseScore=base,score=score,scores={f:readings[symbol][f]['score'] for f in WEIGHTS},quoteAt=qt,publishedAt=stamp,entryAt=(stamp//300+1)*300,
                entryRules=RULE,invalidation=level,profitStrategy='daily',nearHighExit=True,
                profitExitPrice=ask*1.01,reference=ask))
        stage(owner,candidates)
        count=len(candidates)
        candidates=[]
        # Worker heartbeat reflects a recent verified batch, not guaranteed order readiness.
        if count:
            sql(f"""INSERT INTO rankfolio.v3_worker_status VALUES ('{owner}',now(),{count})
                ON CONFLICT(owner_id) DO UPDATE SET scanned_at=excluded.scanned_at,checked=excluded.checked;""")


def run(chart):
    print('V3 forward worker started',flush=True)
    while True:
        try:
            configs=rows("""SELECT s.owner_id, (v3_sim_enabled_at IS NOT NULL OR
                (v3_live_enabled_at IS NOT NULL AND enabled_at IS NOT NULL)) scanning,
                EXISTS(SELECT 1 FROM rankfolio.v3_paper_signal p WHERE p.owner_id=s.owner_id AND p.closed_at IS NULL) replay
                FROM rankfolio.trading_settings s JOIN rankfolio.broker_connection b USING(owner_id)
                WHERE NOT reconnect_required AND (v3_sim_enabled_at IS NOT NULL OR
                    (v3_live_enabled_at IS NOT NULL AND enabled_at IS NOT NULL) OR
                    EXISTS(SELECT 1 FROM rankfolio.v3_paper_signal p WHERE p.owner_id=s.owner_id AND p.closed_at IS NULL))""")
            if configs:
                now=int(time.time())
                catalog=read('https://rankfolio.onrender.com/market.json')['stocks']
                aliases={s.replace('-','/'):s for s in catalog if SYMBOL.fullmatch(s)}
                regular=None
                readings={}
                if any(c['scanning'] for c in configs):
                    meta=chart('SPY','1m','1d',now//30)['meta']
                    regular=meta['currentTradingPeriod']['regular']
                    if regular['start']<=now<regular['end']-600 and 0<=now-meta['regularMarketTime']<=90:
                        readings=read(Request(FEED+'?minute='+str(now//60)))
                for c in configs:
                    try:
                        owner=c['owner_id']
                        _,token=quote_grant(owner)
                        get=provider(token)
                        if c['scanning'] and readings:
                            scan(owner,get,readings,catalog,now,regular,chart)
                        if c['replay'] and now//60%5==0:
                            replay(owner,get,now,aliases)
                    except Exception as error:
                        print('V3 owner cycle failed: '+type(error).__name__,flush=True)
        except Exception as error:
            print('V3 scan failed: '+type(error).__name__,flush=True)
        time.sleep(45)


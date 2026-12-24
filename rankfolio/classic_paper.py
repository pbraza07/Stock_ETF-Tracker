"""Private paper-only V1 and V2 subscriptions to published scanner confirmations."""
import time,re
from broker_settings import sql
from order_worker import categories,quote_grant,rows
from schwab_live_view import trades,provider,number,SYMBOL
from routing_inbox import RULES
from v3_forward import encoded

def candidate(p,c,session,now,catalog):
    cohort=p.get('cohort')
    if p.get('entryRules') not in RULES.get(cohort,()) or p.get('modeledReplay'):return
    v='v1' if cohort=='v1-live' else 'v2'
    stamp=p.get('publishedAt')
    symbol=p.get('symbol','')
    if not c[v] or type(stamp)!=int or not (c[v]<stamp<=now<stamp+900):return
    if not SYMBOL.fullmatch(symbol) or not number(p.get('invalidation')):return
    sector=catalog.get(symbol)
    if symbol not in c['symbols'] and sector not in c['sectors']:return
    entry=(stamp//300+1)*300
    if not session['start']<=stamp<entry<session['end']:return
    return dict(id=v+'-paper/'+p['id'],cohort=v+'-paper',entryRules=p['entryRules'],
        publishedAt=stamp,barAt=stamp,symbol=symbol,sector=sector,scores=p.get('scores',{}),
        athGuard=p.get('athGuard'),entryAt=entry,profitStrategy='daily',nearHighExit=True,invalidation=p['invalidation'],status='open')

def stage(owner,p):
    v=p['cohort'][:2]
    if v not in ('v1','v2'):raise ValueError('Unknown paper version')
    sql(f"""WITH src AS (SELECT convert_from(decode('{encoded(p)}','hex'),'UTF8')::jsonb j)
        INSERT INTO rankfolio.classic_paper(owner_id,version,signal_id,symbol,payload)
        SELECT owner_id,'{v.upper()}',j->>'id',j->>'symbol',j
        FROM rankfolio.trading_settings CROSS JOIN src
        WHERE owner_id='{owner}' AND NOT EXISTS(SELECT 1 FROM rankfolio.paper_sales_today ps WHERE ps.owner_id='{owner}' AND ps.ticker=translate((j->>'symbol'),'-/','..')) AND {v}_sim_at<to_timestamp({p['publishedAt']})
        AND (j->>'symbol'=ANY(symbols) OR j->>'sector'=ANY(sectors))
        AND NOT EXISTS (SELECT 1 FROM rankfolio.classic_paper old WHERE old.owner_id='{owner}'
             AND old.version='{v.upper()}' AND old.symbol=j->>'symbol'
             AND (old.closed_at IS NULL OR (old.outcome->>'exitAt')::bigint>={p['publishedAt']}))
        ON CONFLICT DO NOTHING;""")

def replay(owner,now):
    records=rows(f"""SELECT payload FROM rankfolio.classic_paper WHERE owner_id='{owner}'
        AND closed_at IS NULL AND (payload->>'entryAt')::bigint+300<={now}""")
    if not records:return
    _,token=quote_grant(owner)
    for result in trades(provider(token),[r['payload'] for r in records],now*1000,{}):
        if result.get('partial') or result.get('unavailable') or not (result.get('entry') or result.get('blocked')):continue
        sql(f"""WITH src AS (SELECT convert_from(decode('{encoded(result)}','hex'),'UTF8')::jsonb j)
            UPDATE rankfolio.classic_paper SET outcome=j,
            closed_at=CASE WHEN j->>'exitAt' IS NOT NULL OR j->>'blocked'='true' THEN now() END
            FROM src WHERE owner_id='{owner}' AND signal_id=j->>'signalId' AND closed_at IS NULL
            AND (outcome IS NULL OR j->>'exitAt' IS NOT NULL OR
                coalesce((j->>'markAt')::bigint,0)>=coalesce((outcome->>'markAt')::bigint,0));""")

def run(chart):
    last={}
    while True:
        try:
            now=int(time.time())
            configs=rows("""SELECT s.owner_id,s.symbols,s.sectors,extract(epoch FROM s.v1_sim_at) v1,
                extract(epoch FROM s.v2_sim_at) v2 FROM rankfolio.trading_settings s
                JOIN rankfolio.broker_connection b USING(owner_id)
                WHERE NOT reconnect_required AND (v1_sim_at IS NOT NULL OR v2_sim_at IS NOT NULL OR
                EXISTS(SELECT 1 FROM rankfolio.classic_paper p WHERE p.owner_id=s.owner_id AND closed_at IS NULL))""")
            if configs:
                signals=rows("""SELECT payload FROM rankfolio.routing_signal
                    WHERE cohort IN ('v1-live','live') AND published_at BETWEEN now()-interval '15 minutes' AND now()
                    ORDER BY published_at,signal_id""")
                for c in configs:
                    owner=c['owner_id']
                    if not re.fullmatch('[a-f0-9]{64}',owner):continue
                    try:
                        if last.get(owner)!=now//300:
                            replay(owner,now)
                            last[owner]=now//300
                    except Exception as e:print('Classic paper replay:',type(e).__name__,flush=True)
                    if signals and (c['v1'] or c['v2']):
                        session=chart('SPY','1m','1d',now//60)['meta']['currentTradingPeriod']['regular']
                        for x in signals:
                            p=candidate(x['payload'],c,session,now,categories(now//3600))
                            if p:stage(owner,p)
        except Exception as e:print('Classic paper scan:',type(e).__name__,flush=True)
        time.sleep(60)

